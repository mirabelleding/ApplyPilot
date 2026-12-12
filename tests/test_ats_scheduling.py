import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from applypilot_lab.automation.apply.execution.scheduling import (
    ats_provider,
    register_ats_guard,
)


@pytest.mark.parametrize(
    ("url", "application_url", "expected"),
    [
        (
            "https://www.linkedin.com/jobs/view/1",
            "https://job-boards.greenhouse.io/a/jobs/1",
            "greenhouse",
        ),
        (
            "https://boards.eu.greenhouse.io/b/jobs/2",
            None, "greenhouse",
        ),
        ("https://jobs.lever.co/a/1", None, "lever"),
        ("https://jobs.eu.lever.co/b/2", None, "lever"),
        ("https://jobs.ashbyhq.com/a/1", None, "ashby"),
        (
            "https://a.wd1.myworkdayjobs.com/en-US/careers/job/1",
            None, "workday",
        ),
        ("https://a.icims.com/jobs/1", None, "icims"),
        ("https://greenhouse.io.example.com/a", None, "unknown"),
        ("https://jobs.example.com/a", None, "unknown"),
        (
            "https://boards.greenhouse.io/a/jobs/1",
            "https://jobs.example.com/a",
            "unknown",
        ),
        (None, None, "unknown"),
        ("http://[invalid", None, "unknown"),
    ],
)
def test_provider(url, application_url, expected):
    assert ats_provider(url, application_url) == expected


def _connect(path):
    return sqlite3.connect(path, timeout=5)


def _claim(path):
    with _connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        register_ats_guard(conn)
        row = conn.execute("""
            SELECT url FROM jobs
            WHERE apply_status IS NULL
              AND available_ats_candidate(url, application_url)
            ORDER BY RANDOM()
            LIMIT 1
        """).fetchone()

        if row:
            conn.execute(
                "UPDATE jobs SET apply_status = 'in_progress' WHERE url = ?",
                row,
            )

            return row[0]

        return None


def test_atomic_capacity_and_release(tmp_path):
    path = tmp_path / "jobs.db"
    with _connect(path) as conn:
        conn.execute(
            'CREATE TABLE jobs (url TEXT PRIMARY KEY, application_url TEXT, apply_status '
            'TEXT)',
        )
        conn.executemany("INSERT INTO jobs VALUES (?, NULL, NULL)", [
            ("https://boards.greenhouse.io/a/jobs/1",),
            ("https://boards.eu.greenhouse.io/b/jobs/2",),
            ("https://jobs.lever.co/c/3",),
            ("https://jobs.eu.lever.co/d/4",),
            ("https://jobs.ashbyhq.com/e/5",),
            ("https://jobs.example.com/f",),
            ("https://careers.example.org/g",),
        ])

    with ThreadPoolExecutor(max_workers=7) as executor:
        claimed = list(executor.map(_claim, [path] * 7))

    providers = [ats_provider(url) for url in claimed if url]
    assert sorted(providers) == [
        "ashby", "greenhouse", "lever",
        "unknown",
    ]
    assert _claim(path) is None

    with _connect(path) as conn:
        active_greenhouse = next(
            url
            for url in claimed
            if url and ats_provider(url) == "greenhouse"
        )
        conn.execute(
            "UPDATE jobs SET apply_status = 'human_required' WHERE url = ?",
            (active_greenhouse,),
        )

    next_url = _claim(path)
    assert next_url != active_greenhouse
    assert ats_provider(next_url) == "greenhouse"
