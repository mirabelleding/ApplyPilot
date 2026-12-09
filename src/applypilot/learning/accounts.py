"""Account observations, scoped to the configured portal identity."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from urllib.parse import urlsplit

SCHEMA = """CREATE TABLE IF NOT EXISTS accounts (
    identity TEXT NOT NULL, portal_id TEXT NOT NULL, employer TEXT NOT NULL,
    status TEXT NOT NULL, created_at TEXT, last_login_at TEXT,
    last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (identity, portal_id))"""
EVENTS = {"registered", "verification_pending", "login_confirmed", "login_failed"}
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_PATH = re.compile(r"(?:/[A-Za-z0-9][A-Za-z0-9_-]{0,63}){0,4}")


def portal_identity(profile: dict) -> str:
    credentials = profile.get("portal_credentials", {})
    email = credentials.get("email") if isinstance(credentials, dict) else None

    if not isinstance(email, str) or not email.strip() or "@" not in email:
        return ""

    return hashlib.sha256(email.strip().casefold().encode()).hexdigest()


def canonical_portal(value: object) -> str:
    """Accept only HTTPS origin plus stable tenant segments, never login URLs with tokens."""
    if not isinstance(value, str) or len(value) > 300 or any(c.isspace() for c in value):
        return ""

    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        path = parts.path.rstrip("/")

        if (parts.scheme != "https" or not _HOST.fullmatch(host)
            or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443) or parts.query or parts.fragment
            or "?" in value or "#" in value or not _PATH.fullmatch(path)):
            return ""
    except ValueError:
        return ""

    return f"https://{host}{path}"


def record_accounts(connection: sqlite3.Connection, profile: dict, observations: list[dict]) -> None:
    identity = portal_identity(profile)

    if not identity:
        return

    for item in observations:
        portal = item["portal_id"]
        event = item["event"]

        if event == "login_failed":
            # A failure neither proves that an account exists nor invalidates one.
            connection.execute("UPDATE accounts SET last_seen=CURRENT_TIMESTAMP "
                               "WHERE identity=? AND portal_id=?", (identity, portal))

            continue

        status = "confirmed" if event == "login_confirmed" else event
        created = event in {"registered", "verification_pending"}
        logged_in = event == "login_confirmed"
        connection.execute(
            """INSERT INTO accounts (identity, portal_id, employer, status, created_at, last_login_at)
               VALUES (?, ?, ?, ?, CASE WHEN ? THEN CURRENT_TIMESTAMP END,
                       CASE WHEN ? THEN CURRENT_TIMESTAMP END)
               ON CONFLICT(identity, portal_id) DO UPDATE SET
                   employer=CASE WHEN excluded.employer != '' THEN excluded.employer ELSE accounts.employer END,
                   status=CASE WHEN accounts.status='confirmed' OR excluded.status='confirmed' THEN 'confirmed'
                               WHEN accounts.status='verification_pending' OR excluded.status='verification_pending'
                               THEN 'verification_pending' ELSE 'registered' END,
                   created_at=COALESCE(accounts.created_at, excluded.created_at),
                   last_login_at=COALESCE(excluded.last_login_at, accounts.last_login_at),
                   last_seen=CURRENT_TIMESTAMP""",
            (identity, portal, item["employer"], status, created, logged_in),
        )


def known_accounts(connection: sqlite3.Connection, profile: dict, job: dict | None = None) -> list[dict]:
    identity = portal_identity(profile)

    if not identity:
        return []

    rows = [dict(row) for row in connection.execute(
        """SELECT portal_id, employer, status, created_at, last_login_at, last_seen FROM accounts
           WHERE identity=? ORDER BY last_seen DESC, portal_id""", (identity,)
    )]
    job = job or {}

    try:
        host = urlsplit(job.get("application_url") or job.get("url") or "").hostname
    except ValueError:
        host = None

    employer = str(job.get("company") or "").strip().casefold()
    rows.sort(key=lambda row: (urlsplit(row["portal_id"]).hostname != host,
                               not employer or row["employer"].casefold() != employer))

    return rows
