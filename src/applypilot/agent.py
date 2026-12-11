"""Helpers for selecting and launching the autonomous agent backend."""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass

from applypilot import config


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

    configured_backend = config.get_agent_backend()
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


def build_playwright_override_args(cdp_port: int) -> list[str]:
    """Build `codex exec -c` overrides for the Playwright MCP server."""
    args = [
        "@playwright/mcp@latest",
        f"--cdp-endpoint=http://localhost:{cdp_port}",
        f"--viewport-size={config.DEFAULTS['viewport']}",
        "--caps=vision",
    ]

    return [
        "-c",
        'mcp_servers.playwright.command="npx"',
        "-c",
        f"mcp_servers.playwright.args={json.dumps(args)}",
    ]


def build_simplify_mcp_config(cdp_port: int) -> dict:
    return {
        "command": sys.executable,
        "args": [
            "-m",
            "applypilot.integrations.simplify_mcp",
            "--cdp-port",
            str(cdp_port),
        ],
    }


def build_simplify_override_args(cdp_port: int) -> list[str]:
    server = build_simplify_mcp_config(cdp_port)

    return [
        "-c",
        f'mcp_servers.simplify.command={json.dumps(server["command"])}',
        "-c",
        f'mcp_servers.simplify.args={json.dumps(server["args"])}',
        "-c",
        'mcp_servers.simplify.tools.autofill.approval_mode="approve"',
    ]


def build_gmail_override_args(mail_context: str = "") -> list[str]:
    return [
        "-c",
        f"mcp_servers.gmail.command={json.dumps(sys.executable)}",
        "-c",
        'mcp_servers.gmail.args=["-m", "applypilot.integrations.gmail_mcp"]',
        "-c",
        (
            "mcp_servers.gmail.env.APPLYPILOT_DIR="
            f"{json.dumps(str(config.APP_DIR.resolve()))}"
        ),
        "-c",
        'mcp_servers.gmail.tools.mailbox_status.approval_mode="approve"',
        "-c",
        'mcp_servers.gmail.tools.check_test_email.approval_mode="approve"',
        "-c",
        'mcp_servers.gmail.tools.check_recruitment_email.approval_mode="approve"',
        "-c",
        f"mcp_servers.gmail.env.APPLYPILOT_MAIL_CONTEXT={json.dumps(mail_context)}",
    ]