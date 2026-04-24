from __future__ import annotations
from collections.abc import Iterator
from pathlib import Path

from ..agent_core import AgentRunner, AgentRunnerEvent
from ..common import utc_now_iso
from ..context_loader import AgentsContextSnapshot, load_agents_context
from ..mcp import MCPServerRuntimeSummary, MCPToolManager
from ..models import AgentEvent, ChatMessage, SessionRecord, SessionSummary
from ..pi_ai import OpenAIChatModel
from ..sessions.store import SessionStore
from ..skills.builtin import DEFAULT_SYSTEM_PROMPT
from ..tools import ToolRegistry, get_builtin_tool_registry
from .protocol import (
    AssistantMessageEnvelope,
    ErrorEnvelope,
    EventEnvelope,
    RealtimeError,
    RealtimeEvent,
    RealtimeMessage,
    UserMessageEnvelope,
)


class AgentRealtimeService:
    def __init__(self, session_store: SessionStore, workspace_root: Path) -> None:
        self.session_store = session_store
        self.workspace_root = workspace_root
        self.model = self._build_model()
        self.builtin_tool_registry = get_builtin_tool_registry()
        self.mcp_tool_manager = MCPToolManager.from_workspace(self.workspace_root)
        self.tool_registry = self._build_tool_registry()
        self.runner = AgentRunner(
            model=self.model,
            tools=self.tool_registry.list(),
            workspace_root=self.workspace_root,
        )

    def create_session(self, title: str | None = None) -> SessionSummary:
        session = self.session_store.create()
        if title and title.strip():
            session.title = title.strip()
        snapshot = self._load_agents_context_for_session(session)
        session.context_files = snapshot.files
        if title:
            session.updated_at = utc_now_iso()
        self.session_store.save(session)
        return self.session_store.summarize(session)

    def list_sessions(self) -> list[SessionSummary]:
        return self.session_store.list()

    def list_mcp_servers(self) -> list[MCPServerRuntimeSummary]:
        return list(self.mcp_tool_manager.summaries)

    def load_session(self, session_id: str) -> SessionRecord:
        return self.session_store.load(session_id)

    def close(self) -> None:
        self.mcp_tool_manager.close()
        close_model = getattr(self.model, "close", None)
        if callable(close_model):
            close_model()

    def handle_user_message(
        self,
        session_id: str,
        envelope: UserMessageEnvelope,
    ) -> list[AssistantMessageEnvelope | EventEnvelope | ErrorEnvelope]:
        return list(self.stream_user_message(session_id, envelope))

    def stream_user_message(
        self,
        session_id: str,
        envelope: UserMessageEnvelope,
    ) -> Iterator[AssistantMessageEnvelope | EventEnvelope | ErrorEnvelope]:
        session = self.session_store.load(session_id)
        active_run_id: str | None = None
        last_sequence = 0
        context_snapshot = self._load_agents_context_for_session(session)
        session.context_files = context_snapshot.files

        try:
            for update in self.runner.stream(
                session=session,
                user_content=envelope.message.content,
                user_message_id=envelope.message.id,
                created_at=envelope.message.created_at,
                metadata=envelope.message.metadata,
                system_prompt=context_snapshot.build_system_prompt(DEFAULT_SYSTEM_PROMPT),
                system_metadata={"context_files": [item.model_dump() for item in context_snapshot.files]},
                context_files=[item.model_dump() for item in context_snapshot.files],
            ):
                if update.event is not None:
                    active_run_id = update.event.run_id
                    last_sequence = update.event.sequence
                    session.events.append(self._to_agent_event(session.session_id, update.event))
                    session.updated_at = update.event.created_at
                    self.session_store.save(session)
                    yield self._to_event_envelope(update.event)
                    continue

                if update.assistant_message is not None:
                    session.updated_at = update.assistant_message.created_at
                    self.session_store.save(session)
                    yield self._to_assistant_envelope(update.assistant_message, active_run_id)
        except Exception as exc:
            session.updated_at = utc_now_iso()
            self.session_store.save(session)
            error_envelope = self._build_error_envelope(
                session_id=session.session_id,
                code="agent_turn_error",
                message=str(exc),
                run_id=active_run_id,
                sequence=(last_sequence + 1) if last_sequence else None,
            )
            session.events.append(self._to_error_agent_event(error_envelope.error))
            session.updated_at = error_envelope.error.created_at
            self.session_store.save(session)
            yield error_envelope

    def _build_model(self) -> OpenAIChatModel:
        return OpenAIChatModel()

    def _build_tool_registry(self) -> ToolRegistry:
        return ToolRegistry([*self.builtin_tool_registry.list(), *self.mcp_tool_manager.list_tools()])

    def _model_name(self) -> str:
        return "openai_chat"

    def _to_assistant_envelope(
        self,
        message: ChatMessage,
        run_id: str | None,
    ) -> AssistantMessageEnvelope:
        return AssistantMessageEnvelope(
            type="assistant_message",
            message=RealtimeMessage(
                id=message.id.replace("msg", "rtmsg"),
                role="assistant",
                content=message.content,
                created_at=message.created_at,
                metadata={
                    "source": self._model_name(),
                    "run_id": run_id,
                    **message.metadata,
                },
            ),
        )

    def _to_event_envelope(self, event: AgentRunnerEvent) -> EventEnvelope:
        return EventEnvelope(
            type="event",
            event=RealtimeEvent(
                id=event.id.replace("agtev", "rtevt"),
                session_id=event.session_id,
                run_id=event.run_id,
                sequence=event.sequence,
                name=event.type,
                stage=self._stage_for_event(event.type),
                detail=event.detail,
                created_at=event.created_at,
                metadata=event.metadata,
            ),
        )

    def _build_error_envelope(
        self,
        session_id: str | None,
        code: str,
        message: str,
        run_id: str | None = None,
        sequence: int | None = None,
        metadata: dict[str, object] | None = None,
    ) -> ErrorEnvelope:
        return ErrorEnvelope(
            type="error",
            error=RealtimeError(
                session_id=session_id,
                run_id=run_id,
                sequence=sequence,
                code=code,
                message=message,
                metadata=metadata or {},
            ),
        )

    def build_transport_error(
        self,
        session_id: str | None,
        code: str,
        message: str,
        metadata: dict[str, object] | None = None,
    ) -> ErrorEnvelope:
        return self._build_error_envelope(session_id=session_id, code=code, message=message, metadata=metadata)

    def _to_agent_event(self, session_id: str, event: AgentRunnerEvent) -> AgentEvent:
        return AgentEvent(
            session_id=session_id,
            type=event.type,
            timestamp=event.created_at,
            payload={
                "stage": self._stage_for_event(event.type),
                "detail": event.detail,
                "run_id": event.run_id,
                "sequence": event.sequence,
                "metadata": event.metadata,
            },
        )

    def _to_error_agent_event(self, error: RealtimeError) -> AgentEvent:
        return AgentEvent(
            session_id=error.session_id or "unknown",
            type="error",
            timestamp=error.created_at,
            payload={
                "stage": "failed",
                "detail": error.message,
                "run_id": error.run_id,
                "sequence": error.sequence,
                "metadata": {"code": error.code, **error.metadata},
            },
        )

    def _stage_for_event(self, event_type: str) -> str:
        if event_type in {"model_start", "tool_call_start"}:
            return "started"
        if event_type in {"model_output"}:
            return "progress"
        return "completed"

    def _load_agents_context_for_session(self, session: SessionRecord) -> AgentsContextSnapshot:
        return load_agents_context(Path(session.workspace_root))


MockRealtimeSessionService = AgentRealtimeService
