from __future__ import annotations

import argparse
import signal
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the terminal coding agent.")
    parser.add_argument("--session", help="Resume an existing session when starting the terminal.")
    parser.add_argument("--title", help="Create the first terminal session with a title.")
    parser.add_argument("--prompt", help="Run one prompt in terminal mode and exit.")
    return parser


def spawn_terminal(
    session: str | None = None,
    title: str | None = None,
    prompt: str | None = None,
) -> subprocess.Popen[str]:
    command = [sys.executable, "cli.py"]
    if session:
        command.extend(["--session", session])
    if title:
        command.extend(["--title", title])
    if prompt:
        command.extend(["--prompt", prompt])
    return subprocess.Popen(command, cwd=ROOT)


def wait_for_single(process: subprocess.Popen[str]) -> int:
    try:
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        return process.wait()


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if sys.platform != "win32":
        signal.signal(signal.SIGINT, signal.default_int_handler)

    print("Starting terminal agent...")
    return wait_for_single(spawn_terminal(session=args.session, title=args.title, prompt=args.prompt))


if __name__ == "__main__":
    raise SystemExit(main())
