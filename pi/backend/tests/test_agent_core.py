from __future__ import annotations

import json
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from backend.app.agent_core import AgentRunner
from backend.app.models import SessionRecord
from backend.app.pi_ai import GenerateResult, ModelMessage, ToolCall
from backend.app.tools import get_builtin_tools


TEST_TMP_ROOT = Path(__file__).resolve().parents[1] / "_tmp_tests"
TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)


class StubToolCallingModel:
    def generate(self, messages, tools=None) -> GenerateResult:
        last_message = messages[-1]
        if last_message.role == "tool":
            tool_name = last_message.name or "tool"
            return GenerateResult(
                message=ModelMessage(
                    role="assistant",
                    content=f"I executed the `{tool_name}` tool and received this result:\n\n{last_message.content or ''}",
                ),
                finish_reason="stop",
            )

        tool_call = ToolCall(id="call_read_1", name="read", arguments=json.dumps({"path": "README.md"}))
        return GenerateResult(
            message=ModelMessage(role="assistant", content=None, tool_calls=[tool_call]),
            tool_calls=[tool_call],
            finish_reason="tool_calls",
        )


class AgentCoreTests(unittest.TestCase):
    def test_runner_executes_tool_call_loop(self) -> None:
        workspace_root = TEST_TMP_ROOT / f"agent_core_{uuid4().hex}"
        workspace_root.mkdir(parents=True, exist_ok=False)

        try:
            (workspace_root / "README.md").write_text("agent core test file", encoding="utf-8")
            runner = AgentRunner(
                model=StubToolCallingModel(),
                tools=get_builtin_tools(),
                workspace_root=workspace_root,
            )
            session = SessionRecord(workspace_root=str(workspace_root))

            result = runner.run(session=session, user_content="read README.md")

            self.assertEqual(
                [event.type for event in result.events],
                [
                    "model_start",
                    "model_output",
                    "tool_call_start",
                    "tool_call_end",
                    "model_start",
                    "model_output",
                    "assistant_final",
                ],
            )
            self.assertIn("I executed the `read` tool", result.assistant_message.content)
            self.assertEqual(session.messages[-1].role, "assistant")
            self.assertEqual(session.messages[-2].role, "tool")
        finally:
            shutil.rmtree(workspace_root, ignore_errors=True)
