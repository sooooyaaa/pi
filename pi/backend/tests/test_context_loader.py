from __future__ import annotations

import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from backend.app.context_loader import load_agents_context


TEST_TMP_ROOT = Path(__file__).resolve().parents[1] / "_tmp_tests"
TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)


class AgentsContextLoaderTests(unittest.TestCase):
    def test_loader_discovers_agents_files_from_current_directory_upward(self) -> None:
        root = TEST_TMP_ROOT / f"context_{uuid4().hex}"
        workspace_root = root / "project" / "app"
        workspace_root.mkdir(parents=True, exist_ok=False)

        try:
            (root / "AGENTS.md").write_text("root instructions", encoding="utf-8")
            (root / "project" / "AGENTS.md").write_text("project instructions", encoding="utf-8")
            (workspace_root / "AGENTS.md").write_text("local instructions", encoding="utf-8")

            snapshot = load_agents_context(workspace_root, stop_directory=root)

            self.assertEqual(
                [item.path for item in snapshot.files],
                ["../../AGENTS.md", "../AGENTS.md", "AGENTS.md"],
            )
            self.assertEqual([item.order for item in snapshot.files], [1, 2, 3])
            prompt = snapshot.build_system_prompt("Base prompt")
            self.assertLess(prompt.index("root instructions"), prompt.index("project instructions"))
            self.assertLess(prompt.index("project instructions"), prompt.index("local instructions"))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_loader_applies_per_file_and_total_length_limits(self) -> None:
        root = TEST_TMP_ROOT / f"context_{uuid4().hex}"
        root.mkdir(parents=True, exist_ok=False)

        try:
            (root / "AGENTS.md").write_text("A" * 120, encoding="utf-8")

            snapshot = load_agents_context(
                root,
                stop_directory=root,
                max_file_chars=40,
                max_total_chars=50,
                preview_chars=20,
            )

            self.assertEqual(len(snapshot.files), 1)
            self.assertTrue(snapshot.files[0].truncated)
            self.assertEqual(snapshot.files[0].chars_loaded, 40)
            self.assertEqual(snapshot.total_chars, 40)
            self.assertEqual(len(snapshot.files[0].preview), 20)
        finally:
            shutil.rmtree(root, ignore_errors=True)
