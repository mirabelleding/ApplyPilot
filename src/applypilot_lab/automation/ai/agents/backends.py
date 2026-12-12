"""Backends."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass

from applypilot_lab.runtime import config


@dataclass(frozen=True)
class AgentBackend:
    """Execution backend for the auto-apply agent."""

    name: str
    binary: str
    model: str


def get_agent_backend(
    preferred: str | None = None,
    model: str | None = None,
) -> AgentBackend:
    config.load_env()

    configured_backend = config.get_agent_backend_name()
    backend = (preferred or configured_backend).strip().lower()

    if backend not in config.AGENT_BACKENDS:
        backend = configured_backend

    if model is None and backend == configured_backend:
        model = os.environ.get("APPLYPILOT_MODEL")

    if backend == "codex":
        binary = shutil.which("codex") or "codex"
        resolved_model = model or "gpt-5.4-mini"

    else:
        binary = shutil.which("claude") or "claude"
        resolved_model = model or "haiku"

    return AgentBackend(
        name=backend,
        binary=binary,
        model=resolved_model,
    )


def codex_login_ok() -> tuple[bool, str]:
    """Check Codex login status."""

    return config.codex_login_status()
