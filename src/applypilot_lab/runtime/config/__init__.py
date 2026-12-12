"""ApplyPilot configuration: paths, platform detection, user data."""

import os
import platform
import re
import shutil
from pathlib import Path

from applypilot_lab.runtime.config.loaders import (
    load_base_urls,
    load_blocked_sites,
    load_blocked_sso,
    load_profile,
    load_search_config,
    load_sites_config,
    title_excluded,
)
from applypilot_lab.runtime.config.paths import ensure_dirs
from applypilot_lab.runtime.infrastructure.browser import (
    get_chrome_path,
    get_chrome_user_data,
)

# User data directory — all user-specific files live here
APP_DIR = Path(
    os.environ.get("APPLYPILOT_DIR") or Path.home() / ".applypilot",
)

# Core runtime paths
DB_DIR = APP_DIR / "db"
SETTINGS_DIR = APP_DIR / "settings"
DB_PATH = DB_DIR / "applypilot.db"
TELEMETRY_DB_PATH = DB_DIR / "telemetry.db"
PROFILE_PATH = SETTINGS_DIR / "profile.json"
RESUME_PATH = SETTINGS_DIR / "resume.txt"
RESUME_PDF_PATH = SETTINGS_DIR / "resume.pdf"
RESUME_TEX_PATH = SETTINGS_DIR / "resume.tex"
SEARCH_CONFIG_PATH = SETTINGS_DIR / "searches.yaml"
ENV_PATH = SETTINGS_DIR / ".env"

# gmail OAuth
GMAIL_DIR = APP_DIR / "gmail"
GMAIL_CREDENTIALS_PATH = GMAIL_DIR / "credentials.json"
GMAIL_TOKEN_PATH = GMAIL_DIR / "token.json"

def load_env():
    """Load environment variables from ~/.applypilot/settings/.env if it exists."""
    from dotenv import load_dotenv

    if ENV_PATH.exists():
        load_dotenv(ENV_PATH)
    # Also try CWD .env as fallback
    load_dotenv()


load_env()

_tailor_resume = (
    os
    .getenv("APPLYPILOT_TAILOR_RESUME", "true")
    .strip()
    .lower()
)

if _tailor_resume not in {"true", "false"}:
    raise ValueError("APPLYPILOT_TAILOR_RESUME must be true or false")

TAILOR_RESUME = _tailor_resume == "true"

_simplify_enabled = (
    os
    .getenv("APPLYPILOT_SIMPLIFY_ENABLED", "false")
    .strip()
    .lower()
)

if _simplify_enabled not in {"true", "false"}:
    raise ValueError(
        "APPLYPILOT_SIMPLIFY_ENABLED must be true or false",
    )

SIMPLIFY_ENABLED = _simplify_enabled == "true"

# Generated output
TAILORED_DIR = APP_DIR / "tailored_resumes"
COVER_LETTER_DIR = APP_DIR / "cover_letters"
LOG_DIR = APP_DIR / "logs"
REVIEW_DIR = APP_DIR / "reviews"

# Chrome worker isolation
CHROME_WORKER_DIR = APP_DIR / "chrome-workers"
APPLY_WORKER_DIR = APP_DIR / "apply-workers"

# Package-shipped config (YAML registries)
PACKAGE_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = Path(__file__).parent / "resources"


# ---------------------------------------------------------------------------
# Default values — referenced across modules instead of magic numbers
# ---------------------------------------------------------------------------
from applypilot_lab.runtime.config.settings import _size_setting

DEFAULTS = {
    "min_score": 7,
    "max_apply_attempts": 3,
    "max_tailor_attempts": 5,
    "poll_interval": 60,
    "window_size": _size_setting(
        "APPLYPILOT_WINDOW_SIZE", "1024,768", ",",
    ),
    "viewport": _size_setting(
        "APPLYPILOT_VIEWPORT_SIZE", "1280x900", "x",
    ),
    "apply_timeout": 600,
    "max_tool_calls": 120,
}


# ---------------------------------------------------------------------------
# Tier system — feature gating by installed dependencies
# ---------------------------------------------------------------------------

TIER_LABELS = {
    1: "Discovery",
    2: "AI Scoring & Tailoring",
    3: "Full Auto-Apply",
}

TIER_COMMANDS: dict[int, list[str]] = {
    1: ["init", "run discover", "run enrich", "status", "dashboard"],
    2: ["run score", "run tailor", "run cover", "run pdf", "run"],
    3: ["apply"],
}

AGENT_BACKENDS = ("claude", "codex")
LLM_PROVIDERS = ("gemini", "openai", "local", "codex")


def get_llm_provider() -> str:
    """Return the configured preparation provider without probing credentials."""
    load_env()
    from applypilot_lab.automation.ai.llm.providers import provider_name

    return provider_name()


def get_agent_backend_name() -> str:
    """Return the configured auto-apply agent backend.

    The backend can be pinned via APPLYPILOT_AGENT. If unset, Claude is
    preferred when available; otherwise Codex is used when installed.
    """
    load_env()

    configured = (
        os.environ
        .get("APPLYPILOT_AGENT", "")
        .strip()
        .lower()
    )

    if configured in AGENT_BACKENDS:
        return configured

    if shutil.which("claude"):
        return "claude"

    if shutil.which("codex"):
        return "codex"

    return "claude"


def codex_login_status() -> tuple[bool, str]:
    """Check whether Codex is logged in."""
    import subprocess

    codex_bin = shutil.which("codex")

    if not codex_bin:
        return False, "Codex CLI not found"

    try:
        proc = subprocess.run(
            [codex_bin, "login", "status"],
            check=False,
            capture_output=True,
            text=True,
        )

    except OSError as exc:
        return False, str(exc)

    output = (proc.stdout or proc.stderr or "").strip()
    ok = proc.returncode == 0 and bool(output)

    return ok, output or f"exit code {proc.returncode}"


def get_tier() -> int:
    """Detect the current tier based on available dependencies.

    Tier 1 (Discovery):            Python + pip
    Tier 2 (AI Scoring & Tailoring): + LLM provider
    Tier 3 (Full Auto-Apply):       + Claude Code CLI or Codex + Chrome
    """
    load_env()

    provider = get_llm_provider()

    if provider == "codex":
        has_llm, _ = codex_login_status()

    elif provider in ("gemini", "openai", "local"):
        has_llm = True

    else:
        has_llm = False

    if not has_llm:
        return 1

    backend = get_agent_backend_name()

    has_claude = shutil.which("claude") is not None
    has_codex = shutil.which("codex") is not None

    try:
        get_chrome_path()
        has_chrome = True

    except FileNotFoundError:
        has_chrome = False

    if backend == "claude":
        has_agent = has_claude

    elif backend == "codex":
        has_agent, _ = codex_login_status()
        has_agent = has_agent and has_codex

    else:
        has_agent = has_claude or has_codex

    if has_agent and has_chrome:
        return 3

    return 2


def check_tier(required: int, feature: str) -> None:
    """Raise SystemExit with a clear message if the current tier is too low.

    Args:
        required: Minimum tier needed (1, 2, or 3).
        feature: Human-readable description of the feature being gated.
    """
    current = get_tier()

    if current >= required:
        return

    from rich.console import Console
    _console = Console(stderr=True)

    missing: list[str] = []

    if required >= 2:
        provider = get_llm_provider()

        if provider == "codex":
            logged_in, detail = codex_login_status()

            if not logged_in:
                missing.append(
                    f"Codex login — run [bold]codex login[/bold] ({detail})",
                )

        elif provider not in ("gemini", "openai", "local"):
            missing.append(
                'LLM provider — run [bold]applypilot init[/bold] to configure Gemini, '
                'OpenAI, local, or Codex',
            )

    if required >= 3:
        backend = get_agent_backend_name()

        if backend == "codex":
            logged_in, detail = codex_login_status()

            if not logged_in:
                missing.append(
                    "Codex login — run [bold]codex login[/bold]",
                )

        else:
            if not shutil.which("claude"):
                missing.append(
                    "Claude Code CLI — install from [bold]https://claude.ai/code[/bold]",
                )

        try:
            get_chrome_path()

        except FileNotFoundError:
            missing.append(
                "Chrome/Chromium — install or set CHROME_PATH",
            )

    _console.print(
        f"\n[red]'{feature}' requires {TIER_LABELS.get(required, f'Tier {required}')} (Tier {required}).[/red]\n"
        f"Current tier: {TIER_LABELS.get(current, f'Tier {current}')} (Tier {current})."
    )

    if missing:
        _console.print("\n[yellow]Missing:[/yellow]")

        for m in missing:
            _console.print(f"  - {m}")
    _console.print()
    raise SystemExit(1)


get_agent_backend = get_agent_backend_name
