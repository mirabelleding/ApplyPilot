"""Reconcile complete public ATS board snapshots without removing job history."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from applypilot_lab.vacancies.identity import ats_identity


def timestamp(value):
    """Convert provider timestamps to UTC ISO-8601; never invent missing dates."""

    if value is None or isinstance(value, bool):
        return None

    try:
        if isinstance(value, (int, float)):
            dt = datetime.fromtimestamp(
                value / 1000 if value > 10**11 else value,
                timezone.utc,
            )

        else:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))

        if dt.tzinfo is None:
            return None

        return dt.astimezone(timezone.utc).isoformat()

    except (
        AttributeError, ValueError, OverflowError,
        OSError, TypeError,
    ):
        return None


def fresh_enough(job, hours, now=None):
    if not hours or not job.get("posted_at"):
        return True
    now = now or datetime.now(timezone.utc)

    return (
        datetime.fromisoformat(job["posted_at"])
        >= now - timedelta(hours=hours)
    )


def posting_key(job):
    return (
        ats_identity(job.get("application_url"))
        or ats_identity(job.get("url"))
        or job["url"]
    )


def init_board_health(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS ats_board_health (
        provider TEXT NOT NULL, board TEXT NOT NULL, company TEXT,
        last_checked_at TEXT NOT NULL, last_success_at TEXT,
        status TEXT NOT NULL, consecutive_failures INTEGER NOT NULL DEFAULT 0,
        postings INTEGER, error TEXT, PRIMARY KEY(provider, board)
    )""")


def record_health(
    conn,
    provider,
    board,
    company,
    *,
    postings=None,
    error=None,
    now=None,
):
    now = now or datetime.now(timezone.utc).isoformat()
    success = error is None
    conn.execute("""INSERT INTO ats_board_health
        (provider, board, company, last_checked_at, last_success_at, status,
         consecutive_failures, postings, error)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(provider, board) DO UPDATE SET company=excluded.company,
            last_checked_at=excluded.last_checked_at,
            last_success_at=COALESCE(excluded.last_success_at, ats_board_health.last_success_at),
            status=excluded.status,
            consecutive_failures=CASE WHEN excluded.status='ok' THEN 0 ELSE ats_board_health.consecutive_failures+1 END,
            postings=COALESCE(excluded.postings, ats_board_health.postings), error=excluded.error""",
        (
            provider, board, company,
            now,
            now if success else None,
            "ok" if success else "failed",
            0 if success else 1,
            postings, error,
        ))


def backfill_board(conn, provider, board):
    """Associate legacy ATS rows only when their URL proves board identity."""

    for url, app_url in conn.execute(
        "SELECT url, application_url FROM jobs WHERE strategy=? AND ats_board IS NULL",
        (f"{provider}_api",),
    ):
        key = ats_identity(app_url) or ats_identity(url)

        if not key:
            continue
        parts = key.split(":")

        if provider == "greenhouse":
            matches = (
                len(parts) == 4
                and parts[0] == provider
                and parts[2] == board.casefold()
                and parts[1] == "global"
            )

        else:
            prefix = (
                "lever-eu"
                if provider == "lever" and board.startswith("eu:")
                else provider
            )
            slug = (
                board.removeprefix("eu:")
                if prefix == "lever-eu"
                else board
            )
            matches = (
                len(parts) == 3
                and parts[0] == prefix
                and parts[1] == slug.casefold()
            )

        if matches:
            conn.execute(
                "UPDATE jobs SET ats_provider=?, ats_board=?, ats_job_key=? WHERE url=?",
                (provider, board, key, url),
            )


def reconcile_snapshot(
    conn,
    rows,
    matches,
    company,
    provider,
    board,
    *,
    missing_threshold=2,
    now=None,
):
    """Refresh seen jobs and close only after repeated successful full-board misses.

    rows is the complete unfiltered board; matches is the subset to insert.
    Existing rows are refreshed regardless of today's search criteria.
    """

    if missing_threshold < 1:
        raise ValueError("missing_threshold must be positive")
    now = now or datetime.now(timezone.utc).isoformat()
    keys = [posting_key(j) for j in rows]

    if len(keys) != len(set(keys)):
        raise ValueError(
            "duplicate posting identities in board snapshot",
        )
    match_urls = {j["url"] for j in matches}
    new = existing = 0
    conn.execute("BEGIN IMMEDIATE")

    try:
        backfill_board(conn, provider, board)
        seen = set(keys)

        for j, key in zip(rows, keys):
            desc = j.get("full_description")
            digest = (
                hashlib.sha256(desc.encode()).hexdigest()
                if desc
                else None
            )
            # Refresh existing rows, including records that no longer match search filters.
            # Do not overwrite an already scored/tailored job description with new content.
            cursor = conn.execute("""UPDATE jobs SET ats_provider=?, ats_board=?, ats_job_key=?, employer=?,
                posted_at=COALESCE(?, posted_at), source_updated_at=COALESCE(?, source_updated_at),
                last_seen_at=?, last_checked_at=?, is_active=1, closed_at=NULL, ats_missing_count=0,
                source_content_hash=COALESCE(?,source_content_hash),
                application_url=COALESCE(?,application_url),
                full_description=CASE WHEN fit_score IS NULL AND tailored_resume_path IS NULL THEN COALESCE(?,full_description) ELSE full_description END,
                detail_scraped_at=CASE WHEN ? IS NOT NULL THEN COALESCE(detail_scraped_at,?) ELSE detail_scraped_at END
                WHERE (ats_provider=? AND ats_board=? AND ats_job_key=?)
                   OR (url=? AND (ats_provider IS NULL OR (ats_provider=? AND ats_board=?)))""",
                (
                    provider, board, key,
                    company,
                    j.get("posted_at"),
                    j.get("source_updated_at"),
                    now, now, digest,
                    j.get("application_url"),
                    desc, desc, now,
                    provider, board, key,
                    j["url"],
                    provider, board,
                ))

            if j["url"] not in match_urls:
                continue

            if cursor.rowcount:
                existing += 1
                continue
            cursor = conn.execute("""INSERT INTO jobs (url,title,description,location,site,strategy,discovered_at,
                full_description,application_url,detail_scraped_at,ats_provider,ats_board,ats_job_key,posted_at,
                source_updated_at,last_seen_at,last_checked_at,source_content_hash,is_active,ats_missing_count,employer)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,0,?) ON CONFLICT(url) DO NOTHING""",
                (
                    j["url"],
                    j["title"],
                    desc[:500] if desc else None,
                    j.get("location"),
                    company,
                    f"{provider}_api",
                    now,
                    desc,
                    j["application_url"],
                    now if desc else None,
                    provider, board, key,
                    j.get("posted_at"),
                    j.get("source_updated_at"),
                    now, now, digest,
                    company,
                ))
            new += cursor.rowcount
            existing += 1 - cursor.rowcount
        missing = [(url, count or 0) for url, key, count in conn.execute(
            'SELECT url, ats_job_key, ats_missing_count FROM jobs WHERE ats_provider=? '
            'AND ats_board=? AND is_active=1',
            (provider, board),
        ) if key and key not in seen]

        for url, count in missing:
            count += 1
            closed = count >= missing_threshold
            conn.execute(
                'UPDATE jobs SET last_checked_at=?, ats_missing_count=?, is_active=?, '
                'closed_at=? WHERE url=?',
                (
                    now, count,
                    int(not closed),
                    now if closed else None,
                    url,
                ),
            )
        record_health(
            conn, provider, board,
            company,
            postings=len(rows),
            now=now,
        )
        conn.commit()

    except BaseException:
        conn.rollback()
        raise

    return new, existing
