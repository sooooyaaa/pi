from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Sequence

from pydantic import ValidationError

from ..common import new_id
from ..models import ChatMessage, SessionRecord, ToolExecutionResult
from ..pi_ai import ModelProvider, ToolCall, ToolDefinition, ToolFunction
from ..skills.builtin import DEFAULT_SYSTEM_PROMPT
from ..tools.base import Tool, ToolContext, ToolExecutionError, truncate_text
from .events import AgentRunnerEvent, AgentRunnerEventType
from .session import AgentSession


class AgentRunnerError(RuntimeError):
    pass


class AgentRunResult:
    def __init__(self, events: list[AgentRunnerEvent], assistant_message: ChatMessage, session: SessionRecord) -> None:
        self.events = events
        self.assistant_message = assistant_message
        self.session = session


@dataclass(slots=True)
class AgentRunUpdate:
    kind: str
    event: AgentRunnerEvent | None = None
    assistant_message: ChatMessage | None = None

    @classmethod
    def from_event(cls, event: AgentRunnerEvent) -> "AgentRunUpdate":
        return cls(kind="event", event=event)

    @classmethod
    def from_assistant(cls, assistant_message: ChatMessage) -> "AgentRunUpdate":
        return cls(kind="assistant_message", assistant_message=assistant_message)


class AgentRunner:
    def __init__(
        self,
        model: ModelProvider,
        tools: Sequence[Tool],
        workspace_root: Path,
        max_iterations: int = 4,
    ) -> None:
        self.model = model
        self.workspace_root = workspace_root
        self.max_iterations = max_iterations
        self.tools = {tool.name: tool for tool in tools}
        self.tool_definitions = [
            ToolDefinition(
                function=ToolFunction(
                    name=tool.name,
                    description=tool.description,
                    parameters=tool.input_schema,
                )
            )
            for tool in tools
        ]

    def run(
        self,
        session: SessionRecord,
        user_content: str,
        user_message_id: str | None = None,
        created_at: str | None = None,
        metadata: dict[str, object] | None = None,
        system_prompt: str | None = None,
        system_metadata: dict[str, object] | None = None,
        context_files: list[dict[str, object]] | None = None,
    ) -> AgentRunResult:
        events: list[AgentRunnerEvent] = []
        assistant_message: ChatMessage | None = None

        for update in self.stream(
            session=session,
            user_content=user_content,
            user_message_id=user_message_id,
            created_at=created_at,
            metadata=metadata,
            system_prompt=system_prompt,
            system_metadata=system_metadata,
            context_files=context_files,
        ):
            if update.event is not None:
                events.append(update.event)
            if update.assistant_message is not None:
                assistant_message = update.assistant_message

        if assistant_message is None:
            raise AgentRunnerError("The agent loop did not produce a final assistant message.")

        return AgentRunResult(events=events, assistant_message=assistant_message, session=session)

    def stream(
        self,
        session: SessionRecord,
        user_content: str,
        user_message_id: str | None = None,
        created_at: str | None = None,
        metadata: dict[str, object] | None = None,
        system_prompt: str | None = None,
        system_metadata: dict[str, object] | None = None,
        context_files: list[dict[str, object]] | None = None,
    ) -> Iterator[AgentRunUpdate]:
        agent_session = AgentSession(
            session,
            system_prompt=system_prompt or DEFAULT_SYSTEM_PROMPT,
            system_metadata=system_metadata,
        )
        agent_session.append_user_message(
            content=user_content,
            message_id=user_message_id,
            created_at=created_at,
            metadata=metadata or {},
        )

        run_id = new_id("run")
        sequence = 0

        def next_event(
            event_type: AgentRunnerEventType,
            detail: str,
            event_metadata: dict[str, object] | None = None,
        ) -> AgentRunnerEvent:
            nonlocal sequence
            sequence += 1
            return AgentRunnerEvent(
                session_id=session.session_id,
                run_id=run_id,
                sequence=sequence,
                type=event_type,
                detail=detail,
                metadata=event_metadata or {},
            )

        for iteration in range(self.max_iterations):
            yield AgentRunUpdate.from_event(
                next_event(
                    "model_start",
                    "Calling the model with the current conversation state.",
                    {
                        "iteration": iteration + 1,
                        "message_count": len(session.messages),
                        "context_files": context_files or [],
                    },
                )
            )

            result = self.model.generate(agent_session.to_model_messages(), tools=self.tool_definitions)
            yield AgentRunUpdate.from_event(
                next_event(
                    "model_output",
                    "The model returned an output payload.",
                    {
                        "iteration": iteration + 1,
                        "finish_reason": result.finish_reason,
                        "tool_call_count": len(result.tool_calls),
                        "content_preview": truncate_text(result.message.content or "", limit=220),
                        "tool_names": [tool_call.name for tool_call in result.tool_calls],
                    },
                )
            )

            if result.tool_calls:
                agent_session.append_assistant_message(result.message)
                for tool_call in result.tool_calls:
                    tool_arguments = self._safe_parse_tool_arguments(tool_call)
                    yield AgentRunUpdate.from_event(
                        next_event(
                            "tool_call_start",
                            f"Executing tool `{tool_call.name}`.",
                            {
                                "tool_name": tool_call.name,
                                "tool_call_id": tool_call.id,
                                "arguments_preview": truncate_text(tool_call.arguments, limit=220),
                                **self._tool_descriptor_metadata(tool_call.name),
                                **self._tool_activity_metadata(tool_call.name, tool_arguments),
                            },
                        )
                    )
                    tool_result = self._execute_tool(tool_call)
                    agent_session.append_tool_result(tool_call, tool_result)
                    tool_result_metadata = dict(tool_result.metadata)
                    file_preview = tool_result_metadata.pop("file_preview", None)
                    tool_result_summary = self._tool_result_summary(tool_call.name, tool_result_metadata)
                    yield AgentRunUpdate.from_event(
                        next_event(
                            "tool_call_end",
                            f"Finished tool `{tool_call.name}`.",
                            {
                                "tool_name": tool_call.name,
                                "tool_call_id": tool_call.id,
                                "success": tool_result.success,
                                "output_preview": truncate_text(tool_result.output, limit=300),
                                "tool_result": tool_result_summary,
                                **self._tool_descriptor_metadata(tool_call.name),
                                **self._tool_activity_metadata(
                                    tool_call.name,
                                    tool_arguments,
                                    {
                                        **({"file_preview": file_preview} if file_preview else {}),
                                        **tool_result_metadata,
                                    },
                                ),
                            },
                        )
                    )
                continue

            final_message = agent_session.append_assistant_message(result.message)
            yield AgentRunUpdate.from_event(
                next_event(
                    "assistant_final",
                    "Generated the final assistant reply.",
                    {
                        "message_id": final_message.id,
                        "preview": truncate_text(final_message.content, limit=220),
                    },
                )
            )
            yield AgentRunUpdate.from_assistant(final_message)
            return

        raise AgentRunnerError("The agent loop exceeded the maximum number of iterations.")

    def _execute_tool(self, tool_call: ToolCall) -> ToolExecutionResult:
        tool = self.tools.get(tool_call.name)
        if tool is None:
            return ToolExecutionResult(success=False, output=f"Unknown tool: {tool_call.name}")

        try:
            arguments = json.loads(tool_call.arguments)
        except json.JSONDecodeError as exc:
            return ToolExecutionResult(success=False, output=f"Invalid tool arguments for `{tool_call.name}`: {exc}")

        if not isinstance(arguments, dict):
            return ToolExecutionResult(success=False, output=f"Tool arguments for `{tool_call.name}` must be a JSON object.")

        try:
            return tool.execute(arguments, ToolContext(workspace_root=self.workspace_root))
        except ToolExecutionError as exc:
            return ToolExecutionResult(success=False, output=str(exc))
        except ValidationError as exc:
            return ToolExecutionResult(success=False, output=f"Tool input validation failed: {exc}")
        except Exception as exc:  # pragma: no cover
            return ToolExecutionResult(success=False, output=f"Unexpected tool error: {exc}")

    def _safe_parse_tool_arguments(self, tool_call: ToolCall) -> dict[str, Any] | None:
        try:
            arguments = json.loads(tool_call.arguments)
        except json.JSONDecodeError:
            return None

        return arguments if isinstance(arguments, dict) else None

    def _tool_activity_metadata(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None,
        tool_result_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        metadata: dict[str, Any] = {}
        if arguments and isinstance(arguments.get("path"), str) and tool_name in {"read", "write", "edit"}:
            metadata["file_activity"] = {
                "path": str(arguments["path"]),
                "action": tool_name,
            }

        if arguments and isinstance(arguments.get("command"), str) and tool_name == "bash":
            metadata["bash_activity"] = {
                "command": str(arguments["command"]),
            }

        if tool_result_metadata and isinstance(tool_result_metadata.get("file_preview"), dict):
            metadata["file_preview"] = tool_result_metadata["file_preview"]

        if tool_result_metadata and isinstance(tool_result_metadata.get("file_diff"), dict):
            metadata["file_diff"] = tool_result_metadata["file_diff"]

        if tool_name == "bash" and tool_result_metadata:
            metadata["bash_result"] = {
                "command": str(tool_result_metadata.get("command", arguments.get("command") if arguments else "")),
                "shell": str(tool_result_metadata.get("shell", "")),
                "stdout": str(tool_result_metadata.get("stdout", "")),
                "stderr": str(tool_result_metadata.get("stderr", "")),
                "exit_code": tool_result_metadata.get("exit_code"),
                "timed_out": bool(tool_result_metadata.get("timed_out", False)),
                "duration_ms": int(tool_result_metadata.get("duration_ms", 0)),
            }

        return metadata

    def _tool_result_summary(self, tool_name: str, tool_result_metadata: dict[str, Any]) -> dict[str, Any]:
        if tool_name != "bash":
            return tool_result_metadata

        return {
            "command": str(tool_result_metadata.get("command", "")),
            "shell": str(tool_result_metadata.get("shell", "")),
            "exit_code": tool_result_metadata.get("exit_code"),
            "timed_out": bool(tool_result_metadata.get("timed_out", False)),
            "duration_ms": int(tool_result_metadata.get("duration_ms", 0)),
        }

    def _tool_descriptor_metadata(self, tool_name: str) -> dict[str, Any]:
        tool = self.tools.get(tool_name)
        if tool is None:
            return {}

        metadata: dict[str, Any] = {
            "tool_source": getattr(tool, "source", "builtin"),
        }
        tool_label = getattr(tool, "tool_label", None)
        if isinstance(tool_label, str):
            metadata["tool_label"] = tool_label

        server_name = getattr(tool, "server_name", None)
        if isinstance(server_name, str):
            metadata["mcp_server"] = server_name

        original_tool_name = getattr(tool, "mcp_tool_name", None)
        if isinstance(original_tool_name, str):
            metadata["mcp_tool"] = original_tool_name

        return metadata
