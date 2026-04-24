from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path
from uuid import uuid4

from backend.app.mcp import MCPStdioClient, MCPToolManager, ResolvedMCPServerConfig


TEST_TMP_ROOT = Path(__file__).resolve().parents[1] / "_tmp_tests"
TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
FAKE_MCP_SERVER = Path(__file__).resolve().parent / "fixtures" / "fake_mcp_server.py"


class MCPTests(unittest.TestCase):
    def test_stdio_client_lists_tools_and_calls_tools(self) -> None:
        workspace_root = TEST_TMP_ROOT / f"mcp_{uuid4().hex}"
        workspace_root.mkdir(parents=True, exist_ok=False)
        client = MCPStdioClient(
            ResolvedMCPServerConfig(
                name="demo",
                command=sys.executable,
                args=[str(FAKE_MCP_SERVER)],
                env={},
                cwd=workspace_root,
                config_path=workspace_root / "mcp_servers.json",
            )
        )

        try:
            tools = client.list_tools()
            self.assertEqual(len(tools), 1)
            self.assertEqual(tools[0].name, "echo_text")
            self.assertEqual(tools[0].input_schema["required"], ["text"])

            result = client.call_tool("echo_text", {"text": "hello"})
            self.assertFalse(result.is_error)
            self.assertEqual(result.structured_content["echoed"], "hello")
            self.assertEqual(result.to_text(), "MCP echo: hello")
        finally:
            client.close()
            shutil.rmtree(workspace_root, ignore_errors=True)

    def test_tool_manager_loads_configured_mcp_tools(self) -> None:
        workspace_root = TEST_TMP_ROOT / f"mcp_{uuid4().hex}"
        workspace_root.mkdir(parents=True, exist_ok=False)
        try:
            config_path = workspace_root / "backend" / "mcp_servers.json"
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(
                json.dumps(
                    {
                        "servers": [
                            {
                                "name": "demo",
                                "command": sys.executable,
                                "args": [str(FAKE_MCP_SERVER)],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            manager = MCPToolManager.from_workspace(workspace_root)
            try:
                self.assertEqual(len(manager.summaries), 1)
                self.assertEqual(manager.summaries[0].name, "demo")
                self.assertEqual(manager.summaries[0].tools[0].label, "demo.echo_text")

                tool = manager.registry.get("mcp_demo_echo_text")
                self.assertIsNotNone(tool)
                result = tool.execute({"text": "from manager"}, None)  # type: ignore[arg-type]
                self.assertTrue(result.success)
                self.assertEqual(result.metadata["mcp_server"], "demo")
                self.assertEqual(result.metadata["tool_label"], "demo.echo_text")
                self.assertEqual(result.metadata["mcp_result"]["content"], "MCP echo: from manager")
            finally:
                manager.close()
        finally:
            shutil.rmtree(workspace_root, ignore_errors=True)
