"""Shared public job-board API discovery for Greenhouse, Lever and Ashby."""
from __future__ import annotations

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html import unescape
from typing import Callable
from urllib.parse import quote, urlsplit

import httpx
import yaml
from bs4 import BeautifulSoup

from applypilot_lab.runtime import config
from applypilot_lab.runtime.infrastructure.rate_limit import budget_for
from applypilot_lab.vacancies.discovery.ats.freshness import (
    fresh_enough,
    posting_key,
    reconcile_snapshot,
    record_health,
)
from applypilot_lab.vacancies.discovery.locations import location_matches
from applypilot_lab.vacancies.exclusions import EmployerExclusions, remember_employer
from applypilot_lab.vacancies.storage.schema import init_db

log = logging.getLogger(__name__)


def plain_text(value: str | None) -> str:
    return BeautifulSoup(unescape(value or ""), "html.parser").get_text(
        " ",
        strip=True,
    )


def valid_url(value: str | None) -> bool:
    if not isinstance(value, str):
        return False

    try:
        parsed = urlsplit(value)

        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and not parsed.username
        )

    except ValueError:
        return False


def normalized_job(
    title,
    location,
    description,
    url,
    application_url=None,
    **metadata,
):
    if not title or not valid_url(url):
        return None

    return {
        "url": url,
        "title": title,
        "location": location or None,
        "full_description": description or None,
        "application_url": (
            application_url
            if valid_url(application_url)
            else url
        ),
        **metadata,
    }


def load_employers(provider: str) -> dict:
    """Merge package registries and optional user overrides by board slug."""
    employers = {}

    for path in (
        config.CONFIG_DIR / f"{provider}.yaml",
        config.SETTINGS_DIR / f"{provider}.yaml",
    ):
        if path.exists():
            from applypilot_lab.runtime.config.schemas import (
                ConfigError,
                EmployerRegistry,
                validate_config,
            )

            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))

            except yaml.YAMLError:
                raise ConfigError(f"{path}: invalid YAML") from None
            validate_config(data, EmployerRegistry, str(path))
            employers.update(data.get("employers", {}))

    return {
        slug: meta
        for slug, meta in employers.items()
        if meta and meta.get("enabled", True)
    }


def fetch_json(url: str, params: dict | None = None):
    """Fetch one public board using a shared per-host HTTP budget."""
    def fetch():
        response = httpx.get(
            url,
            params=params,
            timeout=20,
            follow_redirects=True,
        )
        response.raise_for_status()

        return response.json()

    return budget_for(f"ats:{urlsplit(url).hostname}").call(fetch)


def title_matches(title: str, queries: list[str]) -> bool:
    words = set(re.findall(r"[\w+#]+", title.casefold()))

    return any(
        set(re.findall(r"[\w+#]+", q.casefold())) <= words
        for q in queries
        if q.strip()
    )


def store_results(
    conn,
    jobs: list[dict],
    company: str,
    provider: str,
    search: dict | None = None,
) -> tuple[int, int]:
    exclusions = EmployerExclusions(search)
    now = datetime.now(timezone.utc).isoformat()
    new = existing = 0

    for job in jobs:
        remember_employer(
            conn,
            job["url"],
            company,
            authoritative=True,
        )

        if exclusions.matches(company):
            continue
        description = job.get("full_description")
        cursor = conn.execute(
            """INSERT INTO jobs (url, title, description, location, site, strategy,
                                  discovered_at, full_description, application_url, detail_scraped_at, employer)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(url) DO NOTHING""",
            (
                job["url"],
                job["title"],
                (
                    description[:500]
                    if description
                    else None
                ),
                job.get("location"),
                company,
                f"{provider}_api",
                now,
                description,
                job["application_url"],
                now if description else None,
                company,
            ),
        )
        new += cursor.rowcount
        existing += 1 - cursor.rowcount
    conn.commit()

    return new, existing


def _board_key(provider, slug, meta):
    return f"eu:{slug}" if (
        provider == "lever"
        and meta.get("region") == "eu"
    ) else slug


def _fetch_snapshot(provider, fetch_board, slug, meta):
    board = _board_key(provider, slug, meta)
    company = meta.get("name") or slug

    try:
        rows = fetch_board(quote(slug, safe=""), meta)

        if (
            not isinstance(rows, list)
            or any(
                (
                    not isinstance(j, dict)
                    or not j.get("title")
                    or not valid_url(j.get("url"))
                )
                for j in rows
            )
        ):
            raise ValueError("malformed board snapshot")
        keys = [posting_key(j) for j in rows]

        if len(keys) != len(set(keys)):
            raise ValueError(
                "duplicate posting identities in board snapshot",
            )

        return board, company, rows, None

    except httpx.HTTPStatusError as exc:
        return board, company, [], f"HTTP {exc.response.status_code}"

    except Exception as exc:
        return board, company, [], f"{type(exc).__name__}: {exc}"[:400]


def check_boards(provider, fetch_board, employers=None, workers=4):
    """Live read-only board health check; never marks jobs closed."""
    employers = (
        load_employers(provider)
        if employers is None
        else employers
    )
    with ThreadPoolExecutor(max_workers=max(
        1,
        min(workers, len(employers)),
    )) as pool:
        futures = [
            pool.submit(
                _fetch_snapshot, provider, fetch_board,
                slug, meta,
            )
            for slug, meta in employers.items()
        ]

        return [{
            "board": board,
            "company": company,
            "postings": len(rows),
            "error": error,
        }
                for board, company, rows, error in (
                    f.result()
                    for f in as_completed(futures)
                )]


def run_ats_crawl(
    provider: str,
    fetch_board: Callable,
    employers: dict | None = None,
    workers: int = 1,
    search: dict | None = None,
) -> dict:
    """Fetch complete boards, filter new jobs, and reconcile previously seen jobs."""
    search = config.load_search_config() if search is None else search

    if provider not in search.get(
        "ats_sources",
        ["greenhouse", "lever", "ashby"],
    ):
        return {
            "status": "skipped",
            "new": 0,
            "existing": 0,
            "errors": 0,
        }
    employers = (
        load_employers(provider)
        if employers is None
        else employers
    )
    exclusions = EmployerExclusions(search)
    employers = {slug: meta for slug, meta in employers.items()
                 if not exclusions.matches(meta.get("name") or slug)}
    max_tier = search.get("ats_max_tier", 99)
    tiers = search.get("tiers")
    queries = [q["query"] for q in search.get("queries", [])
               if (
                   q.get("tier", 99) <= max_tier
                   and (not tiers or q.get("tier") in tiers)
               )]
    excludes = search.get("exclude_titles", [])

    if not employers or not queries:
        return {
            "status": "skipped",
            "new": 0,
            "existing": 0,
            "errors": 0,
        }

    conn = init_db()
    totals = {
        "status": "ok",
        "new": 0,
        "existing": 0,
        "errors": 0,
        "attempted": len(employers),
        "failed": 0,
    }
    with ThreadPoolExecutor(max_workers=max(
        1,
        min(workers, len(employers)),
    )) as pool:
        futures = [
            pool.submit(
                _fetch_snapshot, provider, fetch_board,
                slug, meta,
            )
            for slug, meta in employers.items()
        ]

        for future in as_completed(futures):
            board, company, rows, error = future.result()

            if not error:
                try:
                    matches = [j for j in rows if j.get(
                        "is_listed", True,
                    ) and title_matches(
                        j["title"],
                        queries,
                    )
                               and not config.title_excluded(
                                   j["title"], excludes,
                               )
                               and location_matches(
                                   j["location"],
                                   search,
                               )
                               and fresh_enough(
                                   j,
                                   search.get("ats_max_post_age_hours"),
                               )]
                    new, existing = reconcile_snapshot(
                        conn, rows, matches,
                        company, provider, board,
                        missing_threshold=search.get(
                            "ats_missing_threshold",
                            2,
                        ),
                    )
                    totals["new"] += new
                    totals["existing"] += existing
                    log.info(
                        "%s/%s: %d postings, %d new, %d existing",
                        provider, board,
                        len(rows),
                        new, existing,
                    )

                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"[:400]

            if error:
                log.warning("%s/%s: %s", provider, board, error)
                totals["errors"] += 1
                totals["failed"] += 1
                record_health(
                    conn, provider, board,
                    company,
                    error=error,
                )
                conn.commit()

    if totals["errors"]:
        totals["status"] = (
            "failed"
            if totals["failed"] == totals["attempted"]
            else "partial"
        )

    return totals
