from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel, Field


class MCPConfigurationError(RuntimeError):
    pass


class MCPServerConfig(BaseModel):
    name: str = Field(min_length=1)
    command: str = Field(min_length=1)
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    cwd: str | None = None
    enabled: bool = True
    startup_timeout_seconds: float = Field(default=8.0, gt=0)
    tool_timeout_seconds: float = Field(default=30.0, gt=0)


class MCPServerConfigFile(BaseModel):
    servers: list[MCPServerConfig] = Field(default_factory=list)


class ResolvedMCPServerConfig(BaseModel):
    name: str
    command: str
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    cwd: Path
    startup_timeout_seconds: float = Field(default=8.0, gt=0)
    tool_timeout_seconds: float = Field(default=30.0, gt=0)
    config_path: Path


def resolve_mcp_config_path(workspace_root: Path) -> Path:
    configured = os.getenv("PI_MCP_CONFIG", "").strip()
    if configured:
        return Path(configured).resolve()
    return (workspace_root / "backend" / "mcp_servers.json").resolve()


def load_mcp_server_configs(workspace_root: Path) -> list[ResolvedMCPServerConfig]:
    config_path = resolve_mcp_config_path(workspace_root)
    if not config_path.exists():
        return []

    try:
        raw_data = json.loads(config_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise MCPConfigurationError(f"Invalid MCP configuration JSON in `{config_path}`.") from exc

    parsed = MCPServerConfigFile.model_validate(raw_data)
    resolved: list[ResolvedMCPServerConfig] = []
    seen_names: set[str] = set()

    for server in parsed.servers:
        if not server.enabled:
            continue
        if server.name in seen_names:
            raise MCPConfigurationError(f"Duplicate MCP server name `{server.name}` in `{config_path}`.")
        seen_names.add(server.name)

        resolved_cwd = (config_path.parent / server.cwd).resolve() if server.cwd else workspace_root.resolve()
        resolved.append(
            ResolvedMCPServerConfig(
                name=server.name,
                command=server.command,
                args=server.args,
                env=server.env,
                cwd=resolved_cwd,
                startup_timeout_seconds=server.startup_timeout_seconds,
                tool_timeout_seconds=server.tool_timeout_seconds,
                config_path=config_path,
            )
        )

    return resolved
