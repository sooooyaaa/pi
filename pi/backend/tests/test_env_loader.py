from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from backend.app.env_loader import load_backend_env, parse_env_text


TEST_TMP_ROOT = Path(__file__).resolve().parents[1] / "_tmp_tests"
TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)


class EnvLoaderTests(unittest.TestCase):
    def test_parse_env_text_ignores_comments_and_quotes(self) -> None:
        payload = """
        # comment
        OPENAI_API_KEY=test-key
        MODEL_NAME="glm-4.7-flash"
        export OPENAI_BASE_URL='https://example.com/v1'
        """

        values = parse_env_text(payload)

        self.assertEqual(values["OPENAI_API_KEY"], "test-key")
        self.assertEqual(values["MODEL_NAME"], "glm-4.7-flash")
        self.assertEqual(values["OPENAI_BASE_URL"], "https://example.com/v1")

    def test_load_backend_env_does_not_override_existing_values_by_default(self) -> None:
        root = TEST_TMP_ROOT / f"env_loader_{uuid4().hex}"
        backend_dir = root / "backend"
        backend_dir.mkdir(parents=True, exist_ok=False)
        (backend_dir / ".env").write_text(
            "MODEL_NAME=env-model\nOPENAI_BASE_URL=https://env.example/v1\n",
            encoding="utf-8",
        )

        try:
            with patch.dict("os.environ", {"MODEL_NAME": "shell-model"}, clear=False):
                env_path = load_backend_env(root=root, skip_if_pytest=False)

                self.assertEqual(env_path, backend_dir / ".env")
                self.assertEqual(os.environ["MODEL_NAME"], "shell-model")
                self.assertEqual(os.environ["OPENAI_BASE_URL"], "https://env.example/v1")
        finally:
            shutil.rmtree(root, ignore_errors=True)
