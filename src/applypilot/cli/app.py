"""App."""
from __future__ import annotations

import logging
import typer
from rich.logging import RichHandler
from applypilot import __version__, config
from applypilot.learning.memory import read_open_issues
from rich import get_console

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


def init() -> None:
    """Run the first-time setup wizard (profile, resume, search config)."""
    from applypilot.cli.wizard.setup import run_wizard

    run_wizard()


from applypilot.cli.pipeline import run
from applypilot.cli.apply import apply
from applypilot.cli.status import status, dashboard
from applypilot.cli.doctor import doctor

app.command()(init)
app.command()(run)
app.command()(apply)
app.command()(status)
app.command()(dashboard)
app.command()(doctor)
