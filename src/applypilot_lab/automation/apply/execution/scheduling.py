"""Scheduling."""

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from applypilot_lab.runtime import config
from applypilot_lab.vacancies.storage.connection import get_connection


def _load_blocked():
    from applypilot_lab.runtime.config import load_blocked_sites

    return load_blocked_sites()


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
        from applypilot_lab.vacancies.canonical import resolve_target
        from applypilot_lab.vacancies.exclusions import prepare_work_queue
        from applypilot_lab.vacancies.identity import register_application_guard
        prepare_work_queue(conn)
        register_application_guard(conn)
        from applypilot_lab.automation.integrations.recruitment_mail import (
            register_employer_guard,
        )
        register_employer_guard(
            conn,
            enabled=(
                os.getenv("APPLYPILOT_GMAIL_ENABLED", "false").lower()
                == "true"
            ),
        )

        register_ats_guard(conn)

        if target_url:
            target = resolve_target(conn, target_url)

            if not target:
                conn.rollback()

                return None

            row = conn.execute("""
                SELECT url, title, site, employer, application_url, tailored_resume_path,
                       fit_score, location, full_description, cover_letter_path,
                       apply_status, last_attempted_at
                FROM eligible_jobs_work_queue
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
                SELECT url, title, site, employer, application_url, tailored_resume_path,
                       fit_score, location, full_description, cover_letter_path,
                       apply_status, last_attempted_at
                FROM eligible_jobs_work_queue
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


def release_quota_job(
    job: dict,
    *,
    submission_uncertain: bool = False,
) -> None:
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


_ATS_DOMAINS = {
    "greenhouse": ("greenhouse.io", "greenhouse.com"),
    "lever": ("lever.co",),
    "ashby": ("ashbyhq.com",),
    "workday": ("myworkdayjobs.com", "myworkday.com"),
    "icims": ("icims.com",),
    "smartrecruiters": ("smartrecruiters.com",),
    "taleo": ("taleo.net",),
    "successfactors": ("successfactors.com", "successfactors.eu"),
    "workable": ("workable.com",),
}


def ats_provider(
    url: str | None,
    application_url: str | None = None,
) -> str:
    """Group by actual application destination, not discovery source."""

    try:
        parsed = urlsplit(application_url or url or "")
        host = (parsed.hostname or "").casefold().rstrip(".")

    except ValueError:
        return "unknown"

    if parsed.scheme not in ("http", "https"):
        return "unknown"

    for provider, domains in _ATS_DOMAINS.items():
        if any(
            host == domain or host.endswith("." + domain)
            for domain in domains
        ):
            return provider

    # Unknown destinations share a conservative capacity of one.
    return "unknown"


def register_ats_guard(conn: sqlite3.Connection) -> None:
    """Register the provider claim predicate under BEGIN IMMEDIATE.

    All callers must claim their selected job in the same transaction.
    """
    active = {
        ats_provider(url, application_url)
        for url, application_url in conn.execute(
            "SELECT url, application_url FROM jobs WHERE apply_status = 'in_progress'"
        )
    }

    def available(
        url: str | None,
        application_url: str | None,
    ) -> bool:
        return ats_provider(url, application_url) not in active

    conn.create_function(
        "available_ats_candidate",
        2, available,
        deterministic=True,
    )
