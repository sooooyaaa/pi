from __future__ import annotations

import unittest

from textual.widgets import Static

from backend.app.tui import PiTextualApp

from .test_terminal import StubTerminalService


class TUITests(unittest.IsolatedAsyncioTestCase):
    async def test_tui_mounts_and_renders_basic_panels(self) -> None:
        app = PiTextualApp(service=StubTerminalService())

        async with app.run_test() as pilot:
            await pilot.pause()

            sessions_panel = app.query_one("#sessions-panel", Static)
            mcp_panel = app.query_one("#mcp-panel", Static)
            context_panel = app.query_one("#context-panel", Static)

            self.assertIn("First session", str(sessions_panel.renderable))
            self.assertIn("demo.echo_text", str(mcp_panel.renderable))
            self.assertIn("Session", str(context_panel.renderable))
