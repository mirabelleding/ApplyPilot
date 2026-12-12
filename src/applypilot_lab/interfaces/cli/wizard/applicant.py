"""Applicant."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, IntPrompt, Prompt

from applypilot_lab.documents.resume import ingest_resume_source
from applypilot_lab.runtime.config import PROFILE_PATH, RESUME_PATH, RESUME_PDF_PATH
from applypilot_lab.runtime.config.schemas import ProfileConfig, validate_config
from applypilot_lab.runtime.infrastructure.security import private_write_text

console = Console()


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
            console.print(
                "[red]Unsupported format.[/red] Provide a .txt, .pdf, or .tex file.",
            )
            continue

        if suffix == ".pdf":
            shutil.copy2(src, RESUME_PDF_PATH)
            console.print(
                f"[green]Copied to {RESUME_PDF_PATH}[/green]",
            )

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
                    console.print(
                        f"[green]Copied to {RESUME_PATH}[/green]",
                    )

                else:
                    console.print(
                        "[yellow]File not found, skipping plain-text copy.[/yellow]",
                    )

        else:
            artifacts = ingest_resume_source(src)

            for label, path in artifacts.items():
                console.print(
                    f"[green]Created {label.replace('_', ' ')}:[/green] {path}",
                )

            if suffix == ".tex" and RESUME_PDF_PATH.exists():
                console.print(
                    f"[green]Compiled LaTeX resume to:[/green] {RESUME_PDF_PATH}",
                )

            elif suffix == ".tex":
                console.print(
                    '[yellow]LaTeX source copied, but PDF compilation was skipped or '
                    'failed.[/yellow]',
                )
        break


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
        values = [
            value.strip()
            for value in raw.split(",")
            if value.strip()
        ]

        if choices:
            values = [value.lower() for value in values]

            if (
                not values
                or any(value not in choices for value in values)
            ):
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
    console.print(
        Panel(
            "[bold]Step 2: Profile[/bold]\nTell ApplyPilot about yourself. This powers scoring, tailoring, and auto-fill.",
        ),
    )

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
        "portfolio_url": Prompt.ask(
            "Portfolio URL (optional)",
            default="",
        ),
        "website_url": Prompt.ask(
            "Personal website URL (optional)",
            default="",
        ),
    }

    # -- Employer Portal Account --
    console.print(
        "\n[bold cyan]Recruitment Portal Credentials[/bold cyan]",
    )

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
        "legally_authorized_to_work": Confirm.ask(
            "Are you legally authorized to work in your target country?",
        ),
        "require_sponsorship": Confirm.ask(
            "Will you now or in the future need sponsorship?",
        ),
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
        minimum = IntPrompt.ask(
            "Minimum annual salary",
            default=salary,
        )
        maximum = IntPrompt.ask(
            "Maximum annual salary",
            default=salary,
        )

        if 0 <= minimum <= salary <= maximum:
            break

        console.print(
            "[red]Expected salary must fall within the salary range.[/red]",
        )

    profile["compensation"] = {
        "salary_expectation": salary,
        "salary_currency": Prompt.ask("Currency", default="USD").upper(),
        "salary_range_min": minimum,
        "salary_range_max": maximum,
        "currency_conversion_note": "",
    }

    # -- Experience --
    console.print("\n[bold cyan]Experience[/bold cyan]")
    current_title = Prompt.ask(
        "Current/most recent job title",
        default="",
    )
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
    tools = Prompt.ask(
        "Tools & platforms (e.g. Docker, AWS, Git)",
        default="",
    )
    profile["skills_boundary"] = {
        "programming_languages": [
            s.strip()
            for s in langs.split(",")
            if s.strip()
        ],
        "frameworks": [
            s.strip()
            for s in frameworks.split(",")
            if s.strip()
        ],
        "databases": [
            s.strip()
            for s in databases.split(",")
            if s.strip()
        ],
        "devops": [s.strip() for s in devops.split(",") if s.strip()],
        "tools": [s.strip() for s in tools.split(",") if s.strip()],
    }

    # -- Resume Facts (preserved truths for tailoring) --
    console.print("\n[bold cyan]Resume Facts[/bold cyan]")
    console.print(
        '[dim]These are preserved exactly during resume tailoring — the AI will never '
        'change them.[/dim]',
    )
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
        "real_metrics": [
            s.strip()
            for s in metrics.split(",")
            if s.strip()
        ],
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
        "requires_reasonable_accommodation",
        "willing_to_relocate",
        "willing_to_travel",
    ))

    profile["consent"] = dict.fromkeys((
        "recruitment_portal_terms",
        "recruitment_data_processing",
        "future_opportunities",
        "marketing_communications",
        "background_check",
        "interview_recording",
        "interview_transcription",
        "ai_assisted_evaluation",
        "biometric_analysis",
        "secondary_data_usage",
        "legal_waivers",
    ))

    profile["eeo_voluntary"].update({
        "sex": None,
        "pronouns": None,
    })

    # -- Application instruction --
    profile["application_instructions"] = []
    # Save only a validated profile.
    validate_config(profile, ProfileConfig, str(PROFILE_PATH))
    private_write_text(
        PROFILE_PATH,
        json.dumps(profile, indent=2, ensure_ascii=False),
    )
    console.print(f"\n[green]Profile saved to {PROFILE_PATH}[/green]")

    return profile
