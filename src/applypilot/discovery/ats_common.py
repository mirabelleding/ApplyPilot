"""Shared public job-board API discovery for Greenhouse, Lever and Ashby."""
from __future__ import annotations

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import unescape
from typing import Callable
from urllib.parse import quote, urlsplit

import httpx
import yaml
from bs4 import BeautifulSoup

from applypilot import config
from applypilot.database import init_db

log = logging.getLogger(__name__)


def plain_text(value: str | None) -> str:
    return BeautifulSoup(unescape(value or ""), "html.parser").get_text(" ", strip=True)


def valid_url(value: str | None) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = urlsplit(value)
        return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username
    except ValueError:
        return False


def normalized_job(title, location, description, url, application_url=None):
    if not title or not valid_url(url):
        return None
    return {
        "url": url,
        "title": title,
        "location": location or None,
        "full_description": description or None,
        "application_url": application_url if valid_url(application_url) else url,
    }


def load_employers(provider: str) -> dict:
    """Merge package registries and optional user overrides by board slug."""
    employers = {}
    for path in (config.CONFIG_DIR / f"{provider}.yaml", config.APP_DIR / f"{provider}.yaml"):
        if path.exists():
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            employers.update(data.get("employers", {}))
    return {slug: meta for slug, meta in employers.items() if meta and meta.get("enabled", True)}


def fetch_json(url: str, params: dict | None = None):
    """Fetch one public listing endpoint, with bounded transient retries."""
    for attempt in range(3):
        try:
            response = httpx.get(url, params=params, timeout=20, follow_redirects=True)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            try:
                delay = float(exc.response.headers.get("Retry-After", 2 ** attempt))
            except ValueError:
                delay = 2 ** attempt
        except httpx.TransportError:
            if attempt == 2:
                raise
            delay = 2 ** attempt
        time.sleep(max(0, min(delay, 60)))


def title_matches(title: str, queries: list[str]) -> bool:
    words = set(re.findall(r"[\w+#]+", title.casefold()))
    return any(set(re.findall(r"[\w+#]+", q.casefold())) <= words for q in queries if q.strip())


def location_matches(location: str | None, search: dict) -> bool:
    """Respect the same accept/reject patterns as existing discovery sources."""
    if not location:
        return not search.get("ats_require_location", True)
    loc = location.casefold()
    accept = search.get("location_accept") or []
    reject = search.get("location_reject_non_remote") or []
    if any(pattern.casefold() in loc for pattern in reject if pattern):
        return False
    return not accept or any(pattern.casefold() in loc for pattern in accept if pattern)


def store_results(conn, jobs: list[dict], company: str, provider: str) -> tuple[int, int]:
    now = datetime.now(timezone.utc).isoformat()
    new = existing = 0
    for job in jobs:
        description = job.get("full_description")
        cursor = conn.execute(
            """INSERT INTO jobs (url, title, description, location, site, strategy,
                                  discovered_at, full_description, application_url, detail_scraped_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(url) DO NOTHING""",
            (job["url"], job["title"], description[:500] if description else None,
             job.get("location"), company, f"{provider}_api", now,
             description, job["application_url"], now if description else None),
        )
        new += cursor.rowcount
        existing += 1 - cursor.rowcount
    conn.commit()
    return new, existing


def run_ats_crawl(provider: str, fetch_board: Callable, employers: dict | None = None,
                  workers: int = 1, search: dict | None = None) -> dict:
    """Fetch each board once, filter locally, and store normalized records."""
    search = config.load_search_config() if search is None else search
    if provider not in search.get("ats_sources", ["greenhouse", "lever", "ashby"]):
        return {"status": "skipped", "new": 0, "existing": 0, "errors": 0}
    employers = load_employers(provider) if employers is None else employers
    max_tier = search.get("ats_max_tier", 99)
    tiers = search.get("tiers")
    queries = [q["query"] for q in search.get("queries", [])
               if q.get("tier", 99) <= max_tier and (not tiers or q.get("tier") in tiers)]
    excludes = search.get("exclude_titles", [])
    if not employers or not queries:
        return {"status": "skipped", "new": 0, "existing": 0, "errors": 0}

    def fetch(item):
        slug, meta = item
        try:
            rows = fetch_board(quote(slug, safe=""), meta)
            jobs = [j for j in rows if j and title_matches(j["title"], queries)
                    and not config.title_excluded(j["title"], excludes)
                    and location_matches(j["location"], search)]
            return slug, meta.get("name", slug), jobs, None
        except Exception as exc:
            return slug, meta.get("name", slug), [], str(exc)

    conn = init_db()
    totals = {"status": "ok", "new": 0, "existing": 0, "errors": 0}
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(employers)))) as pool:
        for slug, company, jobs, error in pool.map(fetch, employers.items()):
            if error:
                log.warning("%s/%s: %s", provider, slug, error)
                totals["errors"] += 1
                continue
            new, existing = store_results(conn, jobs, company, provider)
            totals["new"] += new
            totals["existing"] += existing
            log.info("%s/%s: %d new, %d existing", provider, slug, new, existing)
    if totals["errors"]:
        totals["status"] = "partial"
    return totals
