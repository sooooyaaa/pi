from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from ..common import new_id, utc_now_iso


AgentRunnerEventType = Literal[
    "model_start",
    "model_output",
    "tool_call_start",
    "tool_call_end",
    "assistant_final",
]


class AgentRunnerEvent(BaseModel):
    id: str = Field(default_factory=lambda: new_id("agtev"))
    session_id: str
    run_id: str
    sequence: int = Field(ge=1)
    type: AgentRunnerEventType
    created_at: str = Field(default_factory=utc_now_iso)
    detail: str
    metadata: dict[str, Any] = Field(default_factory=dict)
