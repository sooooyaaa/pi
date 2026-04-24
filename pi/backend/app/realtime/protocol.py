from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from ..common import new_id, utc_now_iso


class RealtimeMessage(BaseModel):
    id: str = Field(default_factory=lambda: new_id("rtmsg"))
    role: Literal["user", "assistant"]
    content: str
    created_at: str = Field(default_factory=utc_now_iso)
    metadata: dict[str, Any] = Field(default_factory=dict)


RealtimeEventName = Literal[
    "model_start",
    "model_output",
    "tool_call_start",
    "tool_call_end",
    "assistant_final",
]
RealtimeEventStage = Literal["started", "progress", "completed", "failed"]


class RealtimeEvent(BaseModel):
    id: str = Field(default_factory=lambda: new_id("rtevt"))
    session_id: str
    run_id: str
    sequence: int = Field(ge=1)
    name: RealtimeEventName
    stage: RealtimeEventStage
    detail: str
    created_at: str = Field(default_factory=utc_now_iso)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RealtimeError(BaseModel):
    id: str = Field(default_factory=lambda: new_id("rterr"))
    session_id: str | None = None
    run_id: str | None = None
    sequence: int | None = Field(default=None, ge=1)
    code: str = "transport_error"
    message: str
    created_at: str = Field(default_factory=utc_now_iso)
    metadata: dict[str, Any] = Field(default_factory=dict)


class UserMessageEnvelope(BaseModel):
    type: Literal["user_message"]
    message: RealtimeMessage


class AssistantMessageEnvelope(BaseModel):
    type: Literal["assistant_message"]
    message: RealtimeMessage


class EventEnvelope(BaseModel):
    type: Literal["event"]
    event: RealtimeEvent


class ErrorEnvelope(BaseModel):
    type: Literal["error"]
    error: RealtimeError


ClientMessage = Annotated[UserMessageEnvelope, Field(discriminator="type")]
ServerMessage = Annotated[
    AssistantMessageEnvelope | EventEnvelope | ErrorEnvelope,
    Field(discriminator="type"),
]
