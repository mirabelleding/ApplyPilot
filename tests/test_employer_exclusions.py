import sqlite3

import pytest
from applypilot_lab.automation.apply.execution import scheduling
from applypilot_lab.runtime import config
from applypilot_lab.vacancies.exclusions import (
    EmployerExclusions,
    normalize_employer,
    prepare_work_queue,
    structured_employer,
)
from applypilot_lab.vacancies.storage.repository import get_jobs_by_stage, store_jobs
from applypilot_lab.vacancies.storage.schema import init_db


def test_employer_matching():
    policy = EmployerExclusions({
        "exclude_employers": ["Acme Inc.", "TCS"],
    })
    assert policy.matches(" ACME, Incorporated ")
    assert policy.matches("tcs")
    assert not policy.matches("Acme Research", "not disclosed", None)
    assert normalize_employer("N/A") == ""


def test_structured_employer():
    assert structured_employer([
        {
            "@graph": [
                {
                    "@type": "JobPosting",
                    "hiringOrganization": {"name": "Acme"},
                },
            ],
        },
    ]) == "Acme"
    assert structured_employer([
        {"@type": "Organization", "name": "Acme"},
    ]) is None
    assert structured_employer([
        {"@type": "JobPosting", "hiringOrganization": {"name": "A"}},
        {"@type": "JobPosting", "hiringOrganization": {"name": "B"}},
    ]) is None


@pytest.fixture
def excluded_db(tmp_path, monkeypatch):
    search = {"exclude_employers": ["Acme"]}
    monkeypatch.setattr(config, "load_search_config", lambda: search)
    conn = init_db(tmp_path / "jobs.db")
    yield conn, search
    conn.close()


def test_discovery_and_reversible_queues(excluded_db):
    conn, search = excluded_db
    assert store_jobs(
        conn,
        [
            {"url": "https://example.com/1", "employer": "Acme Ltd"},
            {"url": "https://example.com/2", "employer": "Other"},
            {"url": "https://example.com/3"},
        ],
        "board", "css_selectors",
    ) == (2, 0)
    conn.execute(
        'INSERT INTO jobs (url, employer, full_description, fit_score) VALUES (?, ?, ?, '
        '?)',
        ("https://example.com/legacy", "Acme", "description", 9),
    )
    conn.commit()
    assert (
        conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        == 3
    )
    prepare_work_queue(conn)
    assert conn.execute(
        "SELECT COUNT(*) FROM eligible_jobs_work_queue",
    ).fetchone()[0] == 2
    assert (
        get_jobs_by_stage(conn, "pending_tailor", min_score=7)
        == []
    )
    search["exclude_employers"] = []
    prepare_work_queue(conn)
    assert conn.execute(
        "SELECT COUNT(*) FROM eligible_jobs_work_queue",
    ).fetchone()[0] == 3
    assert (
        len(get_jobs_by_stage(conn, "pending_tailor", min_score=7))
        == 1
    )


def test_alias_exclusion_and_targeted_application(
    excluded_db,
    monkeypatch,
):
    conn, search = excluded_db
    url = "https://boards.greenhouse.io/example/jobs/123"
    alias = "https://job-boards.greenhouse.io/example/jobs/123"
    conn.executemany(
        'INSERT INTO jobs (url, employer, site, fit_score, full_description) VALUES (?, '
        "?, 'board', 9, 'description')",
        [(url, None), (alias, "Acme Inc.")],
    )
    conn.commit()
    prepare_work_queue(conn)
    assert (
        conn.execute("SELECT COUNT(*) FROM jobs_work_queue").fetchone()[0]
        == 1
    )
    assert conn.execute(
        "SELECT COUNT(*) FROM eligible_jobs_work_queue",
    ).fetchone()[0] == 0
    monkeypatch.setattr(scheduling, "get_connection", lambda: conn)
    monkeypatch.setattr(config, "TAILOR_RESUME", False)
    assert scheduling.acquire_job(target_url=url) is None
    assert scheduling.acquire_job() is None
    assert conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE apply_status IS NOT NULL",
    ).fetchone()[0] == 0
    search["exclude_employers"] = []
    assert scheduling.acquire_job(target_url=url) is not None


def test_skips_excluded_ats_boards_before_network():
    from applypilot_lab.vacancies.discovery.ats.crawler import run_ats_crawl
    def unexpected(*args):
        pytest.fail("An excluded board should not be fetched")
    result = run_ats_crawl(
        "greenhouse", unexpected,
        employers={"acme": {"name": "Acme Inc."}},
        search={
            "exclude_employers": ["Acme"],
            "queries": [{"query": "engineer", "tier": 1}],
        },
    )
    assert result["status"] == "skipped"


def test_skips_excluded_workday_employers_before_network(monkeypatch):
    from applypilot_lab.vacancies.discovery import workday
    def unexpected(*args, **kwargs):
        pytest.fail("An excluded employer should not be fetched")
    monkeypatch.setattr(workday, "_process_one", unexpected)
    result = workday.scrape_employers(
        "engineer",
        {"acme": {"name": "Acme Inc."}},
        search_cfg={"exclude_employers": ["Acme"]},
    )
    assert result["attempted"] == 0


def test_backfill_old_corporate_rows(tmp_path):
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE jobs (url TEXT PRIMARY KEY, site TEXT, strategy TEXT)",
    )
    conn.executemany(
        "INSERT INTO jobs VALUES (?, ?, ?)",
        [
            ("https://example.com/corporate", "Acme", "workday_api"),
            ("https://example.com/board", "linkedin", "jobspy"),
        ],
    )
    conn.commit()
    conn.close()
    conn = init_db(path)
    assert dict(conn.execute("SELECT site, employer FROM jobs")) == {
        "Acme": "Acme",
        "linkedin": None,
    }
    conn.close()
