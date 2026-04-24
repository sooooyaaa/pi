from __future__ import annotations

from typing import Any

from ..models import ChatMessage, SessionRecord, ToolExecutionResult
from ..pi_ai import ModelMessage, ToolCall
from ..skills.builtin import DEFAULT_SYSTEM_PROMPT


class AgentSession:
    def __init__(
        self,
        session: SessionRecord,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        system_metadata: dict[str, Any] | None = None,
    ) -> None:
        self.session = session
        self.system_prompt = system_prompt
        self.system_metadata = system_metadata or {}

    def ensure_system_message(self) -> None:
        metadata = {
            "skill": "default",
            **self.system_metadata,
        }
        system_index = next((index for index, message in enumerate(self.session.messages) if message.role == "system"), None)

        if system_index is None:
            self.session.messages.insert(
                0,
                ChatMessage(
                    role="system",
                    content=self.system_prompt,
                    metadata=metadata,
                ),
            )
            return

        existing = self.session.messages[system_index]
        self.session.messages[system_index] = ChatMessage(
            id=existing.id,
            role="system",
            content=self.system_prompt,
            created_at=existing.created_at,
            metadata=metadata,
        )

    def append_user_message(
        self,
        content: str,
        message_id: str | None = None,
        created_at: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ChatMessage:
        draft = ChatMessage(role="user", content=content)
        message = ChatMessage(
            id=message_id or draft.id,
            role="user",
            content=content,
            created_at=created_at or draft.created_at,
            metadata=metadata or {},
        )
        self.session.messages.append(message)
        return message

    def append_assistant_message(self, message: ModelMessage) -> ChatMessage:
        metadata = dict(message.metadata)
        if message.tool_calls:
            metadata["tool_calls"] = [tool_call.model_dump() for tool_call in message.tool_calls]
        if message.content is None:
            metadata["content_is_none"] = True

        stored = ChatMessage(
            role="assistant",
            content=message.content or "",
            metadata=metadata,
        )
        self.session.messages.append(stored)
        return stored

    def append_tool_result(self, tool_call: ToolCall, result: ToolExecutionResult) -> ChatMessage:
        stored = ChatMessage(
            role="tool",
            name=tool_call.name,
            content=result.output,
            metadata={
                "tool_call_id": tool_call.id,
                "success": result.success,
                **result.metadata,
            },
        )
        self.session.messages.append(stored)
        return stored

    def to_model_messages(self) -> list[ModelMessage]:
        self.ensure_system_message()
        return [self._to_model_message(message) for message in self.session.messages]

    def _to_model_message(self, message: ChatMessage) -> ModelMessage:
        tool_calls_payload = message.metadata.get("tool_calls", [])
        tool_calls = [ToolCall.model_validate(item) for item in tool_calls_payload] if isinstance(tool_calls_payload, list) else []

        return ModelMessage(
            role=message.role,
            content=None if message.metadata.get("content_is_none") else message.content,
            name=message.name,
            tool_call_id=self._tool_call_id(message),
            tool_calls=tool_calls,
            metadata=message.metadata,
        )

    def _tool_call_id(self, message: ChatMessage) -> str | None:
        if message.role != "tool":
            return None

        value = message.metadata.get("tool_call_id")
        return str(value) if value is not None else None
