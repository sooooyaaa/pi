from __future__ import annotations

import sys
from pathlib import Path

import subprocess


ROOT = Path(__file__).resolve().parents[1]


def run_step(label: str, command: list[str], cwd: Path) -> None:
    print(f"[check] {label}")
    completed = subprocess.run(command, cwd=cwd)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)


def main() -> int:
    run_step("backend tests", [sys.executable, "-m", "pytest", "backend/tests", "-q"], ROOT)
    run_step("terminal help", [sys.executable, "cli.py", "--help"], ROOT)
    print("[check] all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
