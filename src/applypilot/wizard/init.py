"""ApplyPilot first-time setup wizard.

Interactive flow that creates ~/.applypilot/ with:
  - resume.txt (and optionally resume.pdf)
  - profile.json
  - searches.yaml
  - .env (LLM provider configuration)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import yaml
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, IntPrompt, Prompt

from applypilot.config import (
    APP_DIR,
    CONFIG_DIR,
    ENV_PATH,
    PROFILE_PATH,
    RESUME_PATH,
    RESUME_PDF_PATH,
    SEARCH_CONFIG_PATH,
    ensure_dirs,
)
from applypilot.config_validation import (
    ATS_SOURCES,
    JOBSPY_SOURCES,
    ProfileConfig,
    SearchConfig,
    validate_config,
)
from applypilot.resume import ingest_resume_source

console = Console()


def _set_env_var(key: str, value: str) -> None:
    """Create or update a key in ~/.applypilot/.env."""
    lines: list[str] = []

    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()

            if not stripped or stripped.startswith("#"):
                lines.append(line)
                continue

            if line.split("=", 1)[0].strip() == key:
                continue
            lines.append(line)
    lines.append(f"{key}={value}")
    ENV_PATH.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Resume
# ---------------------------------------------------------------------------

def _setup_resume() -> None:
    """Prompt for resume file and copy into APP_DIR."""
    console.print(Panel(
        "[bold]Step 1: Resume[/bold]\n"
        "Point to your master resume file (.txt, .pdf, or .tex).\n"
        "LaTeX resumes will be copied, converted to text for AI stages, and compiled to PDF when possible."
    ))

    while True:
        path_str = Prompt.ask("Resume file path")
        src = Path((
            path_str
            .strip()
            .strip('"')
            .strip("'")
        )).expanduser().resolve()

        if not src.exists():
            console.print(f"[red]File not found:[/red] {src}")
            continue

        suffix = src.suffix.lower()

        if suffix not in (".txt", ".pdf", ".tex"):
            console.print("[red]Unsupported format.[/red] Provide a .txt, .pdf, or .tex file.")
            continue

        if suffix == ".pdf":
            shutil.copy2(src, RESUME_PDF_PATH)
            console.print(f"[green]Copied to {RESUME_PDF_PATH}[/green]")

            # Also ask for a plain-text version for LLM consumption
            txt_path_str = Prompt.ask(
                "Plain-text version of your resume (.txt)",
                default="",
            )

            if txt_path_str.strip():
                txt_src = Path((
                    txt_path_str
                    .strip()
                    .strip('"')
                    .strip("'")
                )).expanduser().resolve()

                if txt_src.exists():
                    shutil.copy2(txt_src, RESUME_PATH)
                    console.print(f"[green]Copied to {RESUME_PATH}[/green]")

                else:
                    console.print("[yellow]File not found, skipping plain-text copy.[/yellow]")

        else:
            artifacts = ingest_resume_source(src)

            for label, path in artifacts.items():
                console.print(f"[green]Created {label.replace('_', ' ')}:[/green] {path}")

            if suffix == ".tex" and RESUME_PDF_PATH.exists():
                console.print(f"[green]Compiled LaTeX resume to:[/green] {RESUME_PDF_PATH}")

            elif suffix == ".tex":
                console.print("[yellow]LaTeX source copied, but PDF compilation was skipped or failed.[/yellow]")
        break


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

def _ask_nonempty(message: str, **kwargs) -> str:
    while True:
        value = Prompt.ask(message, **kwargs).strip()

        if value:
            return value
        console.print("[red]A nonempty value is required.[/red]")


def _ask_csv(
    message: str,
    default: str,
    choices: tuple[str, ...] = (),
) -> list[str]:
    """Prompt for a nonempty list, or allow 'none' for source selections."""

    while True:
        raw = Prompt.ask(message, default=default).strip()

        if choices and raw.casefold() == "none":
            return []
        values = [value.strip() for value in raw.split(",") if value.strip()]

        if choices:
            values = [value.lower() for value in values]

            if not values or any(value not in choices for value in values):
                console.print(
                    "Choose from " + ", ".join(choices) + ", or none.",
                    style="red",
                )
                continue

        elif not values:
            console.print("[red]Enter at least one value.[/red]")
            continue

        return list(dict.fromkeys(values))


def _setup_profile() -> dict:
    """Walk through profile questions and return a nested profile dict."""
    console.print(Panel("[bold]Step 2: Profile[/bold]\nTell ApplyPilot about yourself. This powers scoring, tailoring, and auto-fill."))

    profile: dict = {}

    # -- Personal --
    console.print("\n[bold cyan]Personal Information[/bold cyan]")
    full_name = _ask_nonempty("Full name")
    profile["personal"] = {
        "full_name": full_name,
        "preferred_name": Prompt.ask(
            "Preferred/nickname (leave blank to use first name)",
            default="",
        ),
        "email": _ask_nonempty("Professional contact email"),
        "phone": Prompt.ask("Phone number", default=""),
        "city": _ask_nonempty("City"),
        "province_state": Prompt.ask(
            "Province/State (e.g. Ontario, California)",
            default="",
        ),
        "country": _ask_nonempty("Country"),
        "postal_code": Prompt.ask("Postal/ZIP code", default=""),
        "address": Prompt.ask(
            "Street address (optional, used for form auto-fill)",
            default="",
        ),
        "linkedin_url": Prompt.ask("LinkedIn URL", default=""),
        "github_url": Prompt.ask("GitHub URL (optional)", default=""),
        "portfolio_url": Prompt.ask("Portfolio URL (optional)", default=""),
        "website_url": Prompt.ask(
            "Personal website URL (optional)",
            default="",
        ),
    }

    # -- Employer Portal Account --
    console.print("\n[bold cyan]Recruitment Portal Credentials[/bold cyan]")

    profile["portal_credentials"] = {
        "email": Prompt.ask(
            "Recruitment portal email",
            default=profile["personal"]["email"],
        ),
        "password": Prompt.ask(
            "Recruitment portal password (not your email password)",
            password=True,
            default="",
        ),
    }

    # -- Work Authorization --
    console.print("\n[bold cyan]Work Authorization[/bold cyan]")
    profile["work_authorization"] = {
        "legally_authorized_to_work": Confirm.ask("Are you legally authorized to work in your target country?"),
        "require_sponsorship": Confirm.ask("Will you now or in the future need sponsorship?"),
        "work_permit_type": Prompt.ask(
            "Work permit type (e.g. Citizen, PR, Open Work Permit — leave blank if N/A)",
            default="",
        ),
    }

    # -- Employment preferences --
    employment_types = Prompt.ask(
        "Accepted employment types (comma-separated)",
        default="permanent",
    )

    work_schedules = Prompt.ask(
        "Accepted work schedules (comma-separated)",
        default="full_time",
    )

    profile["employment_preferences"] = {
        "employment_types": [
            s.strip().lower()
            for s in employment_types.split(",")
            if s.strip()
        ],
        "work_schedules": [
            s.strip().lower()
            for s in work_schedules.split(",")
            if s.strip()
        ],
    }

    # -- Compensation --
    console.print("\n[bold cyan]Compensation[/bold cyan]")

    while True:
        salary = IntPrompt.ask("Expected annual salary")
        minimum = IntPrompt.ask("Minimum annual salary", default=salary)
        maximum = IntPrompt.ask("Maximum annual salary", default=salary)

        if 0 <= minimum <= salary <= maximum:
            break

        console.print("[red]Expected salary must fall within the salary range.[/red]")

    profile["compensation"] = {
        "salary_expectation": salary,
        "salary_currency": Prompt.ask("Currency", default="USD").upper(),
        "salary_range_min": minimum,
        "salary_range_max": maximum,
        "currency_conversion_note": "",
    }

    # -- Experience --
    console.print("\n[bold cyan]Experience[/bold cyan]")
    current_title = Prompt.ask("Current/most recent job title", default="")
    target_role = Prompt.ask(
        "Target role (what you're applying for, e.g. 'Senior Backend Engineer')",
        default=current_title,
    )
    profile["experience"] = {
        "years_of_experience_total": Prompt.ask(
            "Years of professional experience",
            default="",
        ),
        "education_level": Prompt.ask(
            "Highest education (e.g. Bachelor's, Master's, PhD, Self-taught)",
            default="",
        ),
        "current_title": current_title,
        "target_role": target_role,
    }

    # -- Skills Boundary --
    console.print("\n[bold cyan]Skills[/bold cyan] (comma-separated)")
    langs = Prompt.ask("Programming languages", default="")
    frameworks = Prompt.ask("Frameworks & libraries", default="")
    databases = Prompt.ask("Databases", default="")
    devops = Prompt.ask("DevOps & infrastructure", default="")
    tools = Prompt.ask("Tools & platforms (e.g. Docker, AWS, Git)", default="")
    profile["skills_boundary"] = {
        "programming_languages": [
            s.strip()
            for s in langs.split(",")
            if s.strip()
        ],
        "frameworks": [s.strip() for s in frameworks.split(",") if s.strip()],
        "databases": [s.strip() for s in databases.split(",") if s.strip()],
        "devops": [s.strip() for s in devops.split(",") if s.strip()],
        "tools": [s.strip() for s in tools.split(",") if s.strip()],
    }

    # -- Resume Facts (preserved truths for tailoring) --
    console.print("\n[bold cyan]Resume Facts[/bold cyan]")
    console.print("[dim]These are preserved exactly during resume tailoring — the AI will never change them.[/dim]")
    companies = Prompt.ask(
        "Companies to always keep (comma-separated)",
        default="",
    )
    projects = Prompt.ask(
        "Projects to always keep (comma-separated)",
        default="",
    )
    school = Prompt.ask("School name(s) to preserve", default="")
    metrics = Prompt.ask(
        "Real metrics to preserve (e.g. '99.9% uptime, 50k users')",
        default="",
    )
    profile["resume_facts"] = {
        "preserved_companies": [
            s.strip()
            for s in companies.split(",")
            if s.strip()
        ],
        "preserved_projects": [
            s.strip()
            for s in projects.split(",")
            if s.strip()
        ],
        "preserved_school": school.strip(),
        "real_metrics": [s.strip() for s in metrics.split(",") if s.strip()],
    }

    # -- EEO Voluntary (defaults) --
    profile["eeo_voluntary"] = {
        "gender": "Decline to self-identify",
        "race_ethnicity": "Decline to self-identify",
        "veteran_status": "Decline to self-identify",
        "disability_status": "Decline to self-identify",
    }

    # -- Availability --
    profile["availability"] = {
        "earliest_start_date": Prompt.ask(
            "Earliest start date",
            default="Immediately",
        ),
    }

    profile["education_field_aliases"] = {}

    profile["screening_answers"] = dict.fromkeys((
        "requires_reasonable_accommodation", "willing_to_relocate", "willing_to_travel",
    ))

    profile["consent"] = dict.fromkeys((
        "recruitment_portal_terms", "recruitment_data_processing", "future_opportunities",
        "marketing_communications", "background_check", "interview_recording",
        "interview_transcription", "ai_assisted_evaluation", "biometric_analysis",
        "secondary_data_usage", "legal_waivers",
    ))

    profile["eeo_voluntary"].update({
        "sex": None,
        "pronouns": None,
    })

    # -- Application instruction --
    profile["application_instructions"] = []
    # Save only a validated profile.
    validate_config(profile, ProfileConfig, str(PROFILE_PATH))
    PROFILE_PATH.write_text(
        json.dumps(profile, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    console.print(f"\n[green]Profile saved to {PROFILE_PATH}[/green]")

    return profile


# ---------------------------------------------------------------------------
# Search config
# ---------------------------------------------------------------------------

def _setup_searches(profile: dict) -> None:
    console.print(Panel(
        "[bold]Step 3: Job Search Config[/bold]\n"
        "Define what you're looking for."
    ))

    search_config = yaml.safe_load(
        (CONFIG_DIR / "searches.default.yaml").read_text(encoding="utf-8")
    )

    personal = profile["personal"]
    city = personal["city"]
    country = personal["country"]

    location = _ask_nonempty(
        "Onsite or hybrid search location",
        default=city,
    )

    remote = Confirm.ask(
        "Include fully remote positions?",
        default=True,
    )

    roles = _ask_csv(
        "Target job titles (comma-separated)",
        default=profile["experience"]["target_role"] or "Software Engineer",
    )
    sites = _ask_csv(
        "JobSpy discovery sites (comma-separated, or none)",
        default="indeed, linkedin",
        choices=JOBSPY_SOURCES,
    )
    ats_sources = _ask_csv(
        "Public ATS sources (comma-separated, or none)",
        default=", ".join(ATS_SOURCES),
        choices=ATS_SOURCES,
    )

    preferences = Prompt.ask(
        "Career preferences and hard constraints",
        default=f"Prefer positions aligned with {', '.join(roles)}.",
    )

    search_config.update({
        "queries": [
            {"query": role, "tier": min(i + 1, 3)}
            for i, role in enumerate(roles)
        ],
        "locations": [
            {"location": location, "remote": False}
        ],
        "location_accept": [location.split(",")[0].strip() or location],
        "location_reject_non_remote": [],
        "sites": sites,
        "ats_sources": ats_sources,
        "include_remote": remote,
        "ats_remote_countries": [country] if remote else [],
        "location": {
            "accept_patterns": [location.split(",")[0].strip() or location],
        },
    })

    if remote:
        search_config["locations"].append({
            "location": country,
            "remote": True,
        })

        search_config["location_accept"].extend([
            "Remote",
            "Anywhere",
        ])

    search_config["defaults"].update({
        "country_indeed": country,
        "results_per_site": 50,
        "hours_old": 168,
    })

    location_preference = (
        f"Accept onsite or hybrid positions in {location}."
    )

    if remote:
        location_preference += (
            f" Accept fully remote positions that can be performed from {country}."
        )

    else:
        location_preference += " Do not consider fully remote positions."

    search_config["scoring"]["candidate_preferences"] = (
        f"{preferences}\n"
        f"{location_preference}\n"
        "Assign zero desirability to explicitly incompatible positions."
    )

    validate_config(search_config, SearchConfig, str(SEARCH_CONFIG_PATH))
    SEARCH_CONFIG_PATH.write_text(
        yaml.safe_dump(
            search_config,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    console.print(f"[green]Search config saved to {SEARCH_CONFIG_PATH}[/green]")


# ---------------------------------------------------------------------------
# AI Features
# ---------------------------------------------------------------------------

def _setup_ai_features() -> None:
    """Ask about AI scoring/tailoring — optional LLM configuration."""
    console.print(Panel(
        "[bold]Step 4: AI Features (optional)[/bold]\n"
        "An LLM powers job scoring, resume tailoring, and cover letters.\n"
        "Without this, you can still discover and enrich jobs.\n"
        "Codex is available here as a tailoring provider."
    ))

    if not Confirm.ask("Enable AI-powered job scoring?", default=True):
        console.print("[dim]Discovery-only mode. You can configure AI later with [bold]applypilot init[/bold].[/dim]")

        return

    console.print(
        "Supported providers: [bold]Gemini[/bold] (recommended, free tier), "
        "OpenAI, local (Ollama/llama.cpp), [bold]Codex[/bold]"
    )
    provider = Prompt.ask(
        "Provider",
        choices=["gemini", "openai", "local", "codex"],
        default="gemini",
    )

    env_lines = ["# ApplyPilot configuration", ""]

    if provider == "gemini":
        api_key = Prompt.ask("Gemini API key (from aistudio.google.com)")
        model = Prompt.ask("Model", default="gemini-2.0-flash")
        env_lines.append("LLM_PROVIDER=gemini")
        env_lines.append(f"GEMINI_API_KEY={api_key}")
        env_lines.append(f"LLM_MODEL={model}")

    elif provider == "openai":
        api_key = Prompt.ask("OpenAI API key")
        model = Prompt.ask("Model", default="gpt-4o-mini")
        env_lines.append("LLM_PROVIDER=openai")
        env_lines.append(f"OPENAI_API_KEY={api_key}")
        env_lines.append(f"LLM_MODEL={model}")

    elif provider == "local":
        url = Prompt.ask(
            "Local LLM endpoint URL",
            default="http://localhost:8080/v1",
        )
        model = Prompt.ask("Model name", default="local-model")
        env_lines.append("LLM_PROVIDER=local")
        env_lines.append(f"LLM_URL={url}")
        env_lines.append(f"LLM_MODEL={model}")

    elif provider == "codex":
        model = Prompt.ask("Codex model", default="gpt-5.4-mini")
        env_lines.append("LLM_PROVIDER=codex")
        env_lines.append(f"LLM_MODEL={model}")
        console.print(
            "[yellow]Codex selected.[/yellow] This configures scoring, tailoring, and cover letters."
        )
        ok, detail = _check_codex_login()

        if ok:
            console.print(f"[green]Codex login detected.[/green] {detail}")

        else:
            console.print(f"[yellow]Codex is not logged in yet.[/yellow] {detail}")

            if Confirm.ask("Run `codex login` now?", default=True):
                subprocess.run(["codex", "login"], check=False)
                ok, detail = _check_codex_login()

                if ok:
                    console.print(f"[green]Codex login detected.[/green] {detail}")

                else:
                    console.print(f"[yellow]Codex login still missing.[/yellow] {detail}")

    tailor_resume = Confirm.ask(
        "Enable resume tailoring?",
        default=True,
    )

    env_lines.append(
        f"APPLYPILOT_TAILOR_RESUME={str(tailor_resume).lower()}"
    )

    for line in env_lines:
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            _set_env_var(key, value)

    console.print(f"[green]AI configuration saved to {ENV_PATH}[/green]")


# ---------------------------------------------------------------------------
# Auto-Apply
# ---------------------------------------------------------------------------

def _check_codex_login() -> tuple[bool, str]:
    """Check whether Codex is logged in."""
    try:
        proc = subprocess.run(
            ["codex", "login", "status"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return False, str(exc)

    output = (proc.stdout or proc.stderr or "").strip()
    ok = proc.returncode == 0 and bool(output)

    return ok, output or f"exit code {proc.returncode}"


def _setup_auto_apply() -> None:
    """Configure autonomous job application (requires an agent CLI)."""
    console.print(Panel(
        "[bold]Step 5: Auto-Apply (optional)[/bold]\n"
        "ApplyPilot can autonomously fill and submit job applications\n"
        "using Claude Code or Codex as the browser agent."
    ))

    if not Confirm.ask("Enable autonomous job applications?", default=True):
        console.print("[dim]You can apply manually using the tailored resumes ApplyPilot generates.[/dim]")

        return

    agent_choices = []

    if shutil.which("claude"):
        agent_choices.append("claude")

    if shutil.which("codex"):
        agent_choices.append("codex")

    if not agent_choices:
        agent_choices = ["claude", "codex"]

    default_agent = (
        os.environ.get("APPLYPILOT_AGENT")
        or ("claude" if "claude" in agent_choices else agent_choices[0])
    )

    if default_agent not in agent_choices:
        default_agent = (
            "claude"
            if "claude" in agent_choices
            else agent_choices[0]
        )
    agent = Prompt.ask(
        "Agent CLI",
        choices=agent_choices,
        default=default_agent,
    )
    _set_env_var("APPLYPILOT_AGENT", agent)

    model = Prompt.ask(
        "Application agent model (blank for backend default)",
        default=os.environ.get("APPLYPILOT_MODEL", ""),
    )

    _set_env_var("APPLYPILOT_MODEL", model)

    if agent == "codex":
        ok, detail = _check_codex_login()

        if ok:
            console.print(f"[green]Codex login detected.[/green] {detail}")

        else:
            console.print(f"[yellow]Codex is not logged in yet.[/yellow] {detail}")

            if Confirm.ask("Run `codex login` now?", default=True):
                subprocess.run(["codex", "login"], check=False)

    else:
        if shutil.which("claude"):
            console.print("[green]Claude Code CLI detected.[/green]")

        else:
            console.print(
                "[yellow]Claude Code CLI not found on PATH.[/yellow]\n"
                "Install it from: [bold]https://claude.ai/code[/bold]\n"
                "Auto-apply won't work until Claude Code is installed."
            )

    # Optional: CapSolver for CAPTCHAs
    console.print("\n[dim]Some job sites use CAPTCHAs. CapSolver can handle them automatically.[/dim]")

    if Confirm.ask("Configure CapSolver API key? (optional)", default=False):
        capsolver_key = Prompt.ask("CapSolver API key")

        # Append to existing .env or create
        if ENV_PATH.exists():
            existing = ENV_PATH.read_text(encoding="utf-8")

            if "CAPSOLVER_API_KEY" not in existing:
                ENV_PATH.write_text(
                    existing.rstrip() + f"\nCAPSOLVER_API_KEY={capsolver_key}\n",
                    encoding="utf-8",
                )

        else:
            ENV_PATH.write_text(
                f"# ApplyPilot configuration\nCAPSOLVER_API_KEY={capsolver_key}\n",
                encoding="utf-8",
            )
        console.print("[green]CapSolver key saved.[/green]")

    else:
        console.print("[dim]Skipped. Add CAPSOLVER_API_KEY to .env later if needed.[/dim]")


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------

def run_wizard() -> None:
    """Run the full interactive setup wizard."""
    console.print()
    console.print(
        Panel.fit(
            "[bold green]ApplyPilot Setup Wizard[/bold green]\n\n"
            "This will create your configuration at:\n"
            f"  [cyan]{APP_DIR}[/cyan]\n\n"
            "You can re-run this anytime with [bold]applypilot init[/bold].",
            border_style="green",
        )
    )

    ensure_dirs()
    console.print(f"[dim]Created {APP_DIR}[/dim]\n")

    # Step 1: Resume
    _setup_resume()
    console.print()

    # Step 2: Profile
    profile = _setup_profile()
    console.print()

    # Step 3: Search config
    _setup_searches(profile)
    console.print()

    # Step 4: AI features (optional LLM)
    _setup_ai_features()
    console.print()

    # Step 5: Auto-apply (Claude Code or Codex detection)
    _setup_auto_apply()
    console.print()

    # Done — show tier status
    from applypilot.config import TIER_COMMANDS, TIER_LABELS, get_tier

    tier = get_tier()

    tier_lines: list[str] = []

    for t in range(1, 4):
        label = TIER_LABELS[t]
        cmds = ", ".join(f"[bold]{c}[/bold]" for c in TIER_COMMANDS[t])

        if t <= tier:
            tier_lines.append(f"  [green]✓ Tier {t} — {label}[/green]  ({cmds})")

        elif t == tier + 1:
            tier_lines.append(f"  [yellow]→ Tier {t} — {label}[/yellow]  ({cmds})")

        else:
            tier_lines.append(f"  [dim]✗ Tier {t} — {label}  ({cmds})[/dim]")

    unlock_hint = ""

    if tier == 1:
        unlock_hint = "\n[dim]To unlock Tier 2: configure an LLM provider (re-run [bold]applypilot init[/bold]).[/dim]"

    elif tier == 2:
        unlock_hint = "\n[dim]To unlock Tier 3: install Claude Code CLI or Codex, plus Chrome.[/dim]"

    console.print(
        Panel.fit(
            "[bold green]Setup complete![/bold green]\n\n"
            f"[bold]Your tier: Tier {tier} — {TIER_LABELS[tier]}[/bold]\n\n"
            + "\n".join(tier_lines)
            + unlock_hint,
            border_style="green",
        )
    )
