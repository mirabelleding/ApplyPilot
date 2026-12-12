"""Repository."""

import sqlite3
from datetime import datetime, timezone

from applypilot_lab.runtime.config import TAILOR_RESUME
from applypilot_lab.vacancies.exclusions import (
    EmployerExclusions,
    employer_name,
    remember_employer,
)
from applypilot_lab.vacancies.storage.connection import get_connection


def get_stats(
    conn: sqlite3.Connection | None = None,
    *,
    min_score: int = 7,
) -> dict:
    """Return job counts by pipeline stage.

    Provides a snapshot of how many jobs are at each stage, useful for
    dashboard display and pipeline progress tracking.

    Args:
        conn: Database connection. Uses get_connection() if None.
        min_score: Minimum fit score for ready-to-apply and pending-tailoring counts.

    Returns:
        Dictionary with keys:
            total, by_site, pending_detail, with_description,
            scored, unscored, tailored, untailored_eligible,
            with_cover_letter, applied, score_distribution, application_counts,
            ready_to_apply
    """

    if conn is None:
        conn = get_connection()

    from applypilot_lab.vacancies.exclusions import prepare_work_queue
    prepare_work_queue(conn)
    stats: dict = {}

    # Source rows are retained for historical reporting.
    stats["total"] = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    stats["canonical_total"] = conn.execute(
        "SELECT COUNT(*) FROM canonical_vacancies",
    ).fetchone()[0]
    stats["duplicate_records"] = conn.execute(
        "SELECT COALESCE(SUM(alias_count - 1),0) FROM canonical_vacancies",
    ).fetchone()[0]
    stats["active_vacancies"] = conn.execute(
        "SELECT COUNT(*) FROM canonical_vacancies WHERE is_active=1",
    ).fetchone()[0]
    stats["excluded_by_employer"] = stats["active_vacancies"] - conn.execute(
        "SELECT COUNT(*) FROM eligible_jobs_work_queue"
    ).fetchone()[0]

    # By site breakdown
    rows = conn.execute(
        "SELECT site, COUNT(*) as cnt FROM jobs GROUP BY site ORDER BY cnt DESC"
    ).fetchall()
    stats["by_site"] = [(row[0], row[1]) for row in rows]

    # Enrichment stage
    stats["pending_detail"] = conn.execute(
        "SELECT COUNT(*) FROM eligible_jobs_work_queue WHERE detail_scraped_at IS NULL"
    ).fetchone()[0]

    stats["with_description"] = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE full_description IS NOT NULL"
    ).fetchone()[0]

    stats["detail_errors"] = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE detail_error IS NOT NULL"
    ).fetchone()[0]

    # Scoring stage
    stats["scored"] = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE fit_score IS NOT NULL"
    ).fetchone()[0]

    stats["unscored"] = conn.execute(
        "SELECT COUNT(*) FROM eligible_jobs_work_queue "
        "WHERE full_description IS NOT NULL AND fit_score IS NULL"
    ).fetchone()[0]

    # Score distributions
    dist_rows = conn.execute("""
        SELECT
            fit_score,
            COUNT(*) AS total,
            COUNT(applied_at) AS applied
        FROM jobs
        WHERE fit_score IS NOT NULL
        GROUP BY fit_score
        ORDER BY fit_score DESC
    """).fetchall()

    stats["score_distribution"] = [
        (score, total) for score, total, _ in dist_rows
    ]

    stats["applied_score_distribution"] = [
        (score, applied) for score, _, applied in dist_rows
    ]

    # Tailoring stage
    stats["tailored"] = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE tailored_resume_path IS NOT NULL"
    ).fetchone()[0]

    stats["untailored_eligible"] = conn.execute(
        "SELECT COUNT(*) FROM eligible_jobs_work_queue "
        "WHERE fit_score >= ? AND full_description IS NOT NULL "
        "AND tailored_resume_path IS NULL",
        (min_score,),
    ).fetchone()[0]

    stats["tailor_exhausted"] = conn.execute(
        "SELECT COUNT(*) FROM jobs "
        "WHERE COALESCE(tailor_attempts, 0) >= 5 "
        "AND tailored_resume_path IS NULL"
    ).fetchone()[0]

    # Cover letter stage
    stats["with_cover_letter"] = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE cover_letter_path IS NOT NULL"
    ).fetchone()[0]

    stats["cover_exhausted"] = conn.execute(
        "SELECT COUNT(*) FROM jobs "
        "WHERE COALESCE(cover_attempts, 0) >= 5 "
        "AND (cover_letter_path IS NULL OR cover_letter_path = '')"
    ).fetchone()[0]

    # Application stage
    stats["applied"] = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE applied_at IS NOT NULL"
    ).fetchone()[0]

    application_counts = dict(conn.execute("""
        SELECT apply_status, COUNT(*)
        FROM jobs
        WHERE apply_status IS NOT NULL
        GROUP BY apply_status
        ORDER BY apply_status
    """).fetchall())
    stats["application_counts"] = application_counts

    # Retain existing keys for callers of get_stats().
    for status in (
        "failed", "excluded", "needs_review",
        "human_required", "manual",
    ):
        stats[status] = application_counts.get(status, 0)

    stats["ready_to_apply"] = conn.execute("""
        SELECT COUNT(*)
        FROM eligible_jobs_work_queue
        WHERE apply_status IS NULL
          AND applied_at IS NULL
          AND fit_score >= ?
          AND (NOT ? OR tailored_resume_path IS NOT NULL)
    """, (min_score, TAILOR_RESUME)).fetchone()[0]

    return stats


def store_jobs(
    conn: sqlite3.Connection,
    jobs: list[dict],
    site: str,
    strategy: str,
    search_cfg: dict | None = None,
) -> tuple[int, int]:
    """Store discovered jobs, skipping duplicates by URL.

    Args:
        conn: Database connection.
        jobs: List of job dicts with keys: url, title, salary, description, location.
        site: Source site name (e.g. "RemoteOK", "Dice").
        strategy: Extraction strategy used (e.g. "json_ld", "api_response", "css_selectors").

    Returns:
        Tuple of (new_count, duplicate_count).
    """
    now = datetime.now(timezone.utc).isoformat()
    new = 0
    existing = 0

    exclusions = EmployerExclusions(search_cfg)

    for job in jobs:
        url = job.get("url")

        if not url:
            continue
        employer = employer_name(
            job.get("employer") or job.get("company"),
        )
        remember_employer(conn, url, employer)

        if exclusions.matches(employer):
            continue

        try:
            conn.execute(
                "INSERT INTO jobs (url, title, salary, description, location, site, strategy, discovered_at, employer) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    url,
                    job.get("title"),
                    job.get("salary"),
                    job.get("description"),
                    job.get("location"),
                    site, strategy, now,
                    employer,
                ),
            )
            new += 1

        except sqlite3.IntegrityError:
            existing += 1

    conn.commit()

    return new, existing


def get_jobs_by_stage(conn: sqlite3.Connection | None = None,
                      stage: str = "discovered",
                      min_score: int | None = None,
                      limit: int = 100) -> list[dict]:
    """Fetch jobs filtered by pipeline stage.

    Args:
        conn: Database connection. Uses get_connection() if None.
        stage: One of "discovered", "enriched", "scored", "tailored", "applied".
        min_score: Minimum fit_score filter (only relevant for scored+ stages).
        limit: Maximum number of rows to return.

    Returns:
        List of job dicts.
    """

    if conn is None:
        conn = get_connection()

    conditions = {
        "discovered": "1=1",
        "pending_detail": "detail_scraped_at IS NULL",
        "enriched": "full_description IS NOT NULL",
        "pending_score": "full_description IS NOT NULL AND fit_score IS NULL",
        "scored": "fit_score IS NOT NULL",
        "pending_tailor": (
            "fit_score >= ? AND full_description IS NOT NULL "
            "AND tailored_resume_path IS NULL AND COALESCE(tailor_attempts, 0) < 5"
        ),
        "tailored": "tailored_resume_path IS NOT NULL",
        "pending_apply": (
            "tailored_resume_path IS NOT NULL AND applied_at IS NULL "
            "AND application_url IS NOT NULL"
        ),
        "applied": "applied_at IS NOT NULL",
    }

    where = conditions.get(stage, "1=1")
    table = "jobs"

    if stage.startswith("pending_"):
        from applypilot_lab.vacancies.exclusions import prepare_work_queue
        prepare_work_queue(conn)
        table = "eligible_jobs_work_queue"
    params: list = []

    if "?" in where and min_score is not None:
        params.append(min_score)

    elif "?" in where:
        params.append(7)  # default min_score

    if (
        min_score is not None
        and "fit_score" not in where
        and stage in ("scored", "tailored", "applied")
    ):
        where += " AND fit_score >= ?"
        params.append(min_score)

    query = f"SELECT * FROM {table} WHERE {where} ORDER BY fit_score DESC NULLS LAST, discovered_at DESC"

    if limit > 0:
        query += " LIMIT ?"
        params.append(limit)

    rows = conn.execute(query, params).fetchall()

    # Convert sqlite3.Row objects to dicts
    if rows:
        columns = rows[0].keys()

        return [dict(zip(columns, row)) for row in rows]

    return []
