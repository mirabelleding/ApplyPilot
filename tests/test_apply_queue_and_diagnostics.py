"""Regressions for queue acquisition and explicit diagnostic exports."""
from pathlib import Path

import pytest
from applypilot_lab.automation.apply import management
from applypilot_lab.automation.apply.execution import scheduling
from applypilot_lab.runtime import config
from applypilot_lab.vacancies import storage as database


def test_previously_manual_domain_is_acquired(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "TAILOR_RESUME", False)
    monkeypatch.setenv("APPLYPILOT_GMAIL_ENABLED", "false")
    path = tmp_path / "jobs.db"
    conn = database.init_db(path)
    monkeypatch.setattr(scheduling, "get_connection", lambda: conn)
    tcs = "https://ibegin.tcsapps.com/careers/job/123"
    legacy = "https://ibegin.tcsapps.com/careers/job/456"
    other = "https://jobs.example.invalid/careers/job/789"

    try:
        conn.executemany("""
            INSERT INTO jobs (url, application_url, title, site, fit_score,
                              full_description, apply_status)
            VALUES (?, ?, 'Developer', 'Test', 8, 'Synthetic job', ?)
        """, [(tcs, tcs, None), (legacy, legacy, "manual"), (other, other, None)])
        conn.commit()
        job = scheduling.acquire_job(target_url=tcs)
        assert job is not None and job["url"] == tcs
        scheduling.mark_result(tcs, "applied")
        next_job = scheduling.acquire_job()
        assert next_job is not None and next_job["url"] == other
        assert conn.execute(
            "SELECT apply_status FROM jobs WHERE url = ?",
            (legacy,),
        ).fetchone()[0] == "manual"

    finally:
        conn.close()


def test_diagnostic_export_omits_password_and_restores_claim(
    monkeypatch,
    tmp_path,
):
    job = {
        "url": "https://example.invalid/job",
        "title": "../Unsafe/title",
        "site": "../Test/site",
    }
    profile = {
        "portal_credentials": {
            "email": "example@example.invalid",
            "password": "test-secret-password",
        },
    }
    released = []
    monkeypatch.setattr(
        management, "acquire_job",
        lambda **kwargs: job,
    )
    monkeypatch.setattr(
        management,
        "release_quota_job",
        released.append,
    )
    monkeypatch.setattr(config, "APP_DIR", tmp_path)
    monkeypatch.setattr(config, "LOG_DIR", tmp_path)
    monkeypatch.setattr(config, "ensure_dirs", lambda: None)
    monkeypatch.setattr(config, "load_profile", lambda: profile)
    monkeypatch.setattr(
        management, "_make_mcp_config",
        lambda port: {},
    )

    def build_prompt(**kwargs):
        assert (
            kwargs["profile"]["portal_credentials"]["password"]
            == ""
        )
        assert kwargs["dry_run"] is True

        return "A repeated value: test-secret-password"

    monkeypatch.setattr(
        management.prompt_mod, "build_prompt", build_prompt,
    )
    path = management.gen_prompt(job["url"], dry_run=True)
    assert isinstance(path, Path) and path.parent == tmp_path
    assert (
        "test-secret-password"
        not in path.read_text(encoding="utf-8")
    )
    assert (
        profile["portal_credentials"]["password"]
        == "test-secret-password"
    )
    assert released == [job]

    def fail(**kwargs):
        raise RuntimeError("synthetic build failure")

    monkeypatch.setattr(management.prompt_mod, "build_prompt", fail)
    with pytest.raises(RuntimeError, match="synthetic build failure"):
        management.gen_prompt(job["url"])
    assert released == [job, job]
