"""ApplyPilot CLI — the main entry point."""

from __future__ import annotations

import logging
from typing import Optional

import typer
from rich import get_console
from rich.columns import Columns
from rich.console import Console
from rich.logging import RichHandler
from rich.table import Table

from applypilot import __version__, config
from applypilot.agent import codex_login_ok, get_agent_backend
from applypilot.learning.memory import read_open_issues

console = get_console()

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    datefmt="%H:%M:%S",
    handlers=[RichHandler(console=console)],
)

app = typer.Typer(
    name="applypilot",
    help="AI-powered end-to-end job application pipeline.",
    no_args_is_help=True,
)

log = logging.getLogger(__name__)

# Valid pipeline stages (in execution order)
VALID_STAGES = ("discover", "enrich", "score", "tailor", "cover", "pdf")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _bootstrap() -> None:
    """Common setup: load env, create dirs, init DB."""
    from applypilot.config import ensure_dirs, load_env
    from applypilot.database import init_db

    load_env()
    ensure_dirs()
    init_db()


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"[bold]applypilot[/bold] {__version__}")
        raise typer.Exit()


def _open_issues_callback(value: bool) -> None:
    if value:
        typer.echo(read_open_issues(), nl=False)
        raise typer.Exit()


def _resolve_callback(value: bool) -> None:
    if value:
        from applypilot.learning.resolve import resolve_interactively

        config.load_env()
        resolve_interactively()
        raise typer.Exit()


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", "-V",
        help="Show version and exit.",
        callback=_version_callback,
        is_eager=True,
    ),
    agent_open_issues: bool = typer.Option(
        False, "--agent-open-issues",
        help="Print the agents' open issues and exit.",
        callback=_open_issues_callback,
        is_eager=True,
    ),
    agent_resolve: bool = typer.Option(
        False, "--agent-resolve",
        help="Interactively resolve outstanding applicant knowledge issues.",
        callback=_resolve_callback,
        is_eager=True,
    ),
) -> None:
    """ApplyPilot — AI-powered end-to-end job application pipeline."""


@app.command()
def init() -> None:
    """Run the first-time setup wizard (profile, resume, search config)."""
    from applypilot.wizard.init import run_wizard

    run_wizard()


@app.command()
def run(
    stages: Optional[list[str]] = typer.Argument(
        None,
        help=(
            "Pipeline stages to run. "
            f"Valid: {', '.join(VALID_STAGES)}, all. "
            "Defaults to 'all' if omitted."
        ),
    ),
    min_score: int = typer.Option(
        7, "--min-score",
        help="Minimum fit score for tailor/cover stages.",
    ),
    workers: int = typer.Option(
        1, "--workers", "-w",
        help="Parallel threads for discovery/enrichment stages.",
    ),
    stream: bool = typer.Option(
        False, "--stream",
        help="Run stages concurrently (streaming mode).",
    ),
    source: Optional[list[str]] = typer.Option(
        None, "--source",
        help="Discovery provider; repeat to select multiple.",
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run",
        help="Preview stages without executing.",
    ),
    validation: str = typer.Option(
        "normal",
        "--validation",
        help=(
            "Validation strictness for tailor/cover stages. "
            "strict: banned words = errors, judge must pass. "
            "normal: banned words = warnings only (default, recommended for Gemini free tier). "
            "lenient: banned words ignored, LLM judge skipped (fastest, fewest API calls)."
        ),
    ),
) -> None:
    """Run pipeline stages: discover, enrich, score, tailor, cover, pdf."""
    _bootstrap()

    from applypilot.pipeline import run_pipeline

    stage_list = stages if stages else ["all"]

    # Validate stage names
    for s in stage_list:
        if s != "all" and s not in VALID_STAGES:
            console.print(
                f"[red]Unknown stage:[/red] '{s}'. "
                f"Valid stages: {', '.join(VALID_STAGES)}, all"
            )
            raise typer.Exit(code=1)

    from applypilot.config import load_search_config
    from applypilot.config_validation import ConfigError, validate_sources
    try:
        validate_sources(source)

        if source and "discover" not in stage_list and "all" not in stage_list:
            raise ConfigError("--source requires the discover stage")
        load_search_config()
    except ConfigError as exc:
        console.print(str(exc), style="red", markup=False)
        raise typer.Exit(code=1) from None

    # Gate AI stages behind Tier 2
    llm_stages = {"score", "tailor", "cover"}

    if any(s in stage_list for s in llm_stages) or "all" in stage_list:
        from applypilot.config import check_tier
        check_tier(2, "AI scoring/tailoring")

    # Validate the --validation flag value
    valid_modes = ("strict", "normal", "lenient")

    if validation not in valid_modes:
        console.print(
            f"[red]Invalid --validation value:[/red] '{validation}'. "
            f"Choose from: {', '.join(valid_modes)}"
        )
        raise typer.Exit(code=1)

    result = run_pipeline(
        stages=stage_list,
        min_score=min_score,
        dry_run=dry_run,
        stream=stream,
        workers=workers,
        validation_mode=validation,
        sources=source,
    )

    if result.get("errors"):
        raise typer.Exit(code=1)


@app.command()
def apply(
    limit: Optional[int] = typer.Option(
        None, "--limit", "-l",
        min=1,
        help="Maximum application attempts. Defaults to unlimited.",
    ),
    workers: int = typer.Option(
        1, "--workers", "-w",
        help="Number of parallel browser workers.",
    ),
    min_score: int = typer.Option(
        7, "--min-score",
        help="Minimum fit score for job selection.",
    ),
    model: Optional[str] = typer.Option(
        None, "--model", "-m",
        help="Agent model name. Defaults depend on backend.",
    ),
    agent: str = typer.Option(
        "auto", "--agent",
        help="Auto-apply backend: auto, claude, or codex.",
    ),
    continuous: bool = typer.Option(
        False, "--continuous", "-c",
        help="Run forever, polling for new jobs.",
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run",
        help="Preview actions without submitting.",
    ),
    headless: bool = typer.Option(
        False, "--headless",
        help="Run browsers in headless mode.",
    ),
    show_log: bool = typer.Option(
        False, "--show-log",
        help="Display terminal logging output.",
    ),
    url: Optional[str] = typer.Option(
        None, "--url",
        help="Apply to a specific job URL.",
    ),
    gen: bool = typer.Option(
        False, "--gen",
        help="Generate a private diagnostic prompt with reusable credentials omitted.",
    ),
    mark_applied: Optional[str] = typer.Option(
        None, "--mark-applied",
        help="Manually mark a job URL as applied.",
    ),
    mark_failed: Optional[str] = typer.Option(
        None, "--mark-failed",
        help="Manually mark a job URL as failed (provide URL).",
    ),
    fail_reason: Optional[str] = typer.Option(
        None, "--fail-reason",
        help="Reason for --mark-failed.",
    ),
    reset_failed: bool = typer.Option(
        False, "--reset-failed",
        help="Reset all failed jobs for retry.",
    ),
    save_page: bool = typer.Option(
        False, "--save-page",
        help="Save the final application review page for diagnostics.",
    ),
) -> None:
    """Launch auto-apply to submit job applications."""
    _bootstrap()

    from applypilot.config import PROFILE_PATH as _profile_path
    from applypilot.config import check_tier
    from applypilot.database import get_connection

    # --- Utility modes (no Chrome/Claude needed) ---

    if mark_applied:
        from applypilot.apply.launcher import mark_job
        mark_job(mark_applied, "applied")
        console.print(f"[green]Marked as applied:[/green] {mark_applied}")

        return

    if mark_failed:
        from applypilot.apply.launcher import mark_job
        mark_job(mark_failed, "failed", reason=fail_reason)
        console.print(f"[yellow]Marked as failed:[/yellow] {mark_failed} ({fail_reason or 'manual'})")

        return

    if reset_failed:
        from applypilot.apply.launcher import reset_failed as do_reset
        count = do_reset()
        console.print(f"[green]Reset {count} failed job(s) for retry.[/green]")

        return

    # --- Full apply mode ---

    import os

    backend = get_agent_backend(
        preferred=agent if agent != "auto" else None,
        model=model,
    )

    os.environ["APPLYPILOT_AGENT"] = backend.name

    # Check 1: Tier 3 required (agent CLI + Chrome)
    check_tier(3, "auto-apply")

    # Check 2: Profile exists
    if not _profile_path.exists():
        console.print(
            "[red]Profile not found.[/red]\n"
            "Run [bold]applypilot init[/bold] to create your profile first."
        )
        raise typer.Exit(code=1)

    from applypilot.config import load_profile, load_search_config
    from applypilot.config_validation import ConfigError
    try:
        profile = load_profile()

        if any(
            profile.get(key) is None
            for key in ("personal", "work_authorization", "compensation")
        ):
            raise ConfigError("profile.json: auto-apply requires personal, work_authorization and compensation")
        load_search_config()
    except ConfigError as exc:
        console.print(str(exc), style="red", markup=False)
        raise typer.Exit(code=1) from None

    # Check 3: Tailored resumes exist (skip for --gen with --url)
    if config.TAILOR_RESUME and not (gen and url):
        conn = get_connection()
        from applypilot.canonical import refresh_canonical_jobs
        refresh_canonical_jobs(conn)
        ready = conn.execute(
            "SELECT COUNT(*) FROM jobs_work_queue WHERE tailored_resume_path IS NOT NULL AND applied_at IS NULL"
        ).fetchone()[0]

        if ready == 0:
            console.print(
                "[red]No tailored resumes ready.[/red]\n"
                "Run [bold]applypilot run score tailor[/bold] first to prepare applications."
            )
            raise typer.Exit(code=1)

    if gen:
        from applypilot.apply.launcher import build_manual_command, gen_prompt
        target = url or ""

        if not target:
            console.print("[red]--gen requires --url to specify which job.[/red]")
            raise typer.Exit(code=1)
        prompt_file = gen_prompt(
            target,
            min_score=min_score,
            model=backend.model,
            agent=backend.name,
            dry_run=dry_run,
        )

        if not prompt_file:
            console.print("[red]No matching job found for that URL.[/red]")
            raise typer.Exit(code=1)
        console.print(f"[green]Wrote prompt to:[/green] {prompt_file}")
        console.print("[yellow]Portal password omitted; this file still contains personal data.[/yellow]")
        console.print("\n[bold]Run manually:[/bold]")
        command = build_manual_command(
            agent=backend.name,
            model=backend.model,
            worker_id=0,
            prompt_file=prompt_file,
        )
        console.print(f"  {command}")

        return

    from applypilot.apply.launcher import main as apply_main

    if backend.name == "codex":
        ok, detail = codex_login_ok()

        if not ok:
            console.print(f"[yellow]Codex login status:[/yellow] {detail}")

    console.print("\n[bold blue]Launching Auto-Apply[/bold blue]")
    console.print(f"  Limit:    {'unlimited' if limit is None else limit}")
    console.print(f"  Workers:  {workers}")
    console.print(f"  Backend:  {backend.name}")
    console.print(f"  Mode:     {'continuous' if continuous else 'batch'}")
    console.print(f"  Headless: {headless}")
    console.print(f"  Dry run:  {dry_run}")
    console.print(f"  Save page: {save_page}")

    if url:
        console.print(f"  Target:   {url}")
    console.print()

    for handler in logging.getLogger().handlers:
        if isinstance(handler, RichHandler):
            handler.setLevel(logging.INFO if show_log else logging.CRITICAL + 1)

    apply_main(
        limit=limit,
        target_url=url,
        min_score=min_score,
        headless=headless,
        model=backend.model,
        dry_run=dry_run,
        continuous=continuous,
        workers=workers,
        agent=backend.name,
        save_page=save_page,
    )


def _render_score_distribution(
    title: str,
    distribution: list[tuple[int, int]],
) -> Table:
    table = Table(
        title=title,
        show_header=True,
        header_style="bold medium_purple",
    )
    table.add_column("Score", justify="center")
    table.add_column("Count", justify="right")
    table.add_column("Bar", width=30)

    counts = dict(distribution)
    max_count = max(counts.values(), default=0) or 1

    for score in range(10, 0, -1):
        count = counts.get(score, 0)
        bar_len = max(1, int(count / max_count * 30)) if count else 0

        color = (
            "sea_green3" if score >= 7
            else "tan" if score >= 5
            else "indian_red"
        )

        bar = f"[{color}]{'=' * bar_len}[/{color}]"
        table.add_row(str(score), str(count), bar)

    table.add_section()
    table.add_row("Total", str(sum(counts.values())), "", style="bold")

    return table

@app.command()
def status(
    show_sources: bool = typer.Option(
        False, "--show-sources", help="Display job counts by discovery source."
    ),
    min_score: int = typer.Option(
        7, "--min-score",
        help="Minimum fit score for readiness counts.",
    ),
) -> None:
    """Show pipeline statistics from the database."""
    _bootstrap()

    from applypilot.database import get_stats
    from applypilot.learning.memory import count_open_issues

    stats = get_stats(min_score=min_score)

    console.print("\n[bold]ApplyPilot Pipeline Status[/bold]\n")

    # Summary table
    summary = Table(
        title="Pipeline Overview",
        show_header=True,
        header_style="bold cyan",
    )
    summary.add_column("Metric", min_width=24)
    summary.add_column("Count", width=8, justify="right")

    summary.add_row("Discovery & Enrichment", "", style="bold sky_blue2")
    summary.add_row("Total jobs discovered", str(stats["total"]))
    summary.add_row("With full description", str(stats["with_description"]))
    summary.add_row("Pending enrichment", str(stats["pending_detail"]))
    summary.add_row(
        "Enrichment errors",
        f"[red]{stats['detail_errors']}[/red]",
    )

    summary.add_section()
    summary.add_row("Scoring", "", style="bold sky_blue2")
    summary.add_row("Scored by LLM", str(stats["scored"]))
    summary.add_row("Pending scoring", str(stats["unscored"]))

    if config.TAILOR_RESUME:
        summary.add_section()
        summary.add_row("Tailoring", "", style="bold sky_blue2")
        summary.add_row("Tailored resumes", str(stats["tailored"]))
        summary.add_row(
            f"Pending tailoring ({min_score}+)",
            str(stats["untailored_eligible"]),
        )
        summary.add_row("Cover letters", str(stats["with_cover_letter"]))

    summary.add_section()
    summary.add_row("Applications", "", style="bold sky_blue2")
    summary.add_row(
        f"Ready to apply ({min_score}+)",
        f"[tan]{stats['ready_to_apply']}[/tan]",
    )

    status_colours = {
        "applied": "sea_green3",
        "failed": "indian_red",
        "needs_review": "plum2",
        "human_required": "tan",
    }

    for status, count in stats["application_counts"].items():
        label = status.replace("_", " ").capitalize()
        colour = status_colours.get(status)
        value = f"[{colour}]{count}[/{colour}]" if colour else str(count)
        summary.add_row(label, value)

    open_issues = count_open_issues()
    issue_count = "[dim]N/A[/dim]" if open_issues is None else str(open_issues)

    if open_issues:
        issue_count = f"[tan]{open_issues}[/tan]"

    summary.add_section()
    summary.add_row("Agent Learning", "", style="bold sky_blue2")
    summary.add_row("Open issues", issue_count)

    console.print(summary)

    # Score distributions
    if stats["score_distribution"]:
        distributions = [
            _render_score_distribution(
                "Score Distribution (Total)",
                stats["score_distribution"],
            ),
            _render_score_distribution(
                "Score Distribution (Applied)",
                stats["applied_score_distribution"],
            ),
        ]

        console.print()
        console.print(Columns(distributions, padding=(0, 2)))

    # By site
    if show_sources and stats["by_site"]:
        site_table = Table(
            title="\nJobs by Source",
            show_header=True,
            header_style="bold magenta",
        )
        site_table.add_column("Site")
        site_table.add_column("Count", justify="right")

        for site, count in stats["by_site"]:
            site_table.add_row(site or "Unknown", str(count))

        console.print(site_table)

    console.print()


@app.command()
def dashboard() -> None:
    """Generate and open the HTML dashboard in your browser."""
    _bootstrap()

    from applypilot.view import open_dashboard

    open_dashboard()


@app.command()
def doctor(
    check_boards: bool = typer.Option(
        False, "--check-boards",
        help="Probe public ATS boards without modifying jobs.",
    ),
) -> None:
    """Check your setup and diagnose missing requirements."""
    import shutil

    from applypilot.config import (
        PROFILE_PATH,
        RESUME_PATH,
        RESUME_PDF_PATH,
        RESUME_TEX_PATH,
        SEARCH_CONFIG_PATH,
        codex_login_status,
        get_agent_backend,
        get_chrome_path,
        get_llm_provider,
        load_env,
    )

    load_env()

    ok_mark = "[green]OK[/green]"
    fail_mark = "[red]MISSING[/red]"
    warn_mark = "[yellow]WARN[/yellow]"

    results: list[tuple[str, str, str]] = []  # (check, status, note)

    # --- Tier 1 checks ---
    # Profile
    if PROFILE_PATH.exists():
        from applypilot.config import load_profile
        from applypilot.config_validation import ConfigError
        try:
            load_profile()
            results.append(("profile.json", ok_mark, str(PROFILE_PATH)))
        except ConfigError as exc:
            results.append(("profile.json", fail_mark, str(exc)))

    else:
        results.append((
            "profile.json", fail_mark,
            "Run 'applypilot init' to create",
        ))

    # Resume
    if RESUME_PATH.exists():
        results.append(("resume.txt", ok_mark, str(RESUME_PATH)))

    elif RESUME_TEX_PATH.exists():
        results.append((
            "resume.txt", warn_mark,
            "Only LaTeX source found — text is derived automatically",
        ))

    elif RESUME_PDF_PATH.exists():
        results.append((
            "resume.txt", warn_mark,
            "Only PDF found — plain-text needed for AI stages",
        ))

    else:
        results.append((
            "resume.txt", fail_mark,
            "Run 'applypilot init' to add your resume",
        ))

    if RESUME_TEX_PATH.exists():
        results.append(("resume.tex", ok_mark, str(RESUME_TEX_PATH)))

    # Search config
    if SEARCH_CONFIG_PATH.exists():
        from applypilot.config import load_search_config
        from applypilot.config_validation import ConfigError
        try:
            load_search_config()
            results.append(("searches.yaml", ok_mark, str(SEARCH_CONFIG_PATH)))
        except ConfigError as exc:
            results.append(("searches.yaml", fail_mark, str(exc)))

    else:
        results.append((
            "searches.yaml", warn_mark,
            "Will use example config — run 'applypilot init'",
        ))

    from applypilot.config import DEFAULTS
    from applypilot.config_validation import ConfigError, ExecutionSettings, validate_config
    from applypilot.discovery.ats_common import load_employers
    try:
        validate_config(DEFAULTS, ExecutionSettings, "execution defaults")
        results.append(("Execution defaults", ok_mark, "Validated"))
    except ConfigError as exc:
        results.append(("Execution defaults", fail_mark, str(exc)))

    for provider in ("greenhouse", "lever", "ashby"):
        try:
            count = len(load_employers(provider))
            results.append((
                f"{provider} registry",
                ok_mark,
                f"{count} enabled boards",
            ))
        except ConfigError as exc:
            results.append((f"{provider} registry", fail_mark, str(exc)))

    # jobspy (discovery dep installed separately)
    try:
        import jobspy  # noqa: F401
        results.append((
            "python-jobspy", ok_mark,
            "Job board scraping available",
        ))
    except ImportError:
        results.append(("python-jobspy", warn_mark,
                        "pip install --no-deps python-jobspy && pip install pydantic tls-client requests markdownify regex"))

    # --- Tier 2 checks ---
    import os
    provider = get_llm_provider()
    model = os.environ.get("LLM_MODEL", "")

    if provider == "gemini":
        results.append((
            "LLM provider", ok_mark,
            f"Gemini ({model or 'gemini-2.0-flash'})",
        ))

    elif provider == "openai":
        results.append((
            "LLM provider", ok_mark,
            f"OpenAI ({model or 'gpt-4o-mini'})",
        ))

    elif provider == "local":
        results.append((
            "LLM provider", ok_mark,
            f"Local: {os.environ.get('LLM_URL')}",
        ))

    elif provider == "codex":
        ok, detail = codex_login_status()

        if ok:
            results.append((
                "LLM provider", ok_mark,
                f"Codex ({model or 'gpt-5.4-mini'})",
            ))
            results.append(("Codex login", ok_mark, detail))

        else:
            results.append((
                "LLM provider", fail_mark,
                "Codex selected but not logged in",
            ))
            results.append(("Codex login", fail_mark, detail))

    else:
        results.append(("LLM provider", fail_mark,
                        "Set LLM_PROVIDER in ~/.applypilot/.env (run 'applypilot init')"))

    # --- Tier 3 checks ---
    import os

    if os.getenv("APPLYPILOT_GMAIL_ENABLED", "false").lower() == "true":
        try:
            from applypilot.integrations.gmail_mcp import mailbox_status
            info = mailbox_status()
            status = info.get("status", "gmail_unavailable")
            results.append((
                "Gmail mailbox",
                ok_mark if status == "ok" else warn_mark,
                status,
            ))
        except ImportError:
            results.append((
                "Gmail dependencies", fail_mark,
                "Install with pip install -e '.[gmail]'",
            ))
        except Exception:
            results.append(("Gmail mailbox", warn_mark, "gmail_unavailable"))

    else:
        results.append(("Gmail integration", warn_mark, "Disabled"))

    backend = get_agent_backend()
    results.append(("Agent backend", ok_mark, backend))

    if backend == "codex":
        from applypilot.config import codex_login_status
        codex_bin = shutil.which("codex")

        if codex_bin:
            ok, detail = codex_login_status()

            if ok:
                results.append(("Codex CLI", ok_mark, codex_bin))
                results.append(("Codex login", ok_mark, detail))

            else:
                results.append(("Codex CLI", ok_mark, codex_bin))
                results.append(("Codex login", fail_mark, detail))

        else:
            results.append((
                "Codex CLI", fail_mark,
                "Install Codex from https://github.com/openai/codex",
            ))

    else:
        claude_bin = shutil.which("claude")

        if claude_bin:
            results.append(("Claude Code CLI", ok_mark, claude_bin))

        else:
            results.append(("Claude Code CLI", fail_mark,
                            "Install from https://claude.ai/code (needed for auto-apply)"))

    # Chrome
    try:
        chrome_path = get_chrome_path()
        results.append(("Chrome/Chromium", ok_mark, chrome_path))
    except FileNotFoundError:
        results.append(("Chrome/Chromium", fail_mark,
                        "Install Chrome or set CHROME_PATH env var (needed for auto-apply)"))

    # Node.js / npx (for Playwright MCP)
    npx_bin = shutil.which("npx")

    if npx_bin:
        results.append(("Node.js (npx)", ok_mark, npx_bin))

    else:
        results.append(("Node.js (npx)", fail_mark,
                        "Install Node.js 18+ from nodejs.org (needed for auto-apply)"))

    # CapSolver (optional)
    capsolver = os.environ.get("CAPSOLVER_API_KEY")

    if capsolver:
        results.append((
            "CapSolver API key", ok_mark,
            "CAPTCHA solving enabled",
        ))

    else:
        results.append(("CapSolver API key", "[dim]optional[/dim]",
                        "Set CAPSOLVER_API_KEY in .env for CAPTCHA solving"))

    if check_boards:
        from importlib import import_module

        from applypilot.discovery.ats_common import check_boards as probe_boards

        for provider in ("greenhouse", "lever", "ashby"):
            try:
                fetch = import_module(f"applypilot.discovery.{provider}").fetch_board

                for board in probe_boards(provider, fetch):
                    results.append((f"{provider}/{board['board']}",
                                    warn_mark if board["error"] else ok_mark,
                                    (
                                        board["error"]
                                        or f"{board['postings']} postings"
                                    )))
            except Exception as exc:
                results.append((f"{provider} boards", warn_mark, str(exc)))

    # --- Render results ---
    console.print()
    console.print("[bold]ApplyPilot Doctor[/bold]\n")

    col_w = max(len(r[0]) for r in results) + 2

    for check, status, note in results:
        pad = " " * (col_w - len(check))
        console.print(f"  {check}{pad}{status}  [dim]{note}[/dim]")

    console.print()

    # Tier summary
    from applypilot.config import TIER_LABELS, get_tier
    tier = get_tier()
    console.print(f"[bold]Current tier: Tier {tier} — {TIER_LABELS[tier]}[/bold]")

    if tier == 1:
        console.print("[dim]  → Tier 2 unlocks: scoring, tailoring, cover letters (needs an LLM provider)[/dim]")
        console.print("[dim]  → Tier 3 unlocks: auto-apply (needs Claude Code CLI or Codex + Chrome + Node.js)[/dim]")

    elif tier == 2:
        console.print("[dim]  → Tier 3 unlocks: auto-apply (needs Claude Code CLI or Codex + Chrome + Node.js)[/dim]")

    console.print()


if __name__ == "__main__":
    app()
