from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ..models import ToolExecutionResult
from ..tools.base import Tool, ToolContext, ToolRegistry
from .client import MCPClientError, MCPStdioClient, MCPToolCallResult, MCPToolDescriptor
from .config import ResolvedMCPServerConfig, load_mcp_server_configs


class MCPToolSummary(BaseModel):
    internal_name: str
    tool_name: str
    label: str
    description: str = ""


class MCPServerRuntimeSummary(BaseModel):
    name: str
    command: str
    args: list[str] = Field(default_factory=list)
    cwd: str
    tool_count: int
    tools: list[MCPToolSummary] = Field(default_factory=list)


def _sanitize_tool_segment(value: str) -> str:
    sanitized = re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("_")
    return sanitized or "tool"


def _build_internal_tool_name(server_name: str, tool_name: str) -> str:
    base = f"mcp_{_sanitize_tool_segment(server_name)}_{_sanitize_tool_segment(tool_name)}"
    if len(base) <= 60:
        return base

    digest = hashlib.sha1(f"{server_name}:{tool_name}".encode("utf-8")).hexdigest()[:8]
    return f"{base[:51]}_{digest}"


class MCPToolAdapter(Tool):
    source = "mcp"

    def __init__(self, client: MCPStdioClient, server_name: str, descriptor: MCPToolDescriptor) -> None:
        self.client = client
        self.server_name = server_name
        self.mcp_tool_name = descriptor.name
        self.tool_label = f"{server_name}.{descriptor.name}"
        self.name = _build_internal_tool_name(server_name, descriptor.name)
        self.description = descriptor.description or f"MCP tool `{descriptor.name}` from server `{server_name}`."
        self.input_schema = descriptor.input_schema or {"type": "object", "properties": {}}
        self.output_schema = {
            "type": "object",
            "properties": {
                "server_name": {"type": "string"},
                "tool_name": {"type": "string"},
                "label": {"type": "string"},
                "is_error": {"type": "boolean"},
                "content": {"type": "string"},
                "structured_content": {},
                "raw_result": {"type": "object"},
            },
            "required": ["server_name", "tool_name", "label", "is_error", "content"],
        }

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolExecutionResult:
        del context
        try:
            result = self.client.call_tool(self.mcp_tool_name, arguments)
        except MCPClientError as exc:
            return ToolExecutionResult(
                success=False,
                output=str(exc),
                metadata={
                    "tool_source": "mcp",
                    "mcp_server": self.server_name,
                    "mcp_tool": self.mcp_tool_name,
                    "tool_label": self.tool_label,
                },
            )

        return self._to_execution_result(result)

    def _to_execution_result(self, result: MCPToolCallResult) -> ToolExecutionResult:
        text_output = result.to_text()
        metadata = {
            "tool_source": "mcp",
            "mcp_server": self.server_name,
            "mcp_tool": self.mcp_tool_name,
            "tool_label": self.tool_label,
            "mcp_result": {
                "server_name": self.server_name,
                "tool_name": self.mcp_tool_name,
                "label": self.tool_label,
                "is_error": result.is_error,
                "content": text_output,
                "structured_content": result.structured_content,
                "raw_result": result.raw_result,
            },
        }
        return ToolExecutionResult(
            success=not result.is_error,
            output=text_output,
            metadata=metadata,
        )


class MCPToolManager:
    def __init__(self, clients: list[MCPStdioClient], registry: ToolRegistry, summaries: list[MCPServerRuntimeSummary]) -> None:
        self.clients = clients
        self.registry = registry
        self.summaries = summaries

    @classmethod
    def from_workspace(cls, workspace_root: Path) -> "MCPToolManager":
        configs = load_mcp_server_configs(workspace_root)
        if not configs:
            return cls(clients=[], registry=ToolRegistry(), summaries=[])

        clients: list[MCPStdioClient] = []
        registry = ToolRegistry()
        summaries: list[MCPServerRuntimeSummary] = []

        try:
            for config in configs:
                client = MCPStdioClient(config)
                clients.append(client)
                descriptors = client.list_tools()

                tools: list[MCPToolSummary] = []
                for descriptor in descriptors:
                    adapter = MCPToolAdapter(client=client, server_name=config.name, descriptor=descriptor)
                    registry.register(adapter)
                    tools.append(
                        MCPToolSummary(
                            internal_name=adapter.name,
                            tool_name=descriptor.name,
                            label=adapter.tool_label,
                            description=adapter.description,
                        )
                    )

                summaries.append(
                    MCPServerRuntimeSummary(
                        name=config.name,
                        command=config.command,
                        args=config.args,
                        cwd=str(config.cwd),
                        tool_count=len(tools),
                        tools=tools,
                    )
                )
        except Exception:
            for client in clients:
                client.close()
            raise

        return cls(clients=clients, registry=registry, summaries=summaries)

    def close(self) -> None:
        for client in self.clients:
            client.close()

    def list_tools(self) -> list[Tool]:
        return self.registry.list()
