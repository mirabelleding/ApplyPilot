"""Provider-level application concurrency controls."""
from __future__ import annotations

import sqlite3
from urllib.parse import urlsplit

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


def ats_provider(url: str | None, application_url: str | None = None) -> str:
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

    def available(url: str | None, application_url: str | None) -> bool:
        return ats_provider(url, application_url) not in active

    conn.create_function(
        "available_ats_candidate",
        2, available,
        deterministic=True,
    )
