from __future__ import annotations

import argparse
from pathlib import Path

from backend.app.runtime import build_runtime
from backend.app.terminal import TerminalApp


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the pi-style coding agent in the terminal.")
    parser.add_argument("--prompt", help="Send one prompt and exit instead of starting an interactive terminal.")
    parser.add_argument("--session", help="Resume an existing session before sending prompts.")
    parser.add_argument("--title", help="Optional title to use when a new session is created.")
    parser.add_argument("--list-sessions", action="store_true", help="List saved sessions and exit.")
    parser.add_argument("--list-mcp", action="store_true", help="List enabled MCP servers and exit.")
    parser.add_argument("--workspace-root", help="Override the workspace root for this run.")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    workspace_root = Path(args.workspace_root).resolve() if args.workspace_root else None
    _, _, service = build_runtime(workspace_root=workspace_root)
    app = TerminalApp(service)

    try:
        if args.list_sessions:
            app.print_sessions()
            return 0

        if args.list_mcp:
            app.print_mcp_servers()
            return 0

        if args.session:
            app.use_session(args.session)

        if args.prompt:
            if not args.session and args.title:
                summary = app.create_session(title=args.title)
                app._println(f"Created session {summary.session_id} [{summary.title}]")
            app.send_prompt(args.prompt)
            return 0

        if args.title and not args.session:
            summary = app.create_session(title=args.title)
            args.session = summary.session_id

        from backend.app.tui import run_tui

        run_tui(service=service, active_session_id=args.session)
        return 0
    finally:
        service.close()


if __name__ == "__main__":
    raise SystemExit(main())
