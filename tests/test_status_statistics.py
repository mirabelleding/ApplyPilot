from applypilot_lab.vacancies.storage import repository

"""Regression tests for dynamic application status reporting."""
import sqlite3

import pytest
from applypilot_lab.runtime import config
from applypilot_lab.vacancies import canonical
from applypilot_lab.vacancies import storage as database


@pytest.fixture
def status_db(monkeypatch):
    monkeypatch.setattr(
        config,
        "load_search_config",
        lambda: {"exclude_employers": ["Excluded Employer"]},
    )
    # Isolate reporting from canonical identity construction. The view mirrors
    # the production queue: one representative per active canonical vacancy.
    monkeypatch.setattr(
        canonical,
        "refresh_canonical_jobs",
        lambda conn: None,
    )
    monkeypatch.setattr(repository, "TAILOR_RESUME", False)
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE jobs (
            url TEXT PRIMARY KEY, site TEXT, employer TEXT, detail_scraped_at TEXT,
            full_description TEXT, detail_error TEXT, fit_score INTEGER,
            applied_at TEXT, tailored_resume_path TEXT, tailor_attempts INTEGER,
            cover_letter_path TEXT, cover_attempts INTEGER,
            apply_status TEXT, apply_attempts INTEGER
        );
        CREATE TABLE canonical_vacancies (
            canonical_id TEXT PRIMARY KEY, representative_url TEXT, is_active INTEGER, alias_count INTEGER
        );
        CREATE TABLE job_aliases (
            url TEXT PRIMARY KEY, canonical_id TEXT NOT NULL
        );
        CREATE VIEW jobs_work_queue AS
            SELECT j.*, c.canonical_id FROM jobs j JOIN canonical_vacancies c
            ON j.url = c.representative_url WHERE c.is_active = 1;
    """)
    rows = [
        ("ready7", 7, None, None, None, 0),
        ("ready9", 9, None, None, "resume.pdf", 0),
        ("low_score", 6, None, None, None, 0),
        ("unscored", None, None, None, None, 0),
        ("failed", 9, "failed", None, None, 1),
        ("dry_run", 9, "dry_run", None, None, 0),
        ("manual", 9, "manual", None, None, 0),
        ("human", 9, "human_required", None, None, 0),
        ("new_status", 9, "custom_status", None, None, 0),
        ("applied", 9, "applied", "2026-12-01", None, 0),
        ("legacy_applied", 9, None, "2026-12-01", None, 0),
        ("inactive", 9, None, None, None, 0),
        ("alias", 9, None, None, None, 0),
        ("reset", 8, None, None, None, 99),
    ]
    conn.executemany("""
        INSERT INTO jobs (url, fit_score, apply_status, applied_at,
                          tailored_resume_path, apply_attempts, full_description)
        VALUES (?, ?, ?, ?, ?, ?, 'description')
    """, rows)
    conn.executemany(
        "INSERT INTO canonical_vacancies VALUES (?, ?, ?, ?)",
        [(
            row[0],
            row[0],
            int(row[0] != "inactive"),
            2 if row[0] == "ready9" else 1,
        )
         for row in rows if row[0] != "alias"],
    )
    conn.executemany(
        "INSERT INTO job_aliases VALUES (?, ?)",
        [(row[0], "ready9" if row[0] == "alias" else row[0])
         for row in rows],
    )
    yield conn
    conn.close()


def test_dynamic_application_counts(status_db):
    stats = database.get_stats(status_db)
    assert stats["application_counts"] == {
        "applied": 1,
        "custom_status": 1,
        "dry_run": 1,
        "failed": 1,
        "human_required": 1,
        "manual": 1,
    }
    assert stats["human_required"] == 1
    assert stats["manual"] == 1
    assert stats["applied"] == 2  # Preserve the legacy timestamp-based statistic.


@pytest.mark.parametrize(
    "threshold,expected",
    [(6, 4), (7, 3), (8, 2), (9, 1), (10, 0)],
)
def test_ready_to_apply_threshold(status_db, threshold, expected):
    assert (
        database.get_stats(status_db, min_score=threshold)["ready_to_apply"]
        == expected
    )


def test_default_threshold(status_db):
    assert (
        database.get_stats(status_db)
        == database.get_stats(status_db, min_score=7)
    )


def test_tailoring_requirement(status_db, monkeypatch):
    monkeypatch.setattr(repository, "TAILOR_RESUME", True)
    assert database.get_stats(status_db)["ready_to_apply"] == 1
    assert (
        database.get_stats(status_db, min_score=10)["ready_to_apply"]
        == 0
    )


def test_pending_tailoring_threshold(status_db):
    assert database.get_stats(
        status_db,
        min_score=8,
    )["untailored_eligible"] == (
        (
            database.get_stats(status_db, min_score=7)["untailored_eligible"]
            - 1
        )
    )


def test_reset_reflected_immediately(status_db):
    status_db.execute(
        "UPDATE jobs SET apply_status = NULL WHERE apply_status = 'human_required'",
    )
    stats = database.get_stats(status_db)
    assert "human_required" not in stats["application_counts"]
    assert stats["human_required"] == 0
    assert stats["ready_to_apply"] == 4


def test_employer_exclusion_through_alias(status_db):
    status_db.execute(
        "UPDATE jobs SET employer = ? WHERE url = ?",
        ("Excluded Employer", "alias"),
    )
    stats = database.get_stats(status_db)

    assert stats["excluded_by_employer"] == 1
    assert stats["ready_to_apply"] == 2
    assert stats["total"] == 14
