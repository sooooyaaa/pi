from __future__ import annotations

import difflib
import os
import subprocess
import time
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

from ..models import ToolExecutionResult
from .base import (
    StructuredTool,
    Tool,
    ToolContext,
    ToolExecutionError,
    ToolRegistry,
    resolve_workspace_path,
    truncate_text,
)

FILE_PREVIEW_CHAR_LIMIT = 6000
FILE_DIFF_CHAR_LIMIT = 5000


def _relative_path(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _read_utf8_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ToolExecutionError("Only UTF-8 text files are supported.") from exc


def _preview_lines(content: str, start_line: int, end_line: int) -> str:
    lines = content.splitlines()
    if not lines:
        return "[empty file]"

    start_index = max(start_line - 1, 0)
    end_index = max(end_line, start_line)
    selected = lines[start_index:end_index]
    numbered = [f"{start_index + index + 1:>4}: {line}" for index, line in enumerate(selected)]
    return "\n".join(numbered)


def _slice_lines(content: str, start_line: int, end_line: int) -> str:
    lines = content.splitlines()
    if not lines:
        return ""

    start_index = max(start_line - 1, 0)
    end_index = max(end_line, start_line)
    return "\n".join(lines[start_index:end_index])


def _truncate_preview(content: str, limit: int = FILE_PREVIEW_CHAR_LIMIT) -> tuple[str, bool]:
    if len(content) <= limit:
        return content, False
    return content[:limit], True


def _read_text_for_diff(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return "[previous file content omitted: existing file is not UTF-8 text]"


def _detect_language(path: Path) -> str:
    suffix = path.suffix.lower()
    language_by_suffix = {
        ".py": "python",
        ".ts": "typescript",
        ".tsx": "tsx",
        ".js": "javascript",
        ".jsx": "jsx",
        ".json": "json",
        ".md": "markdown",
        ".css": "css",
        ".html": "html",
        ".yml": "yaml",
        ".yaml": "yaml",
        ".sh": "shell",
        ".ps1": "powershell",
        ".txt": "text",
    }
    return language_by_suffix.get(suffix, "text")


class FilePreviewPayload(BaseModel):
    path: str
    action: Literal["read", "write", "edit"]
    content: str
    truncated: bool
    language: str
    start_line: int | None = None
    end_line: int | None = None
    total_lines: int | None = None


class FileDiffPayload(BaseModel):
    path: str
    action: Literal["write", "edit"]
    before: str
    after: str
    diff: str
    before_truncated: bool
    after_truncated: bool
    diff_truncated: bool


def _build_file_preview(
    *,
    path: Path,
    root: Path,
    action: Literal["read", "write", "edit"],
    content: str,
    start_line: int | None = None,
    end_line: int | None = None,
    total_lines: int | None = None,
) -> FilePreviewPayload:
    preview_content, truncated = _truncate_preview(content)
    return FilePreviewPayload(
        path=_relative_path(path, root),
        action=action,
        content=preview_content,
        truncated=truncated,
        language=_detect_language(path),
        start_line=start_line,
        end_line=end_line,
        total_lines=total_lines,
    )


def _build_file_diff(
    *,
    path: Path,
    root: Path,
    action: Literal["write", "edit"],
    before: str,
    after: str,
) -> FileDiffPayload:
    relative_path = _relative_path(path, root)
    diff_text = "\n".join(
        difflib.unified_diff(
            before.splitlines(),
            after.splitlines(),
            fromfile=f"a/{relative_path}",
            tofile=f"b/{relative_path}",
            lineterm="",
        )
    )
    before_preview, before_truncated = _truncate_preview(before, limit=FILE_DIFF_CHAR_LIMIT)
    after_preview, after_truncated = _truncate_preview(after, limit=FILE_DIFF_CHAR_LIMIT)
    diff_preview, diff_truncated = _truncate_preview(diff_text or "[no textual diff available]", limit=FILE_DIFF_CHAR_LIMIT)
    return FileDiffPayload(
        path=relative_path,
        action=action,
        before=before_preview,
        after=after_preview,
        diff=diff_preview,
        before_truncated=before_truncated,
        after_truncated=after_truncated,
        diff_truncated=diff_truncated,
    )


class ReadToolInput(BaseModel):
    path: str = Field(min_length=1, description="Path to a UTF-8 text file inside the workspace.")
    start_line: int = Field(default=1, ge=1, description="1-based starting line number.")
    end_line: int | None = Field(default=None, ge=1, description="1-based inclusive end line number.")

    @model_validator(mode="after")
    def validate_line_range(self) -> "ReadToolInput":
        if self.end_line is not None and self.end_line < self.start_line:
            raise ValueError("end_line must be greater than or equal to start_line.")
        return self


class ReadToolOutput(BaseModel):
    path: str
    start_line: int
    end_line: int
    total_lines: int
    content: str
    file_preview: FilePreviewPayload


class WriteToolInput(BaseModel):
    path: str = Field(min_length=1, description="Path to the file to create or overwrite.")
    content: str = Field(description="UTF-8 text content to write to the file.")


class WriteToolOutput(BaseModel):
    path: str
    created: bool
    chars_written: int
    line_count: int
    file_preview: FilePreviewPayload
    file_diff: FileDiffPayload


class EditToolInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    path: str = Field(min_length=1, description="Path to the file that should be edited.")
    old_string: str = Field(
        min_length=1,
        validation_alias=AliasChoices("old_string", "old_text"),
        description="Exact text that must be replaced.",
    )
    new_string: str = Field(
        validation_alias=AliasChoices("new_string", "new_text"),
        description="Replacement text.",
    )
    replace_all: bool = Field(
        default=False,
        description="Replace every exact match. When false, the tool rejects ambiguous multiple matches.",
    )


class EditToolOutput(BaseModel):
    path: str
    replacements: int
    replace_all: bool
    file_preview: FilePreviewPayload
    file_diff: FileDiffPayload


class BashToolInput(BaseModel):
    command: str = Field(min_length=1, description="Shell command to run from the workspace root.")
    timeout_seconds: int = Field(default=20, ge=1, le=120, description="Maximum execution time in seconds.")


class BashToolOutput(BaseModel):
    command: str
    shell: str
    stdout: str
    stderr: str
    exit_code: int | None
    timed_out: bool
    duration_ms: int


class ReadTool(StructuredTool):
    name = "read"
    description = "Read a UTF-8 text file with optional line bounds."
    input_model = ReadToolInput
    output_model = ReadToolOutput

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolExecutionResult:
        payload = self.input_model.model_validate(arguments)
        path = resolve_workspace_path(context.workspace_root, payload.path)

        if not path.exists():
            raise ToolExecutionError(f"File not found: {payload.path}")
        if not path.is_file():
            raise ToolExecutionError(f"Path is not a file: {payload.path}")

        content = _read_utf8_text(path)
        lines = content.splitlines()
        total_lines = len(lines)
        end_line = payload.end_line or (payload.start_line + 199)
        normalized_end_line = min(max(end_line, payload.start_line), max(total_lines, payload.start_line))
        preview = _preview_lines(content, payload.start_line, normalized_end_line)
        selected_content = _slice_lines(content, payload.start_line, normalized_end_line)

        result = self.output_model(
            path=_relative_path(path, context.workspace_root),
            start_line=payload.start_line,
            end_line=normalized_end_line,
            total_lines=total_lines,
            content=preview,
            file_preview=_build_file_preview(
                path=path,
                root=context.workspace_root,
                action="read",
                content=selected_content,
                start_line=payload.start_line,
                end_line=normalized_end_line,
                total_lines=total_lines,
            ),
        )
        return ToolExecutionResult(
            success=True,
            output=(
                f"Read `{result.path}` lines {result.start_line}-{result.end_line} "
                f"of {result.total_lines} total lines.\n\n{result.content}"
            ),
            metadata=result.model_dump(),
        )


class WriteTool(StructuredTool):
    name = "write"
    description = "Create or overwrite a UTF-8 text file, creating parent directories when needed."
    input_model = WriteToolInput
    output_model = WriteToolOutput

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolExecutionResult:
        payload = self.input_model.model_validate(arguments)
        path = resolve_workspace_path(context.workspace_root, payload.path)

        if path.exists() and path.is_dir():
            raise ToolExecutionError(f"Path is a directory, not a file: {payload.path}")

        created = not path.exists()
        before_content = _read_text_for_diff(path) if path.exists() else ""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload.content, encoding="utf-8")

        result = self.output_model(
            path=_relative_path(path, context.workspace_root),
            created=created,
            chars_written=len(payload.content),
            line_count=len(payload.content.splitlines()) or (1 if payload.content else 0),
            file_preview=_build_file_preview(
                path=path,
                root=context.workspace_root,
                action="write",
                content=payload.content,
                total_lines=len(payload.content.splitlines()) or (1 if payload.content else 0),
            ),
            file_diff=_build_file_diff(
                path=path,
                root=context.workspace_root,
                action="write",
                before=before_content,
                after=payload.content,
            ),
        )
        verb = "Created" if result.created else "Overwrote"
        return ToolExecutionResult(
            success=True,
            output=(
                f"{verb} `{result.path}` with {result.chars_written} characters "
                f"across {result.line_count} line(s).\n\nPreview:\n{truncate_text(result.file_preview.content, limit=400)}"
            ),
            metadata=result.model_dump(),
        )


class EditTool(StructuredTool):
    name = "edit"
    description = "Replace text in a UTF-8 file using an exact string match."
    input_model = EditToolInput
    output_model = EditToolOutput

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolExecutionResult:
        payload = self.input_model.model_validate(arguments)
        path = resolve_workspace_path(context.workspace_root, payload.path)

        if not path.exists():
            raise ToolExecutionError(f"File not found: {payload.path}")
        if not path.is_file():
            raise ToolExecutionError(f"Path is not a file: {payload.path}")

        content = _read_utf8_text(path)
        before_content = content
        occurrences = content.count(payload.old_string)
        if occurrences == 0:
            raise ToolExecutionError("The edit tool could not find old_string in the target file.")
        if occurrences > 1 and not payload.replace_all:
            raise ToolExecutionError(
                "The edit tool found multiple matches for old_string. "
                "Use replace_all=true or provide a more specific old_string."
            )

        replacements = occurrences if payload.replace_all else 1
        updated = (
            content.replace(payload.old_string, payload.new_string)
            if payload.replace_all
            else content.replace(payload.old_string, payload.new_string, 1)
        )
        path.write_text(updated, encoding="utf-8")

        result = self.output_model(
            path=_relative_path(path, context.workspace_root),
            replacements=replacements,
            replace_all=payload.replace_all,
            file_preview=_build_file_preview(
                path=path,
                root=context.workspace_root,
                action="edit",
                content=updated,
                total_lines=len(updated.splitlines()) or (1 if updated else 0),
            ),
            file_diff=_build_file_diff(
                path=path,
                root=context.workspace_root,
                action="edit",
                before=before_content,
                after=updated,
            ),
        )
        return ToolExecutionResult(
            success=True,
            output=(
                f"Updated `{result.path}` with {result.replacements} exact replacement(s). "
                f"replace_all={str(result.replace_all).lower()}.\n\nPreview:\n{truncate_text(result.file_preview.content, limit=400)}"
            ),
            metadata=result.model_dump(),
        )


class BashTool(StructuredTool):
    name = "bash"
    description = "Run a shell command from the workspace root with a timeout."
    input_model = BashToolInput
    output_model = BashToolOutput

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolExecutionResult:
        payload = self.input_model.model_validate(arguments)
        shell_name = "powershell" if os.name == "nt" else "bash"
        shell_command = (
            ["powershell.exe", "-NoProfile", "-Command", payload.command]
            if os.name == "nt"
            else ["bash", "-lc", payload.command]
        )
        started_at = time.perf_counter()

        try:
            completed = subprocess.run(
                shell_command,
                cwd=context.workspace_root,
                capture_output=True,
                text=True,
                timeout=payload.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            result = self.output_model(
                command=payload.command,
                shell=shell_name,
                stdout=(exc.stdout or "").rstrip(),
                stderr=(exc.stderr or "").rstrip(),
                exit_code=None,
                timed_out=True,
                duration_ms=duration_ms,
            )
            return ToolExecutionResult(
                success=False,
                output=truncate_text(
                    f"Command timed out after {payload.timeout_seconds} second(s).\n\n"
                    f"stdout:\n{result.stdout or '[empty]'}\n\n"
                    f"stderr:\n{result.stderr or '[empty]'}"
                ),
                metadata=result.model_dump(),
            )

        duration_ms = int((time.perf_counter() - started_at) * 1000)
        result = self.output_model(
            command=payload.command,
            shell=shell_name,
            stdout=completed.stdout.rstrip(),
            stderr=completed.stderr.rstrip(),
            exit_code=completed.returncode,
            timed_out=False,
            duration_ms=duration_ms,
        )

        chunks = [
            f"stdout:\n{result.stdout or '[empty]'}",
            f"stderr:\n{result.stderr or '[empty]'}",
            f"exit_code: {result.exit_code}",
            f"duration_ms: {result.duration_ms}",
        ]
        return ToolExecutionResult(
            success=completed.returncode == 0,
            output=truncate_text("\n\n".join(chunks)),
            metadata=result.model_dump(),
        )


def get_builtin_tool_registry() -> ToolRegistry:
    return ToolRegistry([ReadTool(), WriteTool(), EditTool(), BashTool()])


def get_builtin_tools() -> list[Tool]:
    return get_builtin_tool_registry().list()
