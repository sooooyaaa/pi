from __future__ import annotations

import shlex
import sys
from dataclasses import dataclass
from typing import Iterable, TextIO

from .models import LoadedContextFile, SessionRecord, SessionSummary
from .realtime import AgentRealtimeService, RealtimeMessage, UserMessageEnvelope


@dataclass(slots=True)
class TerminalCommandResult:
    continue_running: bool = True


def render_sessions_text(sessions: list[SessionSummary], active_session_id: str | None = None) -> str:
    if not sessions:
        return "No saved sessions yet."

    lines: list[str] = []
    for session in sessions:
        marker = "*" if session.session_id == active_session_id else " "
        lines.append(
            f"{marker} {session.session_id} | {session.title} | {session.message_count} messages | updated {session.updated_at}"
        )
    return "\n".join(lines)


def render_mcp_servers_text(servers: Iterable[object]) -> str:
    rendered: list[str] = []
    for server in servers:
        tool_count = getattr(server, "tool_count", 0)
        rendered.append(f"{getattr(server, 'name', 'unknown')} ({tool_count} tools)")
        rendered.append(f"  command: {getattr(server, 'command', '')} {' '.join(getattr(server, 'args', []))}".rstrip())
        rendered.append(f"  cwd: {getattr(server, 'cwd', '')}")
        for tool in getattr(server, "tools", []):
            rendered.append(f"  - {getattr(tool, 'label', '')}")
            description = getattr(tool, "description", "")
            if description:
                rendered.append(f"    {description}")

    return "\n".join(rendered) if rendered else "No MCP servers are enabled."


def render_context_files_text(context_files: list[LoadedContextFile]) -> str:
    if not context_files:
        return "No AGENTS.md context files were loaded."

    lines: list[str] = []
    for item in context_files:
        location = f"{item.path} | order {item.order} | depth {item.depth}"
        if item.truncated:
            location += " | truncated"
        lines.append(location)
        if item.preview:
            lines.append(item.preview)
    return "\n".join(lines)


def format_event_lines(event) -> list[str]:
    lines: list[str] = []
    sequence_label = f"[{event.sequence}]"
    tool_label = event.metadata.get("tool_label") or event.metadata.get("tool_name")

    if event.name == "tool_call_start" and tool_label:
        return [f"{sequence_label} tool_start {tool_label}"]

    if event.name == "tool_call_end":
        if tool_label:
            lines.append(f"{sequence_label} tool_end {tool_label}")
        else:
            lines.append(f"{sequence_label} tool_end")

        bash_result = event.metadata.get("bash_result")
        if isinstance(bash_result, dict):
            stdout = str(bash_result.get("stdout", "")).strip() or "[empty]"
            stderr = str(bash_result.get("stderr", "")).strip() or "[empty]"
            exit_code = bash_result.get("exit_code")
            lines.extend(
                [
                    f"  command: {bash_result.get('command', '')}",
                    f"  stdout:\n{stdout}",
                    f"  stderr:\n{stderr}",
                    f"  exit_code: {exit_code}",
                ]
            )
            return lines

        file_preview = event.metadata.get("file_preview")
        if isinstance(file_preview, dict):
            lines.append(f"  file: {file_preview.get('path', '')} ({file_preview.get('action', '')})")
            preview_content = str(file_preview.get("content", "")).strip() or "[empty]"
            lines.append(preview_content)

        file_diff = event.metadata.get("file_diff")
        if isinstance(file_diff, dict):
            diff_text = str(file_diff.get("diff", "")).strip()
            if diff_text:
                lines.append("  diff:")
                lines.append(diff_text)

        tool_result = event.metadata.get("tool_result")
        if isinstance(tool_result, dict) and isinstance(tool_result.get("content"), str):
            lines.append(f"  result:\n{tool_result['content']}")
        return lines

    if event.name == "assistant_final":
        return [f"{sequence_label} assistant_final"]

    return [f"{sequence_label} {event.name}"]


def format_session_overview(session: SessionRecord) -> str:
    lines = [
        f"Session {session.session_id} [{session.title or 'Untitled'}]",
        f"Workspace: {session.workspace_root}",
        f"Messages: {len(session.messages)} | Events: {len(session.events)}",
    ]
    recent_messages = session.messages[-6:]
    for message in recent_messages:
        if message.role not in {"user", "assistant"}:
            continue
        label = "you" if message.role == "user" else "assistant"
        lines.append(f"{label}> {message.content}")
    return "\n".join(lines)


class TerminalApp:
    def __init__(self, service: AgentRealtimeService, output: TextIO | None = None) -> None:
        self.service = service
        self.output = output or sys.stdout
        self.active_session_id: str | None = None

    def run_interactive(self) -> int:
        self._print_welcome()
        while True:
            try:
                line = input(self._prompt())
            except EOFError:
                self._println()
                return 0
            except KeyboardInterrupt:
                self._println("\nInterrupted. Use /exit to quit cleanly.")
                continue

            text = line.strip()
            if not text:
                continue

            if text.startswith("/"):
                result = self.handle_command(text)
                if not result.continue_running:
                    return 0
                continue

            self.send_prompt(text)

    def handle_command(self, raw_command: str) -> TerminalCommandResult:
        parts = shlex.split(raw_command)
        command = parts[0].lower()
        arguments = parts[1:]

        if command in {"/exit", "/quit"}:
            self._println("Bye.")
            return TerminalCommandResult(continue_running=False)

        if command == "/help":
            self._print_help()
            return TerminalCommandResult()

        if command == "/new":
            title = " ".join(arguments).strip() or None
            summary = self.create_session(title=title)
            self._println(f"Created session {summary.session_id} [{summary.title}]")
            return TerminalCommandResult()

        if command == "/sessions":
            self.print_sessions()
            return TerminalCommandResult()

        if command == "/use":
            if not arguments:
                self._println("Usage: /use <session_id>")
                return TerminalCommandResult()
            self.use_session(arguments[0])
            return TerminalCommandResult()

        if command == "/show":
            self.print_active_session()
            return TerminalCommandResult()

        if command == "/mcp":
            self.print_mcp_servers()
            return TerminalCommandResult()

        self._println(f"Unknown command: {command}. Use /help to see available commands.")
        return TerminalCommandResult()

    def create_session(self, title: str | None = None) -> SessionSummary:
        summary = self.service.create_session(title=title)
        self.active_session_id = summary.session_id
        return summary

    def use_session(self, session_id: str) -> None:
        session = self.service.load_session(session_id)
        self.active_session_id = session.session_id
        self._println(f"Using session {session.session_id} [{session.title or 'Untitled'}]")

    def print_sessions(self) -> None:
        self._println(render_sessions_text(self.service.list_sessions(), self.active_session_id))

    def print_active_session(self) -> None:
        if not self.active_session_id:
            self._println("No active session. Use /new or /use <session_id> first.")
            return

        session = self.service.load_session(self.active_session_id)
        self._println(format_session_overview(session))

    def print_mcp_servers(self) -> None:
        self._println(render_mcp_servers_text(self.service.list_mcp_servers()))

    def send_prompt(self, prompt: str) -> None:
        if not self.active_session_id:
            summary = self.create_session()
            self._println(f"Created session {summary.session_id} [{summary.title}]")

        assert self.active_session_id is not None
        self._println(f"you> {prompt}")
        envelope = UserMessageEnvelope(type="user_message", message=RealtimeMessage(role="user", content=prompt))
        for item in self.service.stream_user_message(self.active_session_id, envelope):
            if item.type == "event":
                self._render_event(item.event)
                continue
            if item.type == "assistant_message":
                self._println(f"assistant> {item.message.content}")
                continue
            self._println(f"error> {item.error.message}")

    def _render_event(self, event) -> None:
        for line in format_event_lines(event):
            self._println(line)

    def _prompt(self) -> str:
        if not self.active_session_id:
            return "pi> "
        return f"pi:{self.active_session_id[-6:]}> "

    def _print_help(self) -> None:
        self._println("Commands:")
        self._println("  /help              Show this help message")
        self._println("  /new [title]       Create a new session")
        self._println("  /sessions          List saved sessions")
        self._println("  /use <session_id>  Switch to an existing session")
        self._println("  /show              Show the active session summary")
        self._println("  /mcp               List enabled MCP servers and tools")
        self._println("  /exit              Quit the terminal agent")
        self._println("Any non-command input is sent to the agent as a user message.")

    def _print_welcome(self) -> None:
        self._println("Pi terminal agent")
        self._println("Type /help for commands. Type your task directly to start a turn.")

    def _println(self, text: str = "") -> None:
        self.output.write(f"{text}\n")
        self.output.flush()


def render_session_summary(session: SessionRecord) -> str:
    return f"{session.session_id} [{session.title or 'Untitled'}] - {len(session.messages)} messages"
