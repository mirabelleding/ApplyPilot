"""Apply orchestration: acquire jobs, spawn agent sessions, track results.

This is the main entry point for the apply pipeline. It pulls jobs from
the database, launches Chrome plus the selected agent backend for each one,
parses the result, and updates the database. Supports parallel workers via
--workers.
"""
import atexit
import json
import logging
import os
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rich import get_console
from rich.live import Live

from applypilot import config, telemetry
from applypilot.agent import (
    build_gmail_override_args,
    build_playwright_override_args,
    build_simplify_mcp_config,
    build_simplify_override_args,
    get_agent_backend,
)
from applypilot.apply import prompt as prompt_mod
from applypilot.apply.chrome import (
    BASE_CDP_PORT,
    ChromeStartupError,
    _kill_process_tree,
    cleanup_on_exit,
    cleanup_worker,
    kill_all_chrome,
    launch_chrome,
    reset_worker_dir,
)
from applypilot.apply.dashboard import (
    add_event,
    get_state,
    get_totals,
    init_worker,
    record_application_result,
    record_usage,
    render_full,
    reset_dashboard,
    update_state,
)
from applypilot.apply.usage import (
    is_usage_exhausted,
    is_usage_exhausted_line,
    may_have_submitted,
    normalize_usage,
)
from applypilot.database import get_connection
from applypilot.integrations.simplify import format_outcome as format_simplify_outcome
from applypilot.learning.memory import record_agent_reflection

logger = logging.getLogger(__name__)

# Blocked sites loaded from config/sites.yaml
def _load_blocked():
    from applypilot.config import load_blocked_sites

    return load_blocked_sites()

# How often to poll the DB when the queue is empty (seconds)
POLL_INTERVAL = config.DEFAULTS["poll_interval"]

# Thread-safe shutdown coordination
_stop_event = threading.Event()
_quota_exhausted = threading.Event()

# Track active agent processes for skip (Ctrl+C) handling
_claude_procs: dict[int, subprocess.Popen] = {}
_claude_lock = threading.Lock()

# Register cleanup on exit
atexit.register(cleanup_on_exit)

if platform.system() != "Windows":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))


# ---------------------------------------------------------------------------
# MCP config
# ---------------------------------------------------------------------------

def _make_mcp_config(cdp_port: int, mail_context: str = "") -> dict:
    """Build MCP config dict for a specific CDP port."""
    mcp_config = {
        "mcpServers": {
            "playwright": {
                "command": "npx",
                "args": [
                    "@playwright/mcp@latest",
                    f"--cdp-endpoint=http://localhost:{cdp_port}",
                    f"--viewport-size={config.DEFAULTS['viewport']}",
                ],
            },
        }
    }

    if config.SIMPLIFY_ENABLED:
        mcp_config["mcpServers"]["simplify"] = build_simplify_mcp_config(cdp_port)
        mcp_config["mcpServers"]["playwright"]["args"].append("--caps=vision")

    if os.getenv("APPLYPILOT_GMAIL_ENABLED", "false").lower() == "true":
        mcp_config["mcpServers"]["gmail"] = {
            "command": sys.executable,
            "args": ["-m", "applypilot.integrations.gmail_mcp"],
            "env": {
                "APPLYPILOT_DIR": str(config.APP_DIR.resolve()),
                "APPLYPILOT_MAIL_CONTEXT": mail_context,
            },
        }

    return mcp_config


def _make_codex_overrides(cdp_port: int, mail_context: str = "") -> list[str]:
    """Build `codex exec -c` overrides for Playwright MCP."""
    args = build_playwright_override_args(cdp_port)

    if config.SIMPLIFY_ENABLED:
        args.extend(build_simplify_override_args(cdp_port))

    if os.getenv("APPLYPILOT_GMAIL_ENABLED", "false").lower() == "true":
        args.extend(build_gmail_override_args(mail_context))

    return args


# ---------------------------------------------------------------------------
# Database operations
# ---------------------------------------------------------------------------

def acquire_job(
    target_url: str | None = None,
    min_score: int = 7,
    worker_id: int = 0,
    dry_run: bool = False,
) -> dict | None:
    """Atomically acquire the next eligible job from the application queue."""
    tailor_resume = config.TAILOR_RESUME

    ready_status = (
        "apply_status IS NULL"
        if dry_run
        else "(apply_status IS NULL OR apply_status = 'dry_run')"
    )

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")
        from applypilot.canonical import refresh_canonical_jobs, resolve_target
        from applypilot.job_identity import register_application_guard
        refresh_canonical_jobs(conn)
        register_application_guard(conn)
        from applypilot.integrations.recruitment_mail import register_employer_guard
        register_employer_guard(
            conn, enabled=(
                os.getenv("APPLYPILOT_GMAIL_ENABLED", "false").lower()
                == "true"
            ),
        )
        from applypilot.apply.scheduling import register_ats_guard
        register_ats_guard(conn)

        if target_url:
            target = resolve_target(conn, target_url)

            if not target:
                conn.rollback()

                return None

            row = conn.execute("""
                SELECT url, title, site, application_url, tailored_resume_path,
                       fit_score, location, full_description, cover_letter_path,
                       apply_status, last_attempted_at
                FROM jobs_work_queue
                WHERE url = ?
                  AND (NOT ? OR tailored_resume_path IS NOT NULL)
                  AND applied_at IS NULL
                  AND unique_application_candidate(url, application_url)
                  AND unique_employer_candidate(url, application_url, site)
                  AND available_ats_candidate(url, application_url)
                  AND (apply_status IS NULL OR apply_status IN ('failed', 'dry_run'))
                LIMIT 1
            """, (
                target, tailor_resume
            )).fetchone()

        else:
            blocked_sites, blocked_patterns = _load_blocked()

            retry_before = (
                datetime.now(timezone.utc) - timedelta(minutes=30)
            ).isoformat()

            params: list = [
                tailor_resume,
                retry_before,
                config.DEFAULTS["max_apply_attempts"],
                min_score,
            ]

            site_clause = ""

            if blocked_sites:
                placeholders = ",".join("?" * len(blocked_sites))
                site_clause = f"AND site NOT IN ({placeholders})"
                params.extend(blocked_sites)

            url_clauses = ""

            if blocked_patterns:
                url_clauses = " ".join(
                    "AND url NOT LIKE ?" for _ in blocked_patterns
                )
                params.extend(blocked_patterns)

            row = conn.execute(f"""
                SELECT url, title, site, application_url, tailored_resume_path,
                       fit_score, location, full_description, cover_letter_path,
                       apply_status, last_attempted_at
                FROM jobs_work_queue
                WHERE (NOT ? OR tailored_resume_path IS NOT NULL)
                  AND applied_at IS NULL
                  AND unique_application_candidate(url, application_url)
                  AND unique_employer_candidate(url, application_url, site)
                  AND available_ats_candidate(url, application_url)
                  AND (
                      {ready_status}
                      OR (
                          apply_status = 'failed'
                          AND (
                              last_attempted_at IS NULL
                              OR last_attempted_at <= ?
                          )
                      )
                  )
                  AND (apply_attempts IS NULL OR apply_attempts < ?)
                  AND fit_score >= ?
                  {site_clause}
                  {url_clauses}
                ORDER BY RANDOM()
                LIMIT 1
            """, params).fetchone()

        if not row:
            conn.rollback()

            return None

        from applypilot.config import is_manual_ats

        apply_url = row["application_url"] or row["url"]

        if is_manual_ats(apply_url):
            conn.execute("""
                UPDATE jobs
                SET apply_status = 'manual', apply_error = 'manual ATS'
                WHERE url = ?
            """, (row["url"],))
            conn.commit()
            logger.info("Skipping manual ATS: %s", row["url"][:80])

            return None

        now = datetime.now(timezone.utc).isoformat()

        conn.execute("""
            UPDATE jobs
            SET apply_status = 'in_progress',
                agent_id = ?,
                last_attempted_at = ?
            WHERE url = ?
        """, (f"worker-{worker_id}", now, row["url"]))

        conn.commit()

        job = dict(row)

        if not tailor_resume:
            job["tailored_resume_path"] = str(config.RESUME_PDF_PATH)

        return job

    except Exception:
        conn.rollback()
        raise


def mark_result(
    url: str,
    status: str,
    error: str | None = None,
    duration_ms: int | None = None,
    task_id: str | None = None,
) -> None:
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()

    if status == "dry_run":
        conn.execute("""
            UPDATE jobs SET apply_status = 'dry_run',
                            apply_error = NULL,
                            agent_id = NULL,
                            apply_duration_ms = ?,
                            apply_task_id = ?
            WHERE url = ?
        """, (duration_ms, task_id, url))

    elif status == "applied":
        conn.execute("""
            UPDATE jobs SET apply_status = 'applied',
                           applied_at = ?,
                           apply_error = NULL,
                           apply_attempts = COALESCE(apply_attempts, 0) + 1,
                           agent_id = NULL,
                           apply_duration_ms = ?,
                           apply_task_id = ?
            WHERE url = ?
        """, (now, duration_ms, task_id, url))

    else:
        conn.execute("""
            UPDATE jobs SET apply_status = ?,
                           apply_error = ?,
                           apply_attempts = COALESCE(apply_attempts, 0) + 1,
                           agent_id = NULL,
                           apply_duration_ms = ?,
                           apply_task_id = ?
            WHERE url = ?
        """, (status, error or "unknown", duration_ms, task_id, url))

    conn.commit()


def release_lock(url: str) -> None:
    conn = get_connection()
    conn.execute("""
        UPDATE jobs SET apply_status = NULL, agent_id = NULL
        WHERE url = ? AND apply_status = 'in_progress'
    """, (url,))
    conn.commit()


def release_quota_job(job: dict, *, submission_uncertain: bool = False) -> None:
    """Release a claim without recording quota exhaustion as a job failure."""
    conn = get_connection()

    if submission_uncertain:
        conn.execute("""
            UPDATE jobs SET apply_status = 'needs_review',
                            apply_error = 'submission_uncertain',
                            agent_id = NULL
            WHERE url = ? AND apply_status = 'in_progress'
        """, (job["url"],))

    else:
        conn.execute("""
            UPDATE jobs SET apply_status = ?, last_attempted_at = ?, agent_id = NULL
            WHERE url = ? AND apply_status = 'in_progress'
        """, (job.get("apply_status"), job.get("last_attempted_at"), job["url"]))

    conn.commit()


def _stop_for_quota(worker_id: int) -> None:
    with _claude_lock:
        if _quota_exhausted.is_set():
            return

        _quota_exhausted.set()
        _stop_event.set()
        peers = [
            proc
            for wid, proc in _claude_procs.items()
            if wid != worker_id
        ]

    add_event(f"[W{worker_id}] Token allowance exhausted — stopping")

    for proc in peers:
        if proc.poll() is None:
            _kill_process_tree(proc.pid)


# ---------------------------------------------------------------------------
# Utility modes (--gen, --mark-applied, --mark-failed, --reset-failed)
# ---------------------------------------------------------------------------

def gen_prompt(target_url: str, min_score: int = 7,
               model: str = "sonnet", worker_id: int = 0,
               agent: str | None = None, dry_run: bool = False) -> Path | None:
    """Generate a prompt file and print the agent CLI command for manual debugging.

    Returns:
        Path to the generated prompt file, or None if no job found.
    """
    job = acquire_job(
        target_url=target_url,
        min_score=min_score,
        worker_id=worker_id,
        dry_run=dry_run,
    )

    if not job:
        return None

    # Read resume text
    resume_path = job.get("tailored_resume_path")
    txt_path = Path(resume_path).with_suffix(".txt") if resume_path else None
    resume_text = ""

    if txt_path and txt_path.exists():
        resume_text = txt_path.read_text(encoding="utf-8")

    prompt = prompt_mod.build_prompt(job=job, tailored_resume=resume_text)

    # Release the lock so the job stays available
    release_lock(job["url"])

    # Write prompt file
    config.ensure_dirs()
    site_slug = (job.get("site") or "unknown")[:20].replace(" ", "_")
    prompt_file = config.LOG_DIR / f"prompt_{site_slug}_{job['title'][:30].replace(' ', '_')}.txt"
    prompt_file.write_text(prompt, encoding="utf-8")

    # Write MCP config for reference
    port = BASE_CDP_PORT + worker_id
    mcp_path = config.APP_DIR / f".mcp-apply-{worker_id}.json"
    mcp_path.write_text(json.dumps(_make_mcp_config(port)), encoding="utf-8")

    return prompt_file


def mark_job(url: str, status: str, reason: str | None = None) -> None:
    """Manually mark a job's apply status in the database.

    Args:
        url: Job URL to mark.
        status: Either 'applied' or 'failed'.
        reason: Failure reason (only for status='failed').
    """
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()

    if status == "applied":
        conn.execute("""
            UPDATE jobs SET apply_status = 'applied', applied_at = ?,
                           apply_error = NULL, agent_id = NULL
            WHERE url = ?
        """, (now, url))

    else:
        conn.execute("""
            UPDATE jobs SET apply_status = ?,
                        apply_error = ?,
                        agent_id = NULL
            WHERE url = ?
        """, (status, reason or "manual", url))
    conn.commit()


def reset_failed() -> int:
    """Reset all failed jobs so they can be retried.

    Returns:
        Number of jobs reset.
    """
    conn = get_connection()
    cursor = conn.execute("""
        UPDATE jobs SET apply_status = NULL,
                    apply_error = NULL,
                    apply_attempts = 0,
                    agent_id = NULL
        WHERE apply_status = 'failed'
    """)
    conn.commit()

    return cursor.rowcount


def build_manual_command(
    *,
    agent: str | None = None,
    model: str = "sonnet",
    worker_id: int = 0,
    prompt_file: Path,
) -> str:
    """Build a copy-paste command for manually running the agent."""
    backend = get_agent_backend(agent, model=model)
    port = BASE_CDP_PORT + worker_id
    mcp_path = config.APP_DIR / f".mcp-apply-{worker_id}.json"

    if backend.name == "codex":
        return (
            f"codex exec --model {backend.model} --dangerously-bypass-approvals-and-sandbox "
            f'--cd "{config.APP_DIR}" --skip-git-repo-check '
            f"{shlex.join(_make_codex_overrides(port))} "
            f'--output-last-message "{prompt_file.with_suffix(".last-message.txt")}" '
            f'< "{prompt_file}"'
        )

    return (
        f"claude --model {backend.model} -p "
        f"--mcp-config {mcp_path} "
        f"--permission-mode bypassPermissions < {prompt_file}"
    )


def _build_agent_command(
    backend_name: str,
    binary: str,
    model: str,
    port: int,
    worker_id: int,
    worker_dir: Path,
    mail_context: str = "",
) -> tuple[list[str], Path | None]:
    """Build the runtime command for the selected backend."""

    if backend_name == "codex":
        last_message_path = worker_dir / "last-message.txt"
        cmd = [
            binary,
            "exec",
            "--json",
            "--model",
            model,
            "--dangerously-bypass-approvals-and-sandbox",
            "--cd",
            str(worker_dir),
            "--skip-git-repo-check",
            "--output-last-message",
            str(last_message_path),
            *_make_codex_overrides(port, mail_context),
            "-",
        ]

        return cmd, last_message_path

    mcp_config_path = config.APP_DIR / f".mcp-apply-{worker_id}.json"
    cmd = [
        binary,
        "--model",
        model,
        "-p",
        "--mcp-config",
        str(mcp_config_path),
        "--permission-mode",
        "bypassPermissions",
        "--no-session-persistence",
        "--disallowedTools",
        (
            "mcp__gmail__draft_email,mcp__gmail__modify_email,"
            "mcp__gmail__delete_email,mcp__gmail__download_attachment,"
            "mcp__gmail__batch_modify_emails,mcp__gmail__batch_delete_emails,"
            "mcp__gmail__create_label,mcp__gmail__update_label,"
            "mcp__gmail__delete_label,mcp__gmail__get_or_create_label,"
            "mcp__gmail__list_email_labels,mcp__gmail__create_filter,"
            "mcp__gmail__list_filters,mcp__gmail__get_filter,"
            "mcp__gmail__delete_filter"
        ),
        "--output-format",
        "stream-json",
        "--verbose",
        "-",
    ]

    return cmd, None

# ---------------------------------------------------------------------------
# MCP error classification
# ---------------------------------------------------------------------------
def _classify_mcp_error(item: dict) -> str:
    error = item.get("error") or {}
    result = item.get("result") or {}

    messages = [error.get("message", "")]

    messages.extend(
        content.get("text", "")
        for content in result.get("content", [])
        if content.get("type") == "text"
    )

    message = "\n".join(messages).lower()

    patterns = {
        "pointer_intercepted": (
            "intercepts pointer events",
            "intercepted pointer",
        ),
        "element_not_visible": (
            "element is not visible",
            "element is hidden",
        ),
        "element_not_enabled": ("element is not enabled",),
        "element_not_stable": ("element is not stable",),
        "element_detached": ("detached from the dom",),
        "strict_mode_violation": ("strict mode violation",),
        "stale_reference": ("not found in the current page snapshot",),
        "browser_disconnected": (
            "browser has been closed",
            "browser disconnected",
            "target closed",
        ),
        "cdp_protocol_error": ("protocol error",),
        "file_upload_error": ("file chooser", "file input"),
        "approval_required": ("requires approval",),
        "timeout": ("timeout", "timed out"),
    }

    return next(
        (
            category
            for category, phrases in patterns.items()
            if any(phrase in message for phrase in phrases)
        ),
        "unknown_error",
    )


# ---------------------------------------------------------------------------
# Per-job execution
# ---------------------------------------------------------------------------

def run_job(
    job: dict,
    port: int,
    worker_id: int = 0,
    model: str = "sonnet",
    dry_run: bool = False,
    save_page: bool = False,
    log_dir: Path | None = None,
    agent: str | None = None,
    telemetry_attempt_id: int | None = None,
) -> tuple[str, int]:
    """Spawn an agent session for one job application.

    Returns:
        Tuple of (status_string, duration_ms).
    """
    resume_path = job.get("tailored_resume_path")
    txt_path = Path(resume_path).with_suffix(".txt") if resume_path else None
    resume_text = ""

    if txt_path and txt_path.exists():
        resume_text = txt_path.read_text(encoding="utf-8")

    worker_dir = reset_worker_dir(worker_id)
    profile = config.load_profile()

    agent_prompt = prompt_mod.build_prompt(
        job=job,
        tailored_resume=resume_text,
        worker_dir=worker_dir,
        save_page=save_page,
        dry_run=dry_run,
        profile=profile,
    )

    backend = get_agent_backend(agent, model=model)
    from applypilot.integrations.recruitment_mail import build_mail_context
    mail_context = build_mail_context(job)

    mcp_config_path = config.APP_DIR / f".mcp-apply-{worker_id}.json"

    if backend.name == "claude":
        mcp_config_path.write_text(
            json.dumps(_make_mcp_config(port, mail_context)),
            encoding="utf-8",
        )

    env = os.environ.copy()
    env.pop("CLAUDECODE", None)
    env.pop("CLAUDE_CODE_ENTRYPOINT", None)

    cmd, last_message_path = _build_agent_command(
        backend.name,
        backend.binary,
        backend.model,
        port,
        worker_id,
        worker_dir,
        mail_context,
    )

    update_state(
        worker_id,
        status="applying",
        job_title=job["title"],
        company=job.get("site", ""),
        score=job.get("fit_score", 0),
        start_time=time.time(),
        actions=0,
        last_action="starting",
    )

    add_event(
        f"[W{worker_id}] Starting: "
        f"{job['title'][:40]} @ {job.get('site', '')}"
    )

    log_dir = log_dir or config.LOG_DIR
    log_dir.mkdir(parents=True, exist_ok=True)

    worker_log = log_dir / f"worker-{worker_id}.log"
    ts_header = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_header = (
        f"\n{'=' * 60}\n"
        f"[{ts_header}] {job['title']} @ {job.get('site', '')}\n"
        f"URL: {job.get('application_url') or job['url']}\n"
        f"Score: {job.get('fit_score', 'N/A')}/10\n"
        f"{'=' * 60}\n"
    )

    start = time.monotonic()
    submission_possible = False
    prompt_dispatched = False
    local_quota = False
    proc = None
    watchdog = None
    timed_out = threading.Event()
    tool_calls = 0
    normal_exit = False

    try:
        if _quota_exhausted.is_set():
            return "usage_exhausted", 0

        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            cwd=str(worker_dir),
            start_new_session=platform.system() != "Windows",
        )

        with _claude_lock:
            if _quota_exhausted.is_set():
                return "usage_exhausted", 0

            _claude_procs[worker_id] = proc

        def expire(process):
            if process.poll() is None:
                timed_out.set()
                _kill_process_tree(process.pid)

        watchdog = threading.Timer(
            config.DEFAULTS["apply_timeout"],
            expire,
            args=(proc,),
        )
        watchdog.daemon = True
        watchdog.start()

        prompt_dispatched = True

        try:
            proc.stdin.write(agent_prompt)
            proc.stdin.close()
        except BrokenPipeError:
            # A backend can exit before reading stdin. Still consume its
            # diagnostic stream to distinguish quota exhaustion from errors.
            pass

        text_parts: list[str] = []
        final_message = ""
        simplify_call_ids: set[str] = set()

        with worker_log.open("a", encoding="utf-8", buffering=1) as lf:
            lf.write(log_header)

            for line in proc.stdout:
                line = line.strip()

                if not line:
                    continue

                try:
                    msg = json.loads(line)
                    msg_type = msg.get("type")

                    if (
                        backend.name == "codex"
                        and msg_type in {"item.started", "item.completed"}
                    ):
                        item = msg.get("item", {})

                        if item.get("type") == "mcp_tool_call":
                            submission_possible |= may_have_submitted(
                                item.get("server", ""), item.get("tool", ""),
                            )

                        elif item.get("type") == "command_execution":
                            submission_possible = True

                    if is_usage_exhausted(backend.name, msg):
                        telemetry.record_usage_report(
                            telemetry_attempt_id, backend.name, msg.get("usage"),
                            cost_usd=msg.get("total_cost_usd"),
                        )

                        if isinstance(msg.get("usage"), dict):
                            record_usage(
                                worker_id, normalize_usage(
                                    backend.name, msg["usage"],
                                ),
                                msg.get("total_cost_usd") or 0.0,
                            )

                        local_quota = True
                        _stop_for_quota(worker_id)
                        lf.write("Token allowance exhausted.\n")
                        break

                    if backend.name == "claude" and msg_type == "assistant":
                        for block in msg.get("message", {}).get("content", []):
                            bt = block.get("type")

                            if bt == "text":
                                text_parts.append(block["text"])
                                lf.write(block["text"] + "\n")

                            elif bt == "tool_use":
                                raw_name = block.get("name", "")
                                tool_calls += int(raw_name.startswith("mcp__"))

                                if raw_name == "mcp__simplify__autofill":
                                    simplify_call_ids.add(block.get("id", ""))

                                else:
                                    submission_possible |= (
                                        may_have_submitted(
                                            "playwright",
                                            raw_name.removeprefix("mcp__playwright__"),
                                        )
                                        if raw_name.startswith("mcp__playwright__") else True
                                    )

                                name = (
                                    block.get("name", "")
                                    .replace("mcp__playwright__", "")
                                    .replace("mcp__gmail__", "gmail:")
                                    .replace("mcp__simplify__", "simplify:")
                                )

                                inp = block.get("input", {})

                                if "url" in inp:
                                    desc = f"{name} {inp['url'][:60]}"

                                elif "ref" in inp:
                                    desc = (
                                        f"{name} "
                                        f"{inp.get('element', inp.get('text', ''))}"
                                    )[:50]

                                elif "fields" in inp:
                                    desc = f"{name} ({len(inp['fields'])} fields)"

                                elif "paths" in inp:
                                    desc = f"{name} upload"

                                else:
                                    desc = name

                                lf.write(f"  >> {desc}\n")

                                ws = get_state(worker_id)
                                cur_actions = ws.actions if ws else 0

                                update_state(
                                    worker_id,
                                    actions=cur_actions + 1,
                                    last_action=desc,
                                )

                    elif backend.name == "claude" and msg_type == "user":
                        for block in msg.get("message", {}).get("content", []):
                            if block.get("type") != "tool_result":
                                continue

                            call_id = block.get("tool_use_id", "")

                            if call_id in simplify_call_ids:
                                simplify_call_ids.discard(call_id)
                                outcome = (
                                    "SIMPLIFY:FAILED - tool_error"
                                    if block.get("is_error")
                                    else format_simplify_outcome(block.get("content"))
                                )
                                lf.write(outcome + "\n")

                    elif (
                        backend.name == "codex"
                        and msg_type == "item.completed"
                    ):
                        item = msg.get("item", {})
                        item_type = item.get("type")

                        if item_type == "agent_message":
                            text = item.get("text", "")

                            if text:
                                text_parts.append(text)
                                lf.write(text + "\n")

                        elif item_type == "mcp_tool_call":
                            tool_calls += 1

                            server = item.get("server", "unknown")
                            tool = item.get("tool", "unknown")
                            status = item.get("status", "unknown")

                            desc = f"{server}/{tool}: {status}"

                            if status == "failed":
                                desc += f" [{_classify_mcp_error(item)}]"

                            lf.write(f"  >> {desc}\n")

                            if server == "simplify" and tool == "autofill":
                                outcome = (
                                    "SIMPLIFY:FAILED - tool_error"
                                    if status == "failed"
                                    else format_simplify_outcome(item.get("result"))
                                )
                                lf.write(outcome + "\n")

                            lf.flush()

                            ws = get_state(worker_id)

                            update_state(
                                worker_id,
                                actions=(ws.actions if ws else 0) + 1,
                                last_action=desc,
                            )

                            if (
                                not _quota_exhausted.is_set()
                                and (
                                    tool_calls
                                    >= config.DEFAULTS["max_tool_calls"]
                                )
                            ):
                                add_event(
                                    f"[W{worker_id}] Tool-call limit reached"
                                )
                                lf.write(
                                    f"Tool-call limit reached: {tool_calls}\n"
                                )
                                record_agent_reflection(
                                    "",
                                    "needs_review:tool_call_limit",
                                    dry_run=dry_run,
                                )

                                return (
                                    "needs_review:tool_call_limit",
                                    int((time.monotonic() - start) * 1000),
                                )

                    elif (
                        backend.name == "codex"
                        and msg_type == "turn.completed"
                    ):
                        telemetry.record_usage_report(
                            telemetry_attempt_id, backend.name, msg.get("usage"),
                            terminal=True,
                        )

                        if isinstance(msg.get("usage"), dict):
                            usage = normalize_usage("codex", msg["usage"])
                            record_usage(worker_id, usage)
                            lf.write(f"Usage: {usage.input_tokens:,} input, {usage.cached_input_tokens:,} cached, {usage.output_tokens:,} output\n")

                    elif backend.name == "claude" and msg_type == "result":
                        telemetry.record_usage_report(
                            telemetry_attempt_id, backend.name, msg.get("usage"),
                            cost_usd=msg.get("total_cost_usd"),
                            terminal=not msg.get("is_error"),
                        )

                        if (
                            isinstance(msg.get("usage"), dict)
                            or msg.get("total_cost_usd")
                        ):
                            usage = normalize_usage(
                                "claude",
                                msg.get("usage") or {},
                            )
                            record_usage(
                                worker_id, usage,
                                msg.get("total_cost_usd") or 0.0,
                            )
                            lf.write(f"Usage: {usage.input_tokens:,} input, {usage.cached_input_tokens:,} cached, {usage.output_tokens:,} output\n")
                        final_message = msg.get("result") or ""
                        text_parts.append(final_message)

                except json.JSONDecodeError:
                    lf.write(line + "\n")

                    if is_usage_exhausted_line(line):
                        local_quota = True
                        _stop_for_quota(worker_id)
                        break

                    text_parts.append(line)

        if not _quota_exhausted.is_set():
            proc.wait(
                timeout=max(
                    0,
                    config.DEFAULTS["apply_timeout"] - (time.monotonic() - start),
                )
            )

        watchdog.cancel()
        watchdog.join()

        if timed_out.is_set() and not _quota_exhausted.is_set():
            raise subprocess.TimeoutExpired(
                cmd,
                config.DEFAULTS["apply_timeout"],
            )

        returncode = proc.poll()
        normal_exit = (
            returncode == 0
            and not _quota_exhausted.is_set()
            and not timed_out.is_set()
        )

        if returncode is not None:
            proc = None

        if returncode and returncode < 0 and not _quota_exhausted.is_set():
            record_agent_reflection("", "skipped", dry_run=dry_run)

            return "skipped", int((time.monotonic() - start) * 1000)

        if last_message_path and last_message_path.exists():
            last_message = last_message_path.read_text(
                encoding="utf-8"
            ).strip()
            final_message = last_message

            if last_message and not any(
                part.strip() == last_message for part in text_parts
            ):
                text_parts.append(last_message)

                with worker_log.open("a", encoding="utf-8") as lf:
                    lf.write(last_message + "\n")

        output = "\n".join(text_parts)

        elapsed = int(time.monotonic() - start)
        duration_ms = int((time.monotonic() - start) * 1000)

        matches = re.findall(
            r"(?m)^RESULT:"
            r"(APPLIED|DRY_RUN|FAILED|EXPIRED|CAPTCHA|LOGIN_ISSUE|"
            r"NEEDS_REVIEW|EXCLUDED|HUMAN_REQUIRED)"
            r"(?::([a-z][a-z0-9_]*))?[ \t]*$",
            output,
        )

        if matches:
            status, reason = matches[-1]
            status = status.lower()
            reason = re.sub(r'[*`"]+$', "", reason.strip()).strip()

            add_event(
                f"[W{worker_id}] {status.upper()} ({elapsed}s): "
                f"{reason or job['title'][:30]}"
            )

            update_state(
                worker_id,
                status=status,
                last_action=reason or status,
            )

            result = f"{status}:{reason}" if reason else status
            record_agent_reflection(
                final_message, result,
                dry_run=dry_run,
                profile=profile,
            )

            return result, duration_ms

        if _quota_exhausted.is_set():
            uncertain = (
                submission_possible
                or (prompt_dispatched and not local_quota)
            )
            result = (
                "usage_exhausted:submission_uncertain"
                if uncertain
                else "usage_exhausted"
            )

            return result, duration_ms

        update_state(
            worker_id,
            status="failed",
            last_action=f"no result ({elapsed}s)",
        )
        record_agent_reflection(
            final_message,
            "failed:no_result_line",
            dry_run=dry_run,
            profile=profile,
        )

        return "failed:no_result_line", duration_ms

    except Exception as e:
        duration_ms = int((time.monotonic() - start) * 1000)

        if _quota_exhausted.is_set():
            uncertain = (
                submission_possible
                or (prompt_dispatched and not local_quota)
            )
            result = (
                "usage_exhausted:submission_uncertain"
                if uncertain
                else "usage_exhausted"
            )

            return result, duration_ms

        if timed_out.is_set() or isinstance(e, subprocess.TimeoutExpired):
            add_event(f"[W{worker_id}] Execution timeout")

            update_state(
                worker_id,
                status="needs_review",
                last_action="execution_timeout",
            )
            record_agent_reflection(
                "",
                "needs_review:execution_timeout",
                dry_run=dry_run,
            )

            return "needs_review:execution_timeout", duration_ms

        add_event(f"[W{worker_id}] ERROR: {str(e)[:40]}")

        update_state(
            worker_id,
            status="needs_review",
            last_action=f"ERROR: {str(e)[:25]}",
        )
        record_agent_reflection(
            "",
            "needs_review:execution_error",
            dry_run=dry_run,
        )

        return "needs_review:execution_error", duration_ms

    finally:
        telemetry.finish_execution(
            telemetry_attempt_id, tool_calls,
            normal_exit=normal_exit,
        )

        if watchdog is not None:
            watchdog.cancel()

            if watchdog.ident is not None:
                watchdog.join()

        with _claude_lock:
            _claude_procs.pop(worker_id, None)

        if proc is not None:
            if proc.poll() is None:
                _kill_process_tree(proc.pid)

            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                logger.warning(
                    "Agent process %s did not terminate",
                    proc.pid,
                )

        if last_message_path is not None:
            try:
                last_message_path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove %s", last_message_path)

        if save_page:
            try:
                archive_review(worker_dir, worker_id, job)
            except OSError:
                logger.exception("Could not archive application review")


# ---------------------------------------------------------------------------
# Permanent failure classification
# ---------------------------------------------------------------------------

REVIEW_REASONS = {
    "login_issue",
    "account_required",
    "sso_required",
    "site_blocked",
    "missing_screening_answer",
    "consent_required",
    "submission_uncertain",
    "timeout",
    "no_result_line",
    "missing_referral_source",
    "authentication_or_account_access",
    "ambiguous_location",
    "gmail_unavailable",
    "gmail_auth_required",
    "ambiguous_verification",
    "email_delivery_timeout",
}

HUMAN_REASONS = {
    "captcha",
    "recaptcha",
    "email_verification",
    "mobile_verification",
    "sms_verification",
    "mfa_required",
    "identity_verification",
    "unsafe_verification",
    "unsafe_permissions",
}

EXCLUSION_REASONS = {
    "expired",
    "not_eligible_location",
    "not_eligible_salary",
    "already_applied",
    "not_eligible_work_auth",
    "not_a_job_application",
    "not_eligible_employment_type",
    "not_eligible_work_schedule",
}

REVIEW_PREFIXES = (
    "site_blocked",
    "cloudflare",
    "blocked_by",
)


def classify_result(result: str) -> tuple[str, str]:
    status, _, reason = result.partition(":")
    reason = reason or status

    if status == "human_required" or reason in HUMAN_REASONS:
        return "human_required", reason

    if reason in EXCLUSION_REASONS:
        return "excluded", reason

    if status in {"needs_review", "excluded"}:
        return status, reason

    if reason in REVIEW_REASONS or reason.startswith(REVIEW_PREFIXES):
        return "needs_review", reason

    return "failed", reason

# ---------------------------------------------------------------------------
# Worker loop
# ---------------------------------------------------------------------------

def worker_loop(
    worker_id: int = 0,
    limit: int | None = None,
    target_url: str | None = None,
    min_score: int = 7,
    headless: bool = False,
    model: str = "sonnet",
    dry_run: bool = False,
    save_page: bool = False,
    log_dir: Path | None = None,
    agent: str | None = None,
    continuous: bool = False,
    telemetry_run_id: str | None = None,
) -> tuple[int, int]:
    """Run jobs sequentially until limit is reached or queue is empty.

    Args:
        worker_id: Numeric worker identifier.
        limit: Max jobs to process (0 = continuous).
        target_url: Apply to a specific URL.
        min_score: Minimum fit_score threshold.
        headless: Run Chrome headless.
        model: Agent model name.
        dry_run: Don't click Submit.
        limit: Maximum application attempts. None means unlimited.
        continuous: Whether to continue polling when the queue is empty.

    Returns:
        Tuple of (applied_count, failed_count).
    """
    applied = 0
    failed = 0
    jobs_done = 0
    empty_polls = 0
    port = BASE_CDP_PORT + worker_id

    while not _stop_event.is_set():
        if limit is not None and jobs_done >= limit:
            break

        update_state(
            worker_id,
            status="idle",
            job_title="",
            company="",
            last_action="waiting for job",
            actions=0,
        )

        job = acquire_job(
            target_url=target_url,
            min_score=min_score,
            worker_id=worker_id,
            dry_run=dry_run,
        )

        if not job:
            if not continuous:
                add_event(f"[W{worker_id}] Queue empty")
                update_state(
                    worker_id,
                    status="done",
                    last_action="queue empty",
                )
                break
            empty_polls += 1
            update_state(
                worker_id,
                status="idle",
                last_action=f"polling ({empty_polls})",
            )

            if empty_polls == 1:
                add_event(f"[W{worker_id}] Queue empty, polling every {POLL_INTERVAL}s...")

            # Use Event.wait for interruptible sleep
            if _stop_event.wait(timeout=POLL_INTERVAL):
                break  # Stop was requested during wait
            continue

        empty_polls = 0

        if _quota_exhausted.is_set():
            release_quota_job(job)
            break

        attempt_start = time.monotonic()
        attempt_id = telemetry.start_attempt(
            telemetry_run_id, worker_id, job,
        )
        result = "interrupted"
        chrome_proc = None

        try:
            add_event(f"[W{worker_id}] Launching Chrome...")
            chrome_proc = launch_chrome(
                worker_id,
                port=port,
                headless=headless,
                log_dir=log_dir,
            )

            result, duration_ms = run_job(
                job,
                port=port,
                worker_id=worker_id,
                model=model,
                dry_run=dry_run,
                save_page=save_page,
                agent=agent,
                log_dir=log_dir,
                telemetry_attempt_id=attempt_id,
            )

            # check if llm correctly categorized dry run applicationss
            if dry_run and result == "applied":
                result = "needs_review:submission_uncertain"

            elif not dry_run and result == "dry_run":
                result = "needs_review:invalid_result"

            if result.startswith("usage_exhausted"):
                uncertain = result.endswith(":submission_uncertain")
                release_quota_job(job, submission_uncertain=uncertain)

                if uncertain:
                    record_application_result(
                        worker_id, job["url"],
                        status="needs_review",
                    )
                    add_event(f"[W{worker_id}] Submission uncertain — review required")

                break

            if result == "skipped":
                release_lock(job["url"])
                add_event(f"[W{worker_id}] Skipped: {job['title'][:30]}")
                continue

            elif result == "dry_run":
                mark_result(
                    job["url"],
                    "dry_run",
                    duration_ms=duration_ms,
                )

                status = "dry_run"

                update_state(
                    worker_id,
                    status=status,
                    jobs_done=jobs_done + 1,
                )

            elif result == "applied":
                mark_result(job["url"], "applied", duration_ms=duration_ms)
                applied += 1
                status = "applied"

                update_state(
                    worker_id,
                    jobs_applied=applied,
                    jobs_done=jobs_done + 1,
                )

            else:
                status, reason = classify_result(result)

                mark_result(
                    job["url"], status, reason,
                    duration_ms=duration_ms,
                )

                if status in {"failed", "needs_review"}:
                    failed += 1

                update_state(
                    worker_id,
                    status=status,
                    last_action=reason,
                    jobs_failed=failed,
                    jobs_done=jobs_done + 1,
                )

            record_application_result(
                worker_id,
                job["url"],
                status=status,
            )

        except KeyboardInterrupt:
            release_lock(job["url"])

            if _stop_event.is_set():
                break
            add_event(f"[W{worker_id}] Job skipped (Ctrl+C)")
            continue

        except ChromeStartupError as e:
            result = "failed:browser_startup_error"

            if _quota_exhausted.is_set():
                result = "usage_exhausted"
                release_quota_job(job)
                break

            release_lock(job["url"])

            logger.exception("Worker %d browser startup failed", worker_id)

            add_event(f"[W{worker_id}] Browser startup failed")

            update_state(
                worker_id,
                status="failed",
                last_action="browser startup failed",
            )

            return applied, failed

        except Exception as e:
            if result == "interrupted":
                result = "failed:launcher_error"

            logger.exception("Worker %d launcher error", worker_id)
            add_event(f"[W{worker_id}] Launcher error: {str(e)[:40]}")
            release_lock(job["url"])
            failed += 1
            update_state(worker_id, jobs_failed=failed)

            record_application_result(
                worker_id,
                job["url"],
                status="failed",
            )

        finally:
            status, _, reason = result.partition(":")

            if status not in {
                "applied", "dry_run", "skipped", "interrupted",
                "usage_exhausted",
            }:
                status, reason = classify_result(result)

            telemetry.finish_attempt(
                attempt_id, status, reason or None,
                int((time.monotonic() - attempt_start) * 1000),
            )

            if chrome_proc:
                cleanup_worker(worker_id, chrome_proc)

        jobs_done += 1

        if target_url:
            break

    update_state(
        worker_id,
        status="done",
        last_action=(
            "token exhausted"
            if _quota_exhausted.is_set()
            else "finished"
        ),
    )

    return applied, failed


# ---------------------------------------------------------------------------
# save filled application page for review
# ---------------------------------------------------------------------------

def archive_review(
    worker_dir: Path,
    worker_id: int,
    job: dict,
) -> None:
    source = next(worker_dir.rglob("review.png"), None)

    if source is None:
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    title = re.sub(r"[^\w-]+", "_", job["title"])[:60]
    company = re.sub(r"[^\w-]+", "_", job.get("site") or "unknown")[:40]
    filename = f"{timestamp}_w{worker_id}_{company}_{title}.png"

    config.REVIEW_DIR.mkdir(parents=True, exist_ok=True)

    destination = config.REVIEW_DIR / filename
    shutil.move(source, destination)
    logger.info("Review saved: %s", destination)


# ---------------------------------------------------------------------------
# Main entry point (called from cli.py)
# ---------------------------------------------------------------------------

def main(limit: int | None = None, target_url: str | None = None,
         min_score: int = 7, headless: bool = False, model: str = "sonnet",
         dry_run: bool = False, continuous: bool = False,
         poll_interval: int = 60, workers: int = 1,
         save_page: bool = False,
         agent: str | None = None) -> None:
    """Launch the apply pipeline.

    Args:
        limit: Max jobs to apply to (0 or with continuous=True means run forever).
        target_url: Apply to a specific URL.
        min_score: Minimum fit_score threshold.
        headless: Run Chrome in headless mode.
        model: Agent model name.
        dry_run: Don't click Submit.
        continuous: Run forever, polling for new jobs.
        poll_interval: Seconds between DB polls when queue is empty.
        workers: Number of parallel workers (default 1).
        agent: Agent backend override.
        limit: Maximum application attempts. None means unlimited.
        continuous: Whether to continue polling when the queue is empty.
    """
    global POLL_INTERVAL
    POLL_INTERVAL = poll_interval
    _stop_event.clear()
    _quota_exhausted.clear()

    config.ensure_dirs()

    run_log_dir = config.LOG_DIR / datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )
    run_log_dir.mkdir(parents=True, exist_ok=False)

    console = get_console()

    mode_label = "continuous" if continuous else "batch"

    if limit is not None:
        if limit < 1:
            raise ValueError("limit must be positive")
        workers = min(workers, limit)

    reset_dashboard(model=model)

    # Initialize dashboard for all workers
    for i in range(workers):
        init_worker(i)

    worker_label = f"{workers} worker{'s' if workers > 1 else ''}"
    console.print(f"Launching apply pipeline ({mode_label}, {worker_label}, poll every {POLL_INTERVAL}s)...")
    console.print(f"Logs: {run_log_dir}")
    console.print("[dim]Ctrl+C = skip current job(s) | Ctrl+C x2 = stop[/dim]")

    # Double Ctrl+C handler
    _ctrl_c_count = 0

    def _sigint_handler(sig, frame):
        nonlocal _ctrl_c_count
        _ctrl_c_count += 1

        if _ctrl_c_count == 1:
            console.print("\n[yellow]Skipping current job(s)... (Ctrl+C again to STOP)[/yellow]")
            # Kill all active Claude processes to skip current jobs
            with _claude_lock:
                for wid, cproc in list(_claude_procs.items()):
                    if cproc.poll() is None:
                        _kill_process_tree(cproc.pid)

        else:
            console.print("\n[red bold]STOPPING[/red bold]")
            _stop_event.set()
            with _claude_lock:
                for wid, cproc in list(_claude_procs.items()):
                    if cproc.poll() is None:
                        _kill_process_tree(cproc.pid)
            kill_all_chrome()
            raise KeyboardInterrupt

    signal.signal(signal.SIGINT, _sigint_handler)

    run_id = telemetry.start_run(
        run_log_dir.name,
        agent=agent,
        model=model,
        workers=workers,
        dry_run=dry_run,
    )

    try:
        with Live(
            get_renderable=lambda: render_full(dry_run=dry_run),
            console=console,
            refresh_per_second=2,
            screen=False,
        ) as live:
            if workers == 1:
                # Single worker — run directly in main thread
                total_applied, total_failed = worker_loop(
                    worker_id=0,
                    limit=limit,
                    continuous=continuous,
                    target_url=target_url,
                    min_score=min_score,
                    headless=headless,
                    model=model,
                    dry_run=dry_run,
                    save_page=save_page,
                    log_dir=run_log_dir,
                    agent=agent,
                    telemetry_run_id=run_id,
                )

            else:
                # Multi-worker — distribute limit across workers
                if limit is None:
                    limits = [None] * workers

                else:
                    base, extra = divmod(limit, workers)
                    limits = [
                        base + (i < extra)
                        for i in range(workers)
                    ]

                with ThreadPoolExecutor(
                    max_workers=workers,
                    thread_name_prefix="apply-worker",
                ) as executor:
                    futures = {
                        executor.submit(
                            worker_loop,
                            worker_id=i,
                            limit=limits[i],
                            target_url=target_url,
                            min_score=min_score,
                            headless=headless,
                            model=model,
                            continuous=continuous,
                            dry_run=dry_run,
                            save_page=save_page,
                            log_dir=run_log_dir,
                            agent=agent,
                            telemetry_run_id=run_id,
                        ): i
                        for i in range(workers)
                    }

                    results: list[tuple[int, int]] = []

                    for future in as_completed(futures):
                        wid = futures[future]
                        try:
                            results.append(future.result())
                        except Exception:
                            logger.exception("Worker %d crashed", wid)
                            results.append((0, 0))

                total_applied = sum(r[0] for r in results)
                total_failed = sum(r[1] for r in results)

            live.refresh()

        totals = get_totals()
        cost = f" (${totals['cost']:.3f})" if totals["cost"] else ""
        console.print(f"\n[bold]Done: {total_applied} applied, {total_failed} failed{cost}[/bold]")
        console.print(f"Logs: {run_log_dir}")

        if _quota_exhausted.is_set():
            console.print("[bold red]TOKEN EXHAUSTED — application pipeline stopped.[/bold red]")
            raise SystemExit(75)

    except KeyboardInterrupt:
        pass
    finally:
        _stop_event.set()
        telemetry.finish_run(run_id)
        kill_all_chrome()
