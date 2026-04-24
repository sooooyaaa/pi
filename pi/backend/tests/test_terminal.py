from __future__ import annotations

import io
import unittest

from backend.app.common import utc_now_iso
from backend.app.models import SessionRecord, SessionSummary
from backend.app.realtime import AssistantMessageEnvelope, EventEnvelope, RealtimeEvent, RealtimeMessage
from backend.app.terminal import TerminalApp


class StubTerminalService:
    def __init__(self) -> None:
        self.created_count = 0
        self.closed = False

    def create_session(self, title: str | None = None) -> SessionSummary:
        self.created_count += 1
        session_id = f"sess_terminal_{self.created_count}"
        timestamp = utc_now_iso()
        return SessionSummary(
            session_id=session_id,
            created_at=timestamp,
            updated_at=timestamp,
            title=title or "New session",
            message_count=0,
            last_user_prompt="",
            last_assistant_preview="",
        )

    def load_session(self, session_id: str) -> SessionRecord:
        return SessionRecord(
            session_id=session_id,
            workspace_root="C:/workspace",
            title="Existing session",
        )

    def list_sessions(self) -> list[SessionSummary]:
        timestamp = utc_now_iso()
        return [
            SessionSummary(
                session_id="sess_terminal_1",
                created_at=timestamp,
                updated_at=timestamp,
                title="First session",
                message_count=3,
                last_user_prompt="read README.md",
                last_assistant_preview="done",
            )
        ]

    def list_mcp_servers(self) -> list[object]:
        return [
            type(
                "MCPServer",
                (),
                {
                    "name": "demo",
                    "tool_count": 1,
                    "command": "python",
                    "args": ["server.py"],
                    "cwd": "C:/workspace",
                    "tools": [type("Tool", (), {"label": "demo.echo_text", "description": "Echo text"})()],
                },
            )()
        ]

    def stream_user_message(self, session_id: str, envelope):
        del session_id, envelope
        yield EventEnvelope(
            type="event",
            event=RealtimeEvent(
                session_id="sess_terminal_1",
                run_id="run_demo",
                sequence=1,
                name="tool_call_start",
                stage="started",
                detail="Executing tool `read`.",
                metadata={"tool_name": "read"},
            ),
        )
        yield EventEnvelope(
            type="event",
            event=RealtimeEvent(
                session_id="sess_terminal_1",
                run_id="run_demo",
                sequence=2,
                name="tool_call_end",
                stage="completed",
                detail="Finished tool `read`.",
                metadata={
                    "tool_name": "read",
                    "file_preview": {
                        "path": "README.md",
                        "action": "read",
                        "content": "hello from file",
                    },
                },
            ),
        )
        yield AssistantMessageEnvelope(
            type="assistant_message",
            message=RealtimeMessage(role="assistant", content="Here is the file summary."),
        )

    def close(self) -> None:
        self.closed = True


class TerminalTests(unittest.TestCase):
    def test_send_prompt_streams_events_and_final_reply(self) -> None:
        output = io.StringIO()
        app = TerminalApp(service=StubTerminalService(), output=output)

        app.send_prompt("read README.md")

        rendered = output.getvalue()
        self.assertIn("Created session sess_terminal_1 [New session]", rendered)
        self.assertIn("you> read README.md", rendered)
        self.assertIn("[1] tool_start read", rendered)
        self.assertIn("[2] tool_end read", rendered)
        self.assertIn("README.md", rendered)
        self.assertIn("assistant> Here is the file summary.", rendered)

    def test_help_and_mcp_commands_are_rendered(self) -> None:
        output = io.StringIO()
        app = TerminalApp(service=StubTerminalService(), output=output)

        app.handle_command("/help")
        app.handle_command("/mcp")

        rendered = output.getvalue()
        self.assertIn("Commands:", rendered)
        self.assertIn("demo (1 tools)", rendered)
        self.assertIn("demo.echo_text", rendered)
