from __future__ import annotations

import os
from pathlib import Path

from .env_loader import load_backend_env
from .realtime import AgentRealtimeService
from .sessions.store import SessionStore


def default_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def resolve_workspace_root(default_root: Path | None = None) -> Path:
    root = default_root or default_project_root()
    configured = os.getenv("PI_WORKSPACE_ROOT", "").strip()
    return Path(configured).resolve() if configured else root.resolve()


def resolve_sessions_directory(workspace_root: Path) -> Path:
    configured = os.getenv("PI_SESSIONS_DIR", "").strip()
    return Path(configured).resolve() if configured else (workspace_root / "backend" / "data" / "sessions").resolve()


def build_runtime(
    workspace_root: Path | None = None,
    session_store: SessionStore | None = None,
) -> tuple[Path, SessionStore, AgentRealtimeService]:
    load_backend_env()
    root = resolve_workspace_root(workspace_root)
    store = session_store or SessionStore(resolve_sessions_directory(root), root)
    service = AgentRealtimeService(session_store=store, workspace_root=root)
    return root, store, service
