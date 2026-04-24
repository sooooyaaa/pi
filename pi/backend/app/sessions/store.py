from __future__ import annotations

from pathlib import Path

from ..models import SessionRecord, SessionSummary


class SessionStore:
    def __init__(self, base_directory: Path, workspace_root: Path) -> None:
        self.base_directory = base_directory
        self.workspace_root = workspace_root
        self.base_directory.mkdir(parents=True, exist_ok=True)

    def path_for(self, session_id: str) -> Path:
        return self.base_directory / f"{session_id}.json"

    def create(self) -> SessionRecord:
        return SessionRecord(workspace_root=str(self.workspace_root))

    def save(self, session: SessionRecord) -> Path:
        session.title = self._effective_title(session)
        path = self.path_for(session.session_id)
        path.write_text(session.model_dump_json(indent=2), encoding="utf-8")
        return path

    def load(self, session_id: str) -> SessionRecord:
        path = self.path_for(session_id)
        if not path.exists():
            raise KeyError(session_id)
        return SessionRecord.model_validate_json(path.read_text(encoding="utf-8"))

    def list(self) -> list[SessionSummary]:
        summaries: list[SessionSummary] = []
        for path in self.base_directory.glob("*.json"):
            session = SessionRecord.model_validate_json(path.read_text(encoding="utf-8"))
            summaries.append(self.summarize(session))
        return sorted(summaries, key=lambda item: item.updated_at, reverse=True)

    def summarize(self, session: SessionRecord) -> SessionSummary:
        last_user_prompt = next((message.content for message in reversed(session.messages) if message.role == "user"), "")
        last_assistant_preview = next(
            (message.content for message in reversed(session.messages) if message.role == "assistant"),
            "",
        )

        return SessionSummary(
            session_id=session.session_id,
            created_at=session.created_at,
            updated_at=session.updated_at,
            title=self._effective_title(session),
            message_count=len(session.messages),
            last_user_prompt=last_user_prompt,
            last_assistant_preview=last_assistant_preview[:120],
        )

    def _effective_title(self, session: SessionRecord) -> str:
        if session.title and session.title.strip() and session.title.strip() != "新会话":
            return session.title.strip()

        first_user_message = next((message.content for message in session.messages if message.role == "user"), "")
        if first_user_message.strip():
            normalized = " ".join(first_user_message.strip().split())
            if len(normalized) > 60:
                return f"{normalized[:57]}..."
            return normalized

        return "新会话"
