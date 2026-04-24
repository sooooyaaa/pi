from __future__ import annotations

import os
import sys
from pathlib import Path


def parse_env_text(text: str) -> dict[str, str]:
    values: dict[str, str] = {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if line.startswith("export "):
            line = line[7:].strip()

        key, separator, value = line.partition("=")
        if not separator or not key.strip():
            continue

        normalized_value = value.strip()
        if len(normalized_value) >= 2 and normalized_value[0] == normalized_value[-1] and normalized_value[0] in {"'", '"'}:
            normalized_value = normalized_value[1:-1]

        values[key.strip()] = normalized_value

    return values


def load_backend_env(
    root: Path | None = None,
    *,
    override: bool = False,
    skip_if_pytest: bool = True,
) -> Path | None:
    if skip_if_pytest and "pytest" in sys.modules:
        return None

    project_root = root or Path(__file__).resolve().parents[2]
    env_path = project_root / "backend" / ".env"
    if not env_path.exists():
        return None

    values = parse_env_text(env_path.read_text(encoding="utf-8"))
    for key, value in values.items():
        if override or key not in os.environ:
            os.environ[key] = value

    return env_path
