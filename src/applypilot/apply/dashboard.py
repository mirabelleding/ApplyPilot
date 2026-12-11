"""Rich live dashboard for the apply pipeline.

Displays real-time worker status, job progress, and recent events
in a terminal dashboard using the Rich library.
"""

import logging
import threading
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from rich.align import Align
from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from applypilot.apply.usage import TokenUsage

logger = logging.getLogger(__name__)


@dataclass
class WorkerState:
    """Tracks the current state of the apply worker."""

    worker_id: int = 0
    status: str = "starting"  # starting, applying, applied, failed, expired, captcha, idle, done
    job_title: str = ""
    company: str = ""
    score: int = 0
    start_time: float = 0.0
    actions: int = 0
    last_action: str = ""
    jobs_applied: int = 0
    jobs_failed: int = 0
    jobs_done: int = 0
    total_cost: float = 0.0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    usage_reports: int = 0
    log_file: Path | None = None
    application_results: dict[str, str] = field(default_factory=dict)


# Module-level state (thread-safe via _lock)
_worker_states: dict[int, WorkerState] = {}
_application_results: dict[str, str] = {}
_events: list[str] = []
_model = ""
_lock = threading.Lock()
MAX_EVENTS = 8


# ---------------------------------------------------------------------------
# State mutation helpers
# ---------------------------------------------------------------------------

def init_worker(worker_id: int = 0) -> None:
    """Register the worker in the dashboard state."""
    with _lock:
        _worker_states[worker_id] = WorkerState(worker_id=worker_id)


def update_state(worker_id: int = 0, **kwargs) -> None:
    """Update the worker's state fields.

    Args:
        worker_id: Which worker to update.
        **kwargs: Field names and values to set on WorkerState.
    """
    with _lock:
        state = _worker_states.get(worker_id)

        if state is not None:
            for key, value in kwargs.items():
                setattr(state, key, value)


def get_state(worker_id: int = 0) -> WorkerState | None:
    """Read the worker's current state."""
    with _lock:
        return _worker_states.get(worker_id)


def add_event(msg: str) -> None:
    """Add a timestamped event to the scrolling event log.

    Args:
        msg: Rich markup string describing the event.
    """
    ts = datetime.now().strftime("%H:%M:%S")
    with _lock:
        _events.append(f"[dim]{ts}[/dim] {msg}")

        if len(_events) > MAX_EVENTS:
            _events.pop(0)


def record_application_result(
    worker_id: int,
    url: str,
    *,
    status: str,
) -> None:
    with _lock:
        results = _worker_states[worker_id].application_results

        if results.get(url) != "applied":
            results[url] = status

        if _application_results.get(url) != "applied":
            _application_results[url] = status


def record_usage(worker_id: int, usage: TokenUsage, cost: float = 0.0) -> None:
    with _lock:
        state = _worker_states.get(worker_id)

        if state is not None:
            state.input_tokens += usage.input_tokens
            state.cached_input_tokens += usage.cached_input_tokens
            state.output_tokens += usage.output_tokens
            state.usage_reports += 1
            state.total_cost += cost


def reset_dashboard(model: str = "") -> None:
    global _model

    with _lock:
        _model = model
        _worker_states.clear()
        _application_results.clear()
        _events.clear()

# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

# Status -> Rich style mapping
_STATUS_STYLES: dict[str, str] = {
    "starting": "dim",
    "idle": "dim",
    "applying": "yellow",
    "applied": "bold green",
    "failed": "red",
    "expired": "dim red",
    "human_required": "yellow",
    "captcha": "magenta",
    "login_issue": "red",
    "done": "bold",
    "needs_review": "magenta",
    "excluded": "dim",
}


def render_dashboard(*, dry_run: bool = False) -> Table:
    table = Table(title="ApplyPilot Dashboard", expand=True, show_lines=False)
    table.add_column("W", style="bold", width=3, justify="center")
    table.add_column("Job", min_width=30, max_width=50, no_wrap=True)
    table.add_column("Status", width=10, justify="center")
    table.add_column("Time", width=6, justify="right")
    table.add_column("Last Action", min_width=20, max_width=50, overflow="fold")
    table.add_column("Processed", width=9, justify="right")
    table.add_column("OK", width=4, justify="right", style="green")
    table.add_column("Fail Att.", width=9, justify="right", style="red")

    with _lock:
        states = [
            replace(s, application_results=s.application_results.copy())
            for s in sorted(_worker_states.values(), key=lambda s: s.worker_id)
        ]
        application_results = _application_results.copy()

    total_failed = 0

    for s in states:
        elapsed = ""

        if s.start_time and s.status == "applying":
            elapsed = f"{int(time.time() - s.start_time)}s"

        status_text = Text(
            s.status.upper(),
            style=_STATUS_STYLES.get(s.status, ""),
        )

        job_text = f"{s.job_title[:28]} @ {s.company[:16]}" if s.job_title else ""

        table.add_row(
            str(s.worker_id),
            job_text,
            status_text,
            elapsed,
            Text(s.last_action),
            str(len(s.application_results)),
            str(sum(v == "applied" for v in s.application_results.values())),
            str(s.jobs_failed),
        )

        total_failed += s.jobs_failed

    total_apps = len(application_results)
    total_applied = sum(v == "applied" for v in application_results.values())

    table.add_section()
    table.add_row(
        "", "", "", "", "TOTAL",
        str(total_apps),
        str(total_applied),
        str(total_failed),
        style="bold",
    )

    return table


def render_summary(*, dry_run: bool = False) -> Table:
    with _lock:
        results = _application_results.copy()

    outcomes = (
        ("applied", "Applied", "sea_green3"),
        ("failed", "Failed", "indian_red"),
        ("excluded", "Excluded", "white"),
        ("needs_review", "Needs Review", "plum2"),
        ("human_required", "Human Required", "tan"),
    )

    total = len(results)
    applied = sum(v == "applied" for v in results.values())
    excluded = sum(v == "excluded" for v in results.values())

    eligible = total - excluded
    success_rate = applied / eligible if eligible and not dry_run else None
    rate = f"{success_rate:.1%}" if success_rate is not None else "—"

    table = Table(title="Application Summary", expand=False)
    table.add_column("Outcome", min_width=16)
    table.add_column("Count", width=8, justify="right")

    for status, label, style in outcomes:
        count = sum(v == status for v in results.values())
        table.add_row(label, str(count), style=style)

    if dry_run:
        table.add_row(
            "Dry Run",
            str(sum(v == "dry_run" for v in results.values())),
        )

    table.add_section()
    table.add_row("Total", str(total), style="bold")

    rate_style = (
        "bold white" if success_rate is None
        else "bold sea_green3" if success_rate >= 0.7
        else "bold tan" if success_rate >= 0.4
        else "bold indian_red"
    )

    table.add_row(
        Text("Success Rate", style="bold"),
        Text(rate, style=rate_style),
    )

    return table


def render_usage() -> Table:
    totals = get_totals()
    table = Table(title="Token Usage", expand=False, show_header=False)
    table.add_column("Metric", min_width=18)
    table.add_column("Value", min_width=13, justify="right")
    table.add_row("Model", Text(_model or "—"))

    for label, key in (
        ("Input tokens", "input_tokens"),
        ("Cached input", "cached_input_tokens"),
        ("Uncached input", "uncached_input_tokens"),
        ("Output tokens", "output_tokens"),
    ):
        table.add_row(
            label,
            f"{totals[key]:,}" if totals["usage_reports"] else "—",
        )

    rate = f"{totals['cache_hit_rate']:.1%}" if totals["input_tokens"] else "—"
    table.add_row("Cache hit rate", rate)

    if totals["cost"]:
        table.add_row("Reported cost", f"${totals['cost']:.3f}")

    return table


def render_full(*, dry_run: bool = False) -> Group:
    table = render_dashboard(dry_run=dry_run)
    summary = Table.grid(expand=True, padding=0)
    summary.add_column(ratio=1, vertical="top")
    summary.add_column(ratio=1, vertical="top")
    summary.add_row(
        Align.left(render_usage()),
        Align.right(render_summary(dry_run=dry_run)),
    )

    with _lock:
        event_lines = list(_events)

    if event_lines:
        events_panel = Panel(
            Text.from_markup("\n".join(event_lines)),
            title="Recent Events",
            border_style="dim",
            height=min(MAX_EVENTS + 2, len(event_lines) + 2),
        )

        return Group(table, summary, events_panel)

    return Group(table, summary)


def get_totals() -> dict[str, int | float]:
    """Compute aggregate totals across all workers.

    Returns:
        Application totals, reported cost and aggregate token usage.
    """
    with _lock:
        applied = sum(s.jobs_applied for s in _worker_states.values())
        failed = sum(s.jobs_failed for s in _worker_states.values())
        cost = sum(s.total_cost for s in _worker_states.values())
        reports = sum(s.usage_reports for s in _worker_states.values())
        usage = TokenUsage(
            sum(s.input_tokens for s in _worker_states.values()),
            sum(s.cached_input_tokens for s in _worker_states.values()),
            sum(s.output_tokens for s in _worker_states.values()),
        )

    return {
        "applied": applied,
        "failed": failed,
        "cost": cost,
        "usage_reports": reports,
        "input_tokens": usage.input_tokens,
        "cached_input_tokens": usage.cached_input_tokens,
        "uncached_input_tokens": usage.uncached_input_tokens,
        "output_tokens": usage.output_tokens,
        "cache_hit_rate": usage.cache_hit_rate,
    }
