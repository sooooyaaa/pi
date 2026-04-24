from __future__ import annotations

from typing import Iterable

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.reactive import reactive
from textual.widgets import Footer, Header, Input, RichLog, Static

from .terminal import (
    format_event_lines,
    format_session_overview,
    render_context_files_text,
    render_mcp_servers_text,
    render_sessions_text,
)


class PiTextualApp(App[None]):
    CSS = """
    Screen {
        layout: vertical;
    }

    #status-bar {
        height: 2;
        padding: 0 1;
        background: $panel;
        color: $text;
    }

    #body {
        height: 1fr;
    }

    .pane {
        border: round $accent;
        margin: 0 1 1 1;
        padding: 0 1;
    }

    #left-pane {
        width: 30%;
    }

    #center-pane {
        width: 40%;
    }

    #right-pane {
        width: 30%;
    }

    #sessions-panel, #mcp-panel, #context-panel {
        height: 1fr;
        overflow-y: auto;
    }

    #chat-log, #event-log {
        height: 1fr;
    }

    #prompt-input {
        margin-top: 1;
    }

    .section-title {
        padding-top: 1;
        text-style: bold;
    }
    """

    BINDINGS = [
        ("ctrl+n", "new_session", "New session"),
        ("ctrl+r", "refresh_panels", "Refresh"),
        ("ctrl+l", "clear_logs", "Clear logs"),
        ("ctrl+c", "quit", "Quit"),
    ]

    busy = reactive(False)

    def __init__(self, service, active_session_id: str | None = None) -> None:
        super().__init__()
        self.service = service
        self.active_session_id = active_session_id

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("Ready.", id="status-bar")
        with Horizontal(id="body"):
            with Vertical(id="left-pane", classes="pane"):
                yield Static("Sessions", classes="section-title")
                yield Static(id="sessions-panel")
                yield Static("MCP", classes="section-title")
                yield Static(id="mcp-panel")
            with Vertical(id="center-pane", classes="pane"):
                yield Static("Conversation", classes="section-title")
                yield RichLog(id="chat-log", wrap=True, highlight=True, markup=False)
                yield Input(placeholder="Type a task or /command...", id="prompt-input")
            with Vertical(id="right-pane", classes="pane"):
                yield Static("Events", classes="section-title")
                yield RichLog(id="event-log", wrap=True, highlight=True, markup=False)
                yield Static("Session / Context", classes="section-title")
                yield Static(id="context-panel")
        yield Footer()

    def on_mount(self) -> None:
        self.refresh_side_panels()
        if self.active_session_id:
            self.load_active_session_view()
        else:
            sessions = self.service.list_sessions()
            if sessions:
                self.active_session_id = sessions[0].session_id
                self.load_active_session_view()
        self._set_status("Ready. Submit a task or use /help-style commands in the input box.")

    def action_new_session(self) -> None:
        summary = self.service.create_session()
        self.active_session_id = summary.session_id
        self.refresh_side_panels()
        self.load_active_session_view()
        self._write_chat(f"Created session {summary.session_id} [{summary.title}]")
        self._set_status(f"Using session {summary.session_id}")

    def action_refresh_panels(self) -> None:
        self.refresh_side_panels()
        self.load_active_session_view()
        self._set_status("Panels refreshed.")

    def action_clear_logs(self) -> None:
        self.query_one("#chat-log", RichLog).clear()
        self.query_one("#event-log", RichLog).clear()
        self._set_status("Logs cleared.")

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if not text or self.busy:
            return

        if text.startswith("/"):
            self._handle_command(text)
            return

        self.busy = True
        self._set_status("Running agent turn...")
        self.run_prompt(text)

    @work(thread=True, exclusive=True)
    def run_prompt(self, prompt: str) -> None:
        if not self.active_session_id:
            summary = self.service.create_session()
            self.active_session_id = summary.session_id
            self.call_from_thread(self.refresh_side_panels)
            self.call_from_thread(self._write_chat, f"Created session {summary.session_id} [{summary.title}]")

        assert self.active_session_id is not None
        self.call_from_thread(self._write_chat, f"you> {prompt}")

        from .realtime import RealtimeMessage, UserMessageEnvelope

        envelope = UserMessageEnvelope(type="user_message", message=RealtimeMessage(role="user", content=prompt))
        for item in self.service.stream_user_message(self.active_session_id, envelope):
            if item.type == "event":
                self.call_from_thread(self._write_event_lines, format_event_lines(item.event))
                continue
            if item.type == "assistant_message":
                self.call_from_thread(self._write_chat, f"assistant> {item.message.content}")
                continue
            self.call_from_thread(self._write_chat, f"error> {item.error.message}")

        self.call_from_thread(self.refresh_side_panels)
        self.call_from_thread(self.load_active_session_view)
        self.call_from_thread(self._set_status, "Turn completed.")
        self.call_from_thread(self._mark_idle)

    def _handle_command(self, raw_command: str) -> None:
        command, *rest = raw_command.split(maxsplit=1)
        argument = rest[0].strip() if rest else ""

        if command in {"/exit", "/quit"}:
            self.exit()
            return
        if command == "/help":
            self._write_chat("Commands: /new /sessions /use <id> /show /mcp /exit")
            return
        if command == "/new":
            summary = self.service.create_session(title=argument or None)
            self.active_session_id = summary.session_id
            self.refresh_side_panels()
            self.load_active_session_view()
            self._write_chat(f"Created session {summary.session_id} [{summary.title}]")
            return
        if command == "/sessions":
            self._write_chat(render_sessions_text(self.service.list_sessions(), self.active_session_id))
            return
        if command == "/use":
            if not argument:
                self._write_chat("Usage: /use <session_id>")
                return
            self.active_session_id = self.service.load_session(argument).session_id
            self.refresh_side_panels()
            self.load_active_session_view()
            self._set_status(f"Using session {self.active_session_id}")
            return
        if command == "/show":
            if not self.active_session_id:
                self._write_chat("No active session.")
                return
            self._write_chat(format_session_overview(self.service.load_session(self.active_session_id)))
            return
        if command == "/mcp":
            self._write_chat(render_mcp_servers_text(self.service.list_mcp_servers()))
            return

        self._write_chat(f"Unknown command: {command}")

    def refresh_side_panels(self) -> None:
        sessions = self.service.list_sessions()
        self.query_one("#sessions-panel", Static).update(render_sessions_text(sessions, self.active_session_id))
        self.query_one("#mcp-panel", Static).update(render_mcp_servers_text(self.service.list_mcp_servers()))

    def load_active_session_view(self) -> None:
        if not self.active_session_id:
            self.query_one("#context-panel", Static).update("No active session.")
            return

        session = self.service.load_session(self.active_session_id)
        context_text = "\n\n".join(
            [
                format_session_overview(session),
                render_context_files_text(session.context_files),
            ]
        )
        self.query_one("#context-panel", Static).update(context_text)

    def _write_chat(self, line: str) -> None:
        self.query_one("#chat-log", RichLog).write(line)

    def _write_event_lines(self, lines: Iterable[str]) -> None:
        event_log = self.query_one("#event-log", RichLog)
        for line in lines:
            event_log.write(line)

    def _set_status(self, text: str) -> None:
        self.query_one("#status-bar", Static).update(text)

    def _mark_idle(self) -> None:
        self.busy = False


def run_tui(service, active_session_id: str | None = None) -> None:
    app = PiTextualApp(service=service, active_session_id=active_session_id)
    app.run()
