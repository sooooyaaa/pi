from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
from typing import Any

from pydantic import BaseModel, Field

from .config import ResolvedMCPServerConfig


class MCPClientError(RuntimeError):
    pass


class MCPToolDescriptor(BaseModel):
    name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict, alias="inputSchema")


class MCPToolCallResult(BaseModel):
    content: list[dict[str, Any]] = Field(default_factory=list)
    structured_content: Any = Field(default=None, alias="structuredContent")
    is_error: bool = Field(default=False, alias="isError")
    raw_result: dict[str, Any] = Field(default_factory=dict)

    def to_text(self) -> str:
        chunks: list[str] = []
        for item in self.content:
            if item.get("type") == "text" and isinstance(item.get("text"), str):
                chunks.append(item["text"])
                continue

            if item.get("type") == "resource" and isinstance(item.get("resource"), dict):
                resource = item["resource"]
                text_value = resource.get("text")
                if isinstance(text_value, str):
                    chunks.append(text_value)
                    continue

            chunks.append(json.dumps(item, ensure_ascii=False, indent=2))

        if not chunks and self.structured_content is not None:
            chunks.append(json.dumps(self.structured_content, ensure_ascii=False, indent=2))

        return "\n\n".join(chunk for chunk in chunks if chunk).strip() or "[empty MCP result]"


class MCPStdioClient:
    def __init__(self, config: ResolvedMCPServerConfig) -> None:
        self.config = config
        self._process: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._messages: queue.Queue[dict[str, Any]] = queue.Queue()
        self._lock = threading.Lock()
        self._request_id = 0
        self._initialized = False

    def close(self) -> None:
        with self._lock:
            process = self._process
            self._process = None
            self._initialized = False

        if process is None:
            return

        try:
            if process.stdin:
                process.stdin.close()
        except OSError:
            pass

        try:
            process.terminate()
            process.wait(timeout=1)
        except Exception:
            process.kill()
            process.wait(timeout=1)

    def list_tools(self) -> list[MCPToolDescriptor]:
        self._ensure_initialized()
        tools: list[MCPToolDescriptor] = []
        cursor: str | None = None

        with self._lock:
            while True:
                params = {"cursor": cursor} if cursor else {}
                result = self._request_locked("tools/list", params, timeout=self.config.tool_timeout_seconds)
                batch = result.get("tools", [])
                if not isinstance(batch, list):
                    raise MCPClientError(f"MCP server `{self.config.name}` returned an invalid tools/list payload.")
                tools.extend(MCPToolDescriptor.model_validate(item) for item in batch)

                next_cursor = result.get("nextCursor")
                if not isinstance(next_cursor, str) or not next_cursor:
                    break
                cursor = next_cursor

        return tools

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> MCPToolCallResult:
        self._ensure_initialized()
        with self._lock:
            result = self._request_locked(
                "tools/call",
                {"name": tool_name, "arguments": arguments},
                timeout=self.config.tool_timeout_seconds,
            )

        if not isinstance(result, dict):
            raise MCPClientError(f"MCP server `{self.config.name}` returned an invalid tools/call payload.")

        return MCPToolCallResult.model_validate({**result, "raw_result": result})

    def _ensure_initialized(self) -> None:
        with self._lock:
            self._ensure_process_locked()
            if self._initialized:
                return

            result = self._request_locked(
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {
                        "name": "pi-style-coding-agent",
                        "version": "0.1.0",
                    },
                },
                timeout=self.config.startup_timeout_seconds,
            )
            if not isinstance(result, dict):
                raise MCPClientError(f"MCP server `{self.config.name}` returned an invalid initialize payload.")

            self._notify_locked("notifications/initialized")
            self._initialized = True

    def _ensure_process_locked(self) -> None:
        if self._process and self._process.poll() is None:
            return

        command = [self.config.command, *self.config.args]
        environment = {**os.environ, **self.config.env}
        try:
            self._process = subprocess.Popen(
                command,
                cwd=self.config.cwd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                bufsize=1,
                env=environment,
            )
        except OSError as exc:
            raise MCPClientError(f"Failed to start MCP server `{self.config.name}`: {exc}") from exc

        self._initialized = False
        self._messages = queue.Queue()
        self._reader_thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._reader_thread.start()

    def _notify_locked(self, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "method": method,
        }
        if params:
            payload["params"] = params
        self._write_locked(payload)

    def _request_locked(self, method: str, params: dict[str, Any] | None, timeout: float) -> dict[str, Any]:
        self._request_id += 1
        request_id = self._request_id
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }
        if params:
            payload["params"] = params
        self._write_locked(payload)

        while True:
            try:
                message = self._messages.get(timeout=timeout)
            except queue.Empty as exc:
                raise MCPClientError(
                    f"MCP server `{self.config.name}` timed out while handling `{method}`."
                ) from exc

            if message.get("__mcp_eof__"):
                raise MCPClientError(f"MCP server `{self.config.name}` closed unexpectedly.")

            if "error" in message and message.get("id") == request_id:
                error = message["error"]
                raise MCPClientError(
                    f"MCP server `{self.config.name}` returned an error for `{method}`: {error.get('message', error)}"
                )

            if message.get("id") != request_id:
                continue

            result = message.get("result")
            if not isinstance(result, dict):
                raise MCPClientError(f"MCP server `{self.config.name}` returned an invalid result for `{method}`.")
            return result

    def _write_locked(self, payload: dict[str, Any]) -> None:
        if self._process is None or self._process.stdin is None:
            raise MCPClientError(f"MCP server `{self.config.name}` is not running.")

        try:
            self._process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._process.stdin.flush()
        except OSError as exc:
            raise MCPClientError(f"Failed to write to MCP server `{self.config.name}`: {exc}") from exc

    def _reader_loop(self) -> None:
        stdout = self._process.stdout if self._process else None
        if stdout is None:
            self._messages.put({"__mcp_eof__": True})
            return

        while True:
            line = stdout.readline()
            if line == "":
                self._messages.put({"__mcp_eof__": True})
                return

            raw = line.strip()
            if not raw:
                continue

            try:
                payload = json.loads(raw)
            except ValueError:
                self._messages.put(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"message": f"Invalid JSON from MCP server `{self.config.name}`."},
                    }
                )
                continue

            if isinstance(payload, dict):
                self._messages.put(payload)
