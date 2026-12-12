import sqlite3
from datetime import datetime, timezone

from applypilot_lab.vacancies.discovery.ats.freshness import (
    fresh_enough,
    init_board_health,
    reconcile_snapshot,
    record_health,
    timestamp,
)
from applypilot_lab.vacancies.discovery.locations import location_matches


def test_country_aware_remote():
    cfg = {
        "ats_remote_countries": ["Canada"],
        "location_accept": ["Toronto", "Remote"],
        "location_reject_non_remote": ["US"],
    }

    for loc in (
        "Remote - Canada", "Toronto | Remote",
        "Remote - Canada and United States",
        "Worldwide", "North America Remote", "Toronto Hybrid",
    ):
        assert location_matches(loc, cfg), loc

    for loc in (
        "Remote US",
        "Remote - California",
        "Remote Australia", "Remote",
        "Remote except Canada",
        "Remote Canada - US only",
        "Hybrid San Francisco",
    ):
        assert not location_matches(loc, cfg), loc
    assert location_matches(
        "Remote",
        {**cfg, "ats_allow_unscoped_remote": True},
    )


def test_provider_timestamps():
    assert timestamp(1700000000000) == "2023-11-14T22:13:20+00:00"
    assert (
        timestamp("2026-12-01T00:00:00Z")
        == "2026-12-01T00:00:00+00:00"
    )
    assert timestamp("2026-12-01") is None
    assert fresh_enough({}, 24)
    assert not fresh_enough(
        {"posted_at":"2026-12-01T00:00:00+00:00"},
        24,
        datetime(2026,12,3,tzinfo=timezone.utc),
    )


def test_snapshot_lifecycle_and_failure(tmp_path):
    conn = sqlite3.connect(tmp_path/'test.db')
    conn.execute("""CREATE TABLE jobs (url TEXT PRIMARY KEY,title,description,location,site,strategy,discovered_at,employer TEXT,
        full_description,application_url,detail_scraped_at,ats_provider,ats_board,ats_job_key,posted_at,
        source_updated_at,last_seen_at,last_checked_at,source_content_hash,is_active INTEGER DEFAULT 1,
        ats_missing_count INTEGER DEFAULT 0, closed_at, fit_score, tailored_resume_path)""")
    init_board_health(conn);conn.commit()
    j = {
        "url":"https://boards.greenhouse.io/acme/jobs/123",
        "application_url":"https://job-boards.greenhouse.io/acme/jobs/123",
        "title":"Engineer",
        "full_description":"first",
        "location":"Toronto",
    }
    def crawl(rows, matches): return reconcile_snapshot(
        conn, rows, matches,
        "Acme", "greenhouse", "acme",
    )
    assert crawl([j],[j]) == (1,0)
    assert crawl([j],[]) == (0,0)  # filtering must not close
    assert (
        conn.execute("SELECT is_active, ats_missing_count FROM jobs").fetchone()
        == (1,0)
    )
    assert crawl([],[]) == (0,0)
    record_health(
        conn, "greenhouse", "acme",
        "Acme",
        error="HTTP 429",
    );conn.commit()
    assert (
        conn.execute("SELECT is_active, ats_missing_count FROM jobs").fetchone()
        == (1,1)
    )
    assert crawl([],[]) == (0,0)
    assert (
        conn.execute("SELECT is_active, ats_missing_count FROM jobs").fetchone()
        == (0,2)
    )
    assert crawl([j],[j]) == (0,1)
    assert (
        conn.execute(
            "SELECT is_active, ats_missing_count, closed_at FROM jobs",
        ).fetchone()
        == (1,0,None)
    )
    assert (
        conn.execute(
            "SELECT consecutive_failures FROM ats_board_health",
        ).fetchone()[0]
        == 0
    )
