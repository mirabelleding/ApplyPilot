"""Non-destructive vacancy identity migration and canonical work queue."""
from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from applypilot_lab.vacancies.identity import ats_identity

_JOB_ID = re.compile(
    r"(?:\d{3,}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$",
    re.I,
)
_JOB_SEGMENTS = {
    "job",
    "jobs",
    "posting",
    "postings",
    "requisition",
    "requisitions",
    "vacancy",
    "vacancies",
    "position",
    "positions",
}


def url_key(url):
    """Only recognize strong, vacancy-specific identifiers, never generic career pages."""

    if not url:
        return None
    ats = ats_identity(url)

    if ats:
        return "ats:" + ats

    try:
        p = urlsplit(url)
        host = (p.hostname or "").casefold()

        if (
            p.scheme not in {"http", "https"}
            or not host
            or p.username
            or p.password
        ):
            return None

    except ValueError:
        return None
    parts = [part for part in p.path.split("/") if part]

    if (
        (host == "linkedin.com" or host.endswith(".linkedin.com"))
        and parts[:2] == ["jobs", "view"]
        and len(parts) == 3
    ):
        m = re.search(r"(?:^|-)(\d+)$", parts[2])

        return f"linkedin:{m[1]}" if m else None

    # Indeed job keys are site-specific; do not infer identity from a redirect URL.
    if (
        host in {"indeed.com", "www.indeed.com", "ca.indeed.com"}
        and p.path.rstrip("/") == "/viewjob"
    ):
        jk = dict(parse_qsl(p.query)).get("jk", "")

        return (
            "indeed:" + jk.casefold()
            if re.fullmatch(r"[0-9a-f]{16}", jk, re.I)
            else None
        )

    if not any(
        (
            parts[i].casefold() in _JOB_SEGMENTS
            and _JOB_ID.fullmatch(parts[i+1])
        )
        for i in range(len(parts)-1)
    ):
        return None
    query = [
        (k,v)
        for k,v in parse_qsl(p.query, keep_blank_values=True)
        if not ((
            k.casefold().startswith("utm_")
            or k.casefold() in {"gclid", "fbclid"}
        ))
    ]

    # Preserve unknown query parameters and their order; they may carry job identity.
    return "direct:" + urlunsplit((
        p.scheme,
        p.netloc.lower(),
        p.path,
        urlencode(query),
        "",
    ))


def candidate_keys(row):
    own, apply = url_key(row.get("url")), url_key(row.get("application_url"))

    if (
        own
        and apply
        and own.startswith("ats:")
        and apply.startswith("ats:")
        and own != apply
    ):
        # A possibly mis-extracted apply URL must not merge two distinct ATS jobs.
        return {own}

    return {key for key in (own,apply) if key} or {
        "row:" + row["url"],
    }


def _key_rank(key):
    return (
        (
            0
            if key.startswith("ats:")
            else 1
            if key.startswith("direct:")
            else 2
            if not key.startswith("row:")
            else 3
        ),
        key,
    )


def _representative_rank(row):
    status = row.get("apply_status")

    # Preserve terminal, review and attempt state before considering generated artifacts.
    return (
        -int(bool(row.get("applied_at") or status == "applied")),
        -int(status == "in_progress"),
        -int(status in {
            "needs_review", "human_required", "manual", "excluded",
        }),
        -int(bool(status or row.get("apply_attempts"))),
        -int(bool(row.get("tailored_resume_path"))),
        -int(row.get("fit_score") is not None),
        -int(bool(row.get("full_description"))),
        -int(
            bool(row.get("ats_provider") or ats_identity(row["url"])),
        ),
        row.get("discovered_at") or "9999",
        row["url"],
    )


def init_canonical_schema(conn):
    """Create derived identity tables and dirty markers; source rows stay untouched."""
    conn.execute("""CREATE TABLE IF NOT EXISTS canonical_vacancies (
        canonical_id TEXT PRIMARY KEY, representative_url TEXT NOT NULL UNIQUE,
        is_active INTEGER NOT NULL CHECK(is_active IN (0,1)), alias_count INTEGER NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS job_aliases (
        url TEXT PRIMARY KEY, canonical_id TEXT NOT NULL REFERENCES canonical_vacancies(canonical_id))""")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_job_aliases_identity ON job_aliases(canonical_id)",
    )
    conn.execute(
        'CREATE TABLE IF NOT EXISTS canonical_sync (id INTEGER PRIMARY KEY CHECK(id=1), '
        'dirty INTEGER NOT NULL)',
    )
    conn.execute("INSERT OR IGNORE INTO canonical_sync VALUES (1,1)")
    conn.execute("""CREATE VIEW IF NOT EXISTS jobs_work_queue AS
        SELECT j.*, c.canonical_id FROM jobs AS j
        JOIN canonical_vacancies AS c ON j.url=c.representative_url WHERE c.is_active=1""")

    for action, name in (
        ("INSERT", "insert"),
        ("DELETE", "delete"),
        (
            'UPDATE OF url, application_url, ats_provider, is_active, last_checked_at, '
            'apply_status, applied_at, apply_attempts, apply_error, full_description',
            "update",
        ),
    ):
        conn.execute(f"""CREATE TRIGGER IF NOT EXISTS canonical_dirty_{name} AFTER {action} ON jobs
            BEGIN UPDATE canonical_sync SET dirty=1 WHERE id=1; END""")
    # A newly produced artifact on the current representative cannot change its rank.
    conn.execute("""CREATE TRIGGER IF NOT EXISTS canonical_dirty_alias_artifact
        AFTER UPDATE OF fit_score, tailored_resume_path, cover_letter_path ON jobs
        WHEN NOT EXISTS (SELECT 1 FROM canonical_vacancies WHERE representative_url=NEW.url)
        BEGIN UPDATE canonical_sync SET dirty=1 WHERE id=1; END""")


def _groups(rows):
    """Union strong identifiers, refusing to bridge conflicting known ATS identities."""
    parents = list(range(len(rows)))
    keys = [candidate_keys(row) for row in rows]
    ats_keys = [
        {k for k in row_keys if k.startswith("ats:")}
        for row_keys in keys
    ]
    def root(i):
        while i != parents[i]:
            parents[i] = parents[parents[i]]
            i = parents[i]

        return i
    owners = defaultdict(list)

    for i,row_keys in enumerate(keys):
        for key in sorted(row_keys, key=_key_rank):
            for other in owners[key]:
                a,b = root(i),root(other)

                if a == b:
                    continue

                if (
                    ats_keys[a]
                    and ats_keys[b]
                    and ats_keys[a] != ats_keys[b]
                ):
                    continue
                parents[b] = a
                ats_keys[a] |= ats_keys[b]
            owners[key].append(i)
    groups = defaultdict(list)

    for i,row in enumerate(rows):
        groups[root(i)].append((row,keys[i]))

    return groups.values()


def refresh_canonical_jobs(conn):
    """Refresh dirty derived tables atomically; respect caller-owned transactions."""

    if not conn.execute("SELECT dirty FROM canonical_sync WHERE id=1").fetchone()[0]:
        return
    owns = not conn.in_transaction

    if owns:
        conn.execute("BEGIN IMMEDIATE")

    try:
        if not conn.execute(
            "SELECT dirty FROM canonical_sync WHERE id=1",
        ).fetchone()[0]:
            if owns:
                conn.commit()

            return
        cursor = conn.execute(
            "SELECT * FROM jobs WHERE url IS NOT NULL ORDER BY url",
        )
        names = [column[0] for column in cursor.description]
        rows = [dict(zip(names,row)) for row in cursor.fetchall()]
        vacancies, aliases = [], []

        for group in _groups(rows):
            members = [row for row,_ in group]
            identity = min(
                set.union(*(keys for _,keys in group)),
                key=_key_rank,
            )
            rep = min(members, key=_representative_rank)
            checked = [
                r
                for r in members
                if r.get("ats_provider") and r.get("last_checked_at")
            ]
            # A confirmed ATS snapshot is authoritative over an aggregator's unknown status.
            active = any(
                r.get("is_active",1)
                for r in (checked or members)
            )
            vacancies.append(
                (identity,rep["url"],int(active),len(members)),
            )
            aliases.extend((r["url"],identity) for r in members)
        conn.execute("DELETE FROM job_aliases")
        conn.execute("DELETE FROM canonical_vacancies")
        conn.executemany(
            "INSERT INTO canonical_vacancies VALUES (?,?,?,?)",
            vacancies,
        )
        conn.executemany(
            "INSERT INTO job_aliases VALUES (?,?)",
            aliases,
        )
        conn.execute("UPDATE canonical_sync SET dirty=0 WHERE id=1")

        if owns:
            conn.commit()

    except BaseException:
        if owns:
            conn.rollback()
        raise


def is_current_work_item(conn, url):
    """Recheck selected jobs before costly processing when concurrent discovery changes identity."""
    from applypilot_lab.vacancies.exclusions import prepare_work_queue
    prepare_work_queue(conn)

    return conn.execute(
        "SELECT 1 FROM eligible_jobs_work_queue WHERE url=?",
        (url,),
    ).fetchone() is not None


def resolve_target(conn, target):
    """Resolve a requested source alias without unsafe substring or wildcard matching."""
    refresh_canonical_jobs(conn)
    exact = conn.execute("""SELECT DISTINCT c.representative_url FROM job_aliases a
        JOIN jobs j ON j.url=a.url JOIN canonical_vacancies c ON c.canonical_id=a.canonical_id
        WHERE j.url=? OR j.application_url=?""",(target,target)).fetchall()

    if len(exact)==1:
        return exact[0][0]

    if exact:
        return None
    key = url_key(target)

    if not key:
        return None
    row = conn.execute(
        "SELECT representative_url FROM canonical_vacancies WHERE canonical_id=?",
        (key,),
    ).fetchone()

    return row[0] if row else None
