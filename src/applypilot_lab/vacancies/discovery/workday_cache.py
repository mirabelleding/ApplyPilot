"""Cache successful Workday detail responses by stable listing identity."""
from __future__ import annotations

import json
import time


def initialize(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS workday_detail_cache (
        identity TEXT PRIMARY KEY,
        signature TEXT NOT NULL,
        fetched_at REAL NOT NULL,
        detail TEXT NOT NULL
    )""")
    conn.commit()


def identity(employer, job):
    return json.dumps(
        [employer["base_url"], employer["tenant"],
                           employer["site_id"], job["external_path"]],
        separators=(",", ":"),
    )


def signature(job):
    # postedOn is relative (e.g. 'Posted Yesterday'), not a version identifier.
    return json.dumps(
        [job.get("title"), job.get("location")],
        separators=(",", ":"),
    )


def load(conn, employer, job, hours):
    if not hours:
        return None
    row = conn.execute(
        "SELECT detail FROM workday_detail_cache WHERE identity=? "
                           "AND signature=? AND fetched_at>=?",
        (
            identity(employer, job),
            signature(job),
            time.time() - hours * 3600,
        ),
    ).fetchone()

    return json.loads(row[0]) if row else None


def save(conn, employer, job, detail):
    conn.execute("""INSERT INTO workday_detail_cache VALUES (?, ?, ?, ?)
        ON CONFLICT(identity) DO UPDATE SET signature=excluded.signature,
        fetched_at=excluded.fetched_at, detail=excluded.detail""",
        (
            identity(employer, job),
            signature(job),
            time.time(),
            json.dumps(detail),
        ))
    conn.commit()
