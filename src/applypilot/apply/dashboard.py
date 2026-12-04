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

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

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
    log_file: Path | None = None
    application_results: dict[str, str] = field(default_factory=dict)


# Module-level state (thread-safe via _lock)
_worker_states: dict[int, WorkerState] = {}
_application_results: dict[str, str] = {}
_events: list[str] = []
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


def reset_dashboard() -> None:
    with _lock:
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
    table.add_column("Status", width=12, justify="center")
    table.add_column("Time", width=6, justify="right")
    table.add_column("Last Action", min_width=20, max_width=35, no_wrap=True)
    table.add_column("Processed", width=9, justify="right")
    table.add_column("OK", width=4, justify="right", style="green")
    table.add_column("Fail Att.", width=9, justify="right", style="red")
    table.add_column("Cost", width=8, justify="right")

    with _lock:
        states = [
            replace(s, application_results=s.application_results.copy())
            for s in sorted(_worker_states.values(), key=lambda s: s.worker_id)
        ]
        application_results = _application_results.copy()

    total_failed = 0
    total_cost = 0.0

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
            s.last_action[:35] if s.last_action else "",
            str(len(s.application_results)),
            str(sum(v == "applied" for v in s.application_results.values())),
            str(s.jobs_failed),
            f"${s.total_cost:.3f}" if s.total_cost else "",
        )

        total_failed += s.jobs_failed
        total_cost += s.total_cost

    total_apps = len(application_results)
    total_applied = sum(v == "applied" for v in application_results.values())
    unique_failed = sum(v == "failed" for v in application_results.values())
    total_excluded = sum(v == "excluded" for v in application_results.values())
    total_review = sum(v == "needs_review" for v in application_results.values())

    table.add_section()
    table.add_row(
        "", "", "", "", "TOTAL",
        str(total_apps),
        str(total_applied),
        str(total_failed),
        f"${total_cost:.3f}",
        style="bold",
    )

    rate = (
        f"{total_applied / total_apps:.1%}"
        if total_apps and not dry_run
        else "—"
    )

    table.caption = (
        f"Failed: {unique_failed} | "
        f"Excluded: {total_excluded} | "
        f"Needs Review: {total_review} | "
        f"Success Rate: {rate}"
    )
    table.caption_justify = "right"
    table.caption_style = "white"

    return table


def render_full(*, dry_run: bool = False) -> Table | Group:
    """Render the dashboard table plus the recent events panel.

    Returns:
        A Rich Group (table + events panel) or just the table if no events.
    """
    table = render_dashboard(dry_run=dry_run)

    with _lock:
        event_lines = list(_events)

    if event_lines:
        event_text = Text.from_markup("\n".join(event_lines))
        events_panel = Panel(
            event_text,
            title="Recent Events",
            border_style="dim",
            height=min(MAX_EVENTS + 2, len(event_lines) + 2),
        )
        return Group(table, events_panel)

    return table


def get_totals() -> dict[str, int | float]:
    """Compute aggregate totals across all workers.

    Returns:
        Dict with keys: applied, failed, cost.
    """
    with _lock:
        applied = sum(s.jobs_applied for s in _worker_states.values())
        failed = sum(s.jobs_failed for s in _worker_states.values())
        cost = sum(s.total_cost for s in _worker_states.values())
    return {"applied": applied, "failed": failed, "cost": cost}
