from __future__ import annotations

from ..models import ChatMessage


DEFAULT_SYSTEM_PROMPT = """You are a practical coding agent.
Inspect files before changing them when you are missing context.
Keep changes scoped to the request.
Prefer deterministic edits and concise explanations.
"""


def default_system_message() -> ChatMessage:
    return ChatMessage(
        role="system",
        content=DEFAULT_SYSTEM_PROMPT,
        metadata={"skill": "default"},
    )
