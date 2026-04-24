from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from .common import new_id, utc_now_iso


class LoadedContextFile(BaseModel):
    path: str
    order: int
    depth: int
    truncated: bool = False
    chars_loaded: int
    total_chars: int
    preview: str = ""


class ChatMessage(BaseModel):
    id: str = Field(default_factory=lambda: new_id("msg"))
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    name: str | None = None
    created_at: str = Field(default_factory=utc_now_iso)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ToolExecutionResult(BaseModel):
    success: bool
    output: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentEvent(BaseModel):
    id: str = Field(default_factory=lambda: new_id("evt"))
    session_id: str
    type: str
    timestamp: str = Field(default_factory=utc_now_iso)
    payload: dict[str, Any] = Field(default_factory=dict)


class SessionRecord(BaseModel):
    session_id: str = Field(default_factory=lambda: new_id("sess"))
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    workspace_root: str
    title: str | None = None
    context_files: list[LoadedContextFile] = Field(default_factory=list)
    messages: list[ChatMessage] = Field(default_factory=list)
    events: list[AgentEvent] = Field(default_factory=list)


class SessionSummary(BaseModel):
    session_id: str
    created_at: str
    updated_at: str
    title: str
    message_count: int
    last_user_prompt: str
    last_assistant_preview: str
