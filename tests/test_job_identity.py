import sqlite3

from applypilot_lab.vacancies.identity import (
    canonical_job_identity,
    register_application_guard,
)


def test_greenhouse_job_and_apply_aliases():
    key = canonical_job_identity(
        "https://boards.greenhouse.io/acme/jobs/123?utm_source=a",
    )
    assert (
        key
        == canonical_job_identity(
            "https://job-boards.greenhouse.io/acme/jobs/123",
        )
    )
    assert (
        key
        == canonical_job_identity(
            "https://example.com/posting",
            "https://boards.greenhouse.io/acme/jobs/123",
        )
    )
    assert (
        key
        != canonical_job_identity(
            "https://boards.greenhouse.io/other/jobs/123",
        )
    )
    assert (
        canonical_job_identity("https://example.com/careers")
        is None
    )


def test_guard_blocks_cross_source_in_progress_and_applied():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        'CREATE TABLE jobs (url TEXT, application_url TEXT, applied_at TEXT, '
        'apply_status TEXT, apply_error TEXT)',
    )
    url = "https://boards.greenhouse.io/acme/jobs/123"
    conn.execute(
        "INSERT INTO jobs VALUES (?, ?, NULL, 'in_progress', NULL)",
        (url, url),
    )
    conn.execute(
        "INSERT INTO jobs VALUES ('https://example.com/job', ?, NULL, NULL, NULL)",
        (url,),
    )
    register_application_guard(conn)
    result = conn.execute(
        'SELECT url FROM jobs WHERE apply_status IS NULL AND '
        'unique_application_candidate(url, application_url)',
    ).fetchall()
    assert result == []
    conn.execute("UPDATE jobs SET apply_status = NULL")
    register_application_guard(conn)
    assert (
        conn.execute(
            'SELECT COUNT(*) FROM jobs WHERE unique_application_candidate(url, '
            'application_url)',
        ).fetchone()[0]
        == 2
    )
    conn.close()
