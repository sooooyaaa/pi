from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .models import LoadedContextFile


DEFAULT_AGENTS_FILE_NAME = "AGENTS.md"
DEFAULT_MAX_CONTEXT_FILES = 8
DEFAULT_MAX_FILE_CHARS = 4_000
DEFAULT_MAX_TOTAL_CHARS = 12_000
DEFAULT_PREVIEW_CHARS = 220


@dataclass(slots=True)
class AgentsContextSnapshot:
    start_directory: Path
    files: list[LoadedContextFile]
    sections: list[str]
    total_chars: int

    def build_system_prompt(self, base_prompt: str) -> str:
        if not self.sections:
            return base_prompt

        sections = "\n\n".join(self.sections)
        return (
            f"{base_prompt.rstrip()}\n\n"
            "Project instructions were loaded from AGENTS.md files.\n"
            "Apply them from general to specific, with the nearest file taking precedence.\n\n"
            f"{sections}"
        )


def load_agents_context(
    start_directory: Path,
    *,
    stop_directory: Path | None = None,
    file_name: str = DEFAULT_AGENTS_FILE_NAME,
    max_files: int = DEFAULT_MAX_CONTEXT_FILES,
    max_file_chars: int = DEFAULT_MAX_FILE_CHARS,
    max_total_chars: int = DEFAULT_MAX_TOTAL_CHARS,
    preview_chars: int = DEFAULT_PREVIEW_CHARS,
) -> AgentsContextSnapshot:
    resolved_start = start_directory.resolve()
    resolved_stop = stop_directory.resolve() if stop_directory is not None else None
    discovered: list[tuple[Path, int]] = []
    current = resolved_start
    depth = 0

    while True:
        candidate = current / file_name
        if candidate.is_file():
            discovered.append((candidate, depth))
        if current.parent == current:
            break
        if resolved_stop is not None and current == resolved_stop:
            break
        current = current.parent
        depth += 1

    selected = list(reversed(discovered[:max_files]))
    remaining_chars = max_total_chars
    files: list[LoadedContextFile] = []
    sections: list[str] = []

    for order, (path, item_depth) in enumerate(selected, start=1):
        if remaining_chars <= 0:
            break

        content = path.read_text(encoding="utf-8", errors="replace")
        total_chars = len(content)
        allowed_chars = min(max_file_chars, remaining_chars)
        loaded_content = content[:allowed_chars]
        truncated = total_chars > allowed_chars
        display_path = _display_path(path, resolved_start)
        preview = loaded_content[:preview_chars]

        files.append(
            LoadedContextFile(
                path=display_path,
                order=order,
                depth=item_depth,
                truncated=truncated,
                chars_loaded=len(loaded_content),
                total_chars=total_chars,
                preview=preview,
            )
        )
        sections.append(f"### {display_path}\n{loaded_content.strip()}")
        remaining_chars -= len(loaded_content)

    total_loaded_chars = sum(item.chars_loaded for item in files)
    return AgentsContextSnapshot(
        start_directory=resolved_start,
        files=files,
        sections=sections,
        total_chars=total_loaded_chars,
    )


def _display_path(path: Path, start_directory: Path) -> str:
    relative = os.path.relpath(path, start_directory)
    return Path(relative).as_posix()
