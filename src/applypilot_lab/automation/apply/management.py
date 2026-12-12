"""Management."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from applypilot_lab.automation.ai.agents.mcp import _make_mcp_config
from applypilot_lab.automation.apply.execution.scheduling import (
    acquire_job,
    release_quota_job,
)
from applypilot_lab.automation.apply.prompt import builder as prompt_mod
from applypilot_lab.runtime import config
from applypilot_lab.runtime.infrastructure.browser import BASE_CDP_PORT
from applypilot_lab.runtime.infrastructure.security import (
    known_secrets,
    private_write_text,
    redact_secrets,
)
from applypilot_lab.vacancies.storage.connection import get_connection


def gen_prompt(
    target_url: str,
    min_score: int = 7,
    model: str = "sonnet",
    worker_id: int = 0,
    agent: str | None = None,
    dry_run: bool = False,
) -> Path | None:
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

    try:
        resume_path = job.get("tailored_resume_path")
        txt_path = (
            Path(resume_path).with_suffix(".txt")
            if resume_path
            else None
        )
        resume_text = (
            txt_path.read_text(encoding="utf-8")
            if txt_path and txt_path.exists()
            else ""
        )
        profile = config.load_profile()
        diagnostic_profile = {
            **profile,
            "portal_credentials": {
                **profile.get("portal_credentials", {}),
                "password": "",
            },
        }
        prompt = prompt_mod.build_prompt(
            job=job,
            tailored_resume=resume_text,
            profile=diagnostic_profile,
            dry_run=dry_run,
        )
        prompt = redact_secrets(prompt, known_secrets(profile))

    finally:
        # Restore the previous claim state; a diagnostic is not an attempt.
        release_quota_job(job)

    config.ensure_dirs()
    site_slug = re.sub(r"[^\w-]+", "_", job.get("site") or "unknown")[:20]
    title_slug = re.sub(r"[^\w-]+", "_", job["title"])[:30]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    prompt_file = (
        config.LOG_DIR
        / f"prompt_{stamp}_{site_slug}_{title_slug}.txt"
    )
    private_write_text(prompt_file, prompt)

    port = BASE_CDP_PORT + worker_id
    mcp_path = config.APP_DIR / f".mcp-apply-{worker_id}.json"
    private_write_text(mcp_path, json.dumps(_make_mcp_config(port)))

    return prompt_file


def mark_job(
    url: str,
    status: str,
    reason: str | None = None,
) -> None:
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
