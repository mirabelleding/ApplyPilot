"""Employer identity and reversible exclusion of canonical vacancies."""
from __future__ import annotations

import re
import unicodedata

_SUFFIXES = {
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "ltd",
    "limited",
    "llc",
    "llp",
    "plc",
    "gmbh",
    "ulc",
}
_UNKNOWN = {
    "",
    "nan",
    "none",
    "null",
    "unknown",
    "not disclosed",
    "n/a",
    "<na>",
}


def employer_name(value: object) -> str | None:
    """Accept an explicit textual employer, not a source site or guessed name."""

    if isinstance(value, dict):
        value = value.get("name")

    if not isinstance(value, str):
        return None
    value = " ".join(value.split())

    return value if value.casefold() not in _UNKNOWN else None


def normalize_employer(value: object) -> str:
    name = employer_name(value)

    if name is None:
        return ""
    name = unicodedata.normalize("NFKC", name).casefold()
    words = re.sub(r"[^\w]+", " ", name).split()

    while len(words) > 1 and words[-1] in _SUFFIXES:
        words.pop()

    return " ".join(words)


class EmployerExclusions:
    def __init__(self, search: dict | None = None):
        if search is None:
            from applypilot_lab.runtime import config
            search = config.load_search_config()
        self.names = frozenset(filter(
            None,
            map(
                normalize_employer,
                search.get("exclude_employers", []),
            ),
        ))

    def matches(self, *names: object) -> bool:
        return any(
            normalize_employer(name) in self.names
            for name in names
        )


def structured_employer(entries: list) -> str | None:
    """Read hiringOrganization only from explicit JobPosting JSON-LD metadata."""
    names = {}

    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)

        elif isinstance(value, dict):
            types = value.get("@type", [])

            if (
                types == "JobPosting"
                or (isinstance(types, list) and "JobPosting" in types)
            ):
                if name := employer_name(value.get("hiringOrganization")):
                    names[normalize_employer(name)] = name

            if "@graph" in value:
                visit(value["@graph"])

    visit(entries)

    return next(iter(names.values())) if len(names) == 1 else None


def remember_employer(
    conn,
    url: str,
    name: object,
    *,
    authoritative=False,
) -> None:
    """Backfill a rediscovered row without changing its application history."""

    if name := employer_name(name):
        expression = (
            "?"
            if authoritative
            else "COALESCE(NULLIF(employer, ''), ?)"
        )
        conn.execute(
            f"UPDATE jobs SET employer = {expression} WHERE url = ?",
            (name, url),
        )


def prepare_work_queue(conn, search: dict | None = None) -> None:
    """Refresh canonical identity and expose a connection-local policy-filtered queue.

    No exclusion state is persisted. Removing a name restores eligibility at the
    next queue selection. All aliases are checked, not only the representative.
    """
    from applypilot_lab.vacancies.canonical import refresh_canonical_jobs

    refresh_canonical_jobs(conn)
    exclusions = EmployerExclusions(search)
    conn.create_function(
        "employer_is_excluded",
        1, exclusions.matches,
        deterministic=True,
    )
    conn.execute("DROP VIEW IF EXISTS temp.eligible_jobs_work_queue")
    where = """
        WHERE NOT EXISTS (
            SELECT 1 FROM main.job_aliases AS a
            JOIN main.jobs AS j ON j.url = a.url
            WHERE a.canonical_id = q.canonical_id
              AND employer_is_excluded(j.employer)
        )
    """ if exclusions.names else ""
    conn.execute(f"""CREATE TEMP VIEW eligible_jobs_work_queue AS
        SELECT q.* FROM main.jobs_work_queue AS q {where}""")
