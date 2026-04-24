from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from backend.app.tools import (
    BashTool,
    EditTool,
    ReadTool,
    ToolContext,
    ToolExecutionError,
    WriteTool,
    get_builtin_tool_registry,
)


TEST_TMP_ROOT = Path(__file__).resolve().parents[1] / "_tmp_tests"
TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)


class ToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace_root = TEST_TMP_ROOT / f"tools_{uuid4().hex}"
        self.workspace_root.mkdir(parents=True, exist_ok=False)
        self.context = ToolContext(workspace_root=self.workspace_root)

    def tearDown(self) -> None:
        shutil.rmtree(self.workspace_root, ignore_errors=True)

    def test_builtin_tool_registry_exposes_schemas(self) -> None:
        registry = get_builtin_tool_registry()

        self.assertEqual(
            [spec.name for spec in registry.specs()],
            ["read", "write", "edit", "bash"],
        )
        self.assertIn("properties", registry.specs()[0].input_schema)
        self.assertIn("properties", registry.specs()[0].output_schema)

    def test_read_tool_reads_utf8_text_and_checks_workspace_boundaries(self) -> None:
        target = self.workspace_root / "notes.txt"
        target.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")

        result = ReadTool().execute({"path": "notes.txt", "start_line": 2, "end_line": 3}, self.context)

        self.assertTrue(result.success)
        self.assertEqual(result.metadata["path"], "notes.txt")
        self.assertEqual(result.metadata["start_line"], 2)
        self.assertEqual(result.metadata["end_line"], 3)
        self.assertEqual(result.metadata["file_preview"]["path"], "notes.txt")
        self.assertEqual(result.metadata["file_preview"]["action"], "read")
        self.assertIn("beta\ngamma", result.metadata["file_preview"]["content"])
        self.assertIn("2: beta", result.output)
        self.assertIn("3: gamma", result.output)

        with self.assertRaises(ToolExecutionError):
            ReadTool().execute({"path": "../outside.txt"}, self.context)

    def test_write_tool_creates_and_overwrites_files(self) -> None:
        tool = WriteTool()

        created = tool.execute({"path": "scratch/hello.py", "content": "print('hi')\n"}, self.context)
        overwritten = tool.execute({"path": "scratch/hello.py", "content": "print('bye')\n"}, self.context)

        self.assertTrue(created.success)
        self.assertTrue(created.metadata["created"])
        self.assertEqual(created.metadata["file_diff"]["before"], "")
        self.assertIn("print('hi')", created.metadata["file_diff"]["after"])
        self.assertFalse(overwritten.metadata["created"])
        self.assertEqual(overwritten.metadata["file_preview"]["path"], "scratch/hello.py")
        self.assertEqual(overwritten.metadata["file_preview"]["action"], "write")
        self.assertEqual(overwritten.metadata["file_diff"]["action"], "write")
        self.assertIn("print('hi')", overwritten.metadata["file_diff"]["before"])
        self.assertIn("print('bye')", overwritten.metadata["file_diff"]["after"])
        self.assertIn("--- a/scratch/hello.py", overwritten.metadata["file_diff"]["diff"])
        self.assertIn("print('bye')", overwritten.metadata["file_preview"]["content"])
        self.assertEqual((self.workspace_root / "scratch" / "hello.py").read_text(encoding="utf-8"), "print('bye')\n")

    def test_edit_tool_requires_exact_target_and_reports_failures(self) -> None:
        target = self.workspace_root / "app.py"
        target.write_text("alpha\nbeta\nbeta\n", encoding="utf-8")
        tool = EditTool()

        with self.assertRaises(ToolExecutionError) as ambiguous_error:
            tool.execute({"path": "app.py", "old_string": "beta", "new_string": "delta"}, self.context)
        self.assertIn("multiple matches", str(ambiguous_error.exception))

        result = tool.execute(
            {
                "path": "app.py",
                "old_string": "beta",
                "new_string": "delta",
                "replace_all": True,
            },
            self.context,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.metadata["replacements"], 2)
        self.assertEqual(result.metadata["file_preview"]["path"], "app.py")
        self.assertEqual(result.metadata["file_preview"]["action"], "edit")
        self.assertEqual(result.metadata["file_diff"]["action"], "edit")
        self.assertIn("alpha\nbeta\nbeta\n", result.metadata["file_diff"]["before"])
        self.assertIn("alpha\ndelta\ndelta\n", result.metadata["file_diff"]["after"])
        self.assertIn("+delta", result.metadata["file_diff"]["diff"])
        self.assertIn("delta", result.metadata["file_preview"]["content"])
        self.assertEqual(target.read_text(encoding="utf-8"), "alpha\ndelta\ndelta\n")

        with self.assertRaises(ToolExecutionError) as missing_error:
            tool.execute({"path": "app.py", "old_string": "missing", "new_string": "x"}, self.context)
        self.assertIn("could not find old_string", str(missing_error.exception))

    def test_bash_tool_returns_stdout_stderr_and_exit_code(self) -> None:
        tool = BashTool()
        command = (
            "Write-Output 'hello from bash'; [Console]::Error.WriteLine('oops from bash')"
            if os.name == "nt"
            else "printf 'hello from bash\\n'; printf 'oops from bash\\n' 1>&2"
        )

        result = tool.execute({"command": command, "timeout_seconds": 5}, self.context)

        self.assertTrue(result.success)
        self.assertEqual(result.metadata["exit_code"], 0)
        self.assertEqual(result.metadata["timed_out"], False)
        self.assertIn("hello from bash", result.metadata["stdout"])
        self.assertIn("oops from bash", result.metadata["stderr"])

    def test_bash_tool_returns_timeout_result(self) -> None:
        tool = BashTool()
        command = "Start-Sleep -Seconds 2" if os.name == "nt" else "sleep 2"

        result = tool.execute({"command": command, "timeout_seconds": 1}, self.context)

        self.assertFalse(result.success)
        self.assertTrue(result.metadata["timed_out"])
        self.assertIsNone(result.metadata["exit_code"])
        self.assertIn("timed out", result.output.lower())
