import sqlite3

import pytest
from applypilot_lab.runtime import config
from applypilot_lab.vacancies.canonical import (
    init_canonical_schema,
    is_current_work_item,
    refresh_canonical_jobs,
    resolve_target,
    url_key,
)

DIRECT = "https://job-boards.greenhouse.io/acme/jobs/123"
ALIAS = "https://www.linkedin.com/jobs/view/123456789"


@pytest.fixture(autouse=True)
def search_config(monkeypatch):
    monkeypatch.setattr(
        config,
        "load_search_config",
        lambda: {"exclude_employers": ["Excluded Employer"]},
    )


def db():
    conn=sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE jobs (url TEXT PRIMARY KEY, application_url TEXT, title TEXT, site TEXT, employer TEXT,
        ats_provider TEXT, last_checked_at TEXT, is_active INTEGER DEFAULT 1,
        applied_at TEXT, apply_status TEXT, apply_attempts INTEGER, apply_error TEXT, full_description TEXT,
        fit_score INTEGER, tailored_resume_path TEXT, cover_letter_path TEXT, discovered_at TEXT)""")
    init_canonical_schema(conn); conn.commit()

    return conn


def add(conn,url,app=None,**kw):
    fields={
        "url":url,
        "application_url":app,
        "title":"Software Engineer",
        "site":"Acme",
        **kw,
    }
    conn.execute(
        f"INSERT INTO jobs ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})",
        tuple(fields.values()),
    );conn.commit()


def test_migration_preserves_rows_and_existing_artifact():
    c=db(); add(
        c, DIRECT, DIRECT,
        full_description="job",
        ats_provider="greenhouse",
    )
    add(
        c, ALIAS, DIRECT,
        full_description="job",
        fit_score=8,
        tailored_resume_path="resume.pdf",
    )
    refresh_canonical_jobs(c)
    assert (
        c.execute(
            "SELECT url,fit_score,tailored_resume_path FROM jobs_work_queue",
        ).fetchall()
        ==[(ALIAS,8,"resume.pdf")]
    )
    assert c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]==2
    assert (
        c.execute("SELECT COUNT(*) FROM canonical_vacancies").fetchone()[0]
        ==1
    )
    assert resolve_target(c,DIRECT)==ALIAS
    assert not is_current_work_item(c,DIRECT)
    refresh_canonical_jobs(c)
    assert (
        c.execute("SELECT COUNT(*) FROM job_aliases").fetchone()[0]
        ==2
    )


def test_late_enrichment_and_review_preserve_identity():
    c=db(); add(c,DIRECT,DIRECT);add(c,ALIAS,None,fit_score=9)
    refresh_canonical_jobs(c);assert (
        c.execute("SELECT COUNT(*) FROM canonical_vacancies").fetchone()[0]
        ==2
    )
    c.execute(
        "UPDATE jobs SET application_url=?,apply_status='needs_review' WHERE url=?",
        (DIRECT,DIRECT),
    );c.execute(
        "UPDATE jobs SET application_url=? WHERE url=?",
        (DIRECT,ALIAS),
    );c.commit()
    refresh_canonical_jobs(c);assert (
        c.execute("SELECT url FROM jobs_work_queue").fetchall()
        ==[(DIRECT,)]
    )
    c.execute(
        "UPDATE jobs SET applied_at='now',apply_status='applied' WHERE url=?",
        (ALIAS,),
    );c.commit()
    refresh_canonical_jobs(c);assert (
        c.execute("SELECT url FROM jobs_work_queue").fetchall()
        ==[(ALIAS,)]
    )


def test_closed_board_excludes_alias_without_deleting_history():
    c=db();add(
        c, DIRECT, DIRECT,
        ats_provider="greenhouse",
        last_checked_at="now",
        is_active=0,
    );add(c,ALIAS,DIRECT,fit_score=8)
    refresh_canonical_jobs(c);assert not c.execute("SELECT * FROM jobs_work_queue").fetchall()
    c.execute("UPDATE jobs SET is_active=1 WHERE url=?",(DIRECT,));c.commit()
    refresh_canonical_jobs(c);assert (
        c.execute("SELECT COUNT(*) FROM jobs_work_queue").fetchone()[0]
        ==1
    )


def test_no_fuzzy_merging_or_generic_apply_url():
    c=db();add(
        c,
        "https://example.com/a",
        "https://example.com/careers/apply",
    );add(
        c,
        "https://example.com/b",
        "https://example.com/careers/apply",
    )
    refresh_canonical_jobs(c);assert (
        c.execute("SELECT COUNT(*) FROM canonical_vacancies").fetchone()[0]
        ==2
    )
    assert (
        resolve_target(c,"https://example.com/careers/apply")
        is None
    )
    assert (
        url_key("https://example.com/jobs/123?utm_source=x")
        ==url_key("https://example.com/jobs/123?utm_source=y")
    )


def test_conflicting_ats_urls_do_not_merge():
    c=db();other="https://job-boards.greenhouse.io/acme/jobs/456"
    add(c,DIRECT,other);add(c,other,other)
    refresh_canonical_jobs(c);assert (
        c.execute("SELECT COUNT(*) FROM canonical_vacancies").fetchone()[0]
        ==2
    )


def test_refresh_respects_caller_transaction():
    c=db();add(c,DIRECT,DIRECT)
    c.execute("BEGIN IMMEDIATE");refresh_canonical_jobs(c)
    assert c.in_transaction
    c.rollback();assert (
        c.execute("SELECT dirty FROM canonical_sync").fetchone()[0]
        ==1
    )
    refresh_canonical_jobs(c);assert not c.in_transaction
