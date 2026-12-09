import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from applypilot.learning.memory import Memory, read_open_issues
from applypilot.learning.reflection import parse_reflection

PROFILE = {"portal_credentials": {"email": "applicant@example.com", "password": "test-only"},
           "screening_answers": {"Python professional experience": 3,
                                 "Python total experience": 6,
                                 "Require sponsorship": False}}
ISSUE = {"id": "python-professional-experience", "category": "applicant_knowledge",
         "title": "Python professional experience", "detail": "Clarify commercial Python experience."}
ACCOUNT = {"portal_id": "https://example.wd1.myworkdayjobs.com/tenant", "employer": "Example",
           "event": "registered"}


def output(**fields):
    return f"EVIDENCE: confirmation observed\nREFLECTION: {json.dumps(fields)}\nRESULT:APPLIED"


def test_parser_and_bounds():
    assert not parse_reflection("REFLECTION:invalid")["issues"]
    assert not parse_reflection('REFLECTION:{"issues":[{"id":"../bad"}]}')["issues"]
    assert parse_reflection(output(issues=[ISSUE]))["issues"] == [ISSUE]
    assert "mappings" not in parse_reflection(output(mappings=[{}]))
    assert "resolved" not in parse_reflection(output(resolved=[{}]))
    for invalid in ("https://user:password@example.com", "https://example.com?token=secret",
                    "http://example.com", "https://example.com/#secret"):
        assert not parse_reflection(output(accounts=[ACCOUNT | {"portal_id": invalid}]))["accounts"]


def test_accounts_persist_across_outcomes_and_identities(tmp_path):
    memory = Memory(tmp_path)
    memory.record(output(accounts=[ACCOUNT]), "needs_review:missing_screening_answer", PROFILE)
    memory.record(output(accounts=[ACCOUNT | {"event": "login_confirmed"}]), "failed", PROFILE)
    memory.record(output(accounts=[ACCOUNT | {"event": "login_failed"}]), "failed", PROFILE)
    memory.record(output(accounts=[ACCOUNT | {"event": "verification_pending"}]), "human_required:email_verification", PROFILE)
    context = json.loads(Memory(tmp_path).context(PROFILE))
    assert len(context["accounts"]) == 1
    assert context["accounts"][0]["status"] == "confirmed"
    assert context["accounts"][0]["last_login_at"]
    assert context["accounts"][0]["created_at"]
    assert not json.loads(memory.context({}))["accounts"]
    assert not json.loads(memory.context(PROFILE | {"portal_credentials": {"email": "other@example.com"}}))["accounts"]
    assert "test-only" not in memory.memory.read_text()
    assert ACCOUNT["portal_id"] in Memory(tmp_path).context(PROFILE)
    assert ACCOUNT["portal_id"] in memory.memory.read_text()


def test_unknown_failed_login_does_not_create_account(tmp_path):
    memory = Memory(tmp_path)
    memory.record(output(accounts=[ACCOUNT | {"event": "login_failed"}]), "failed", PROFILE)
    assert not json.loads(memory.context(PROFILE))["accounts"]


def test_tenant_isolation_and_job_relevance(tmp_path):
    memory = Memory(tmp_path)
    other = ACCOUNT | {"portal_id": "https://other.wd1.myworkdayjobs.com/tenant", "employer": "Other"}
    tenant = ACCOUNT | {"portal_id": ACCOUNT["portal_id"] + "-other"}
    memory.record(output(accounts=[ACCOUNT, other, tenant]), "dry_run", PROFILE, dry_run=True)
    accounts = json.loads(memory.context(PROFILE, {"url": other["portal_id"] + "/job/123"}))["accounts"]
    assert len(accounts) == 3
    assert accounts[0]["portal_id"] == other["portal_id"]


def test_lessons_require_success(tmp_path):
    memory = Memory(tmp_path)
    lesson = {"category": "form_validation", "observation": "A mandatory field has a numeric format."}
    memory.record(output(lessons=[lesson]), "failed", PROFILE)
    assert not json.loads(memory.context(PROFILE))["lessons"]
    memory.record(output(lessons=[lesson]), "applied", PROFILE)
    assert json.loads(memory.context(PROFILE))["lessons"][0]["observation"] == lesson["observation"]


def test_issue_lifecycle_concurrent_workers(tmp_path):
    def record(_):
        Memory(tmp_path).record(output(issues=[ISSUE]), "needs_review:missing_screening_answer", PROFILE)

    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(record, range(12)))

    memory = Memory(tmp_path)
    assert "observations: 12" in memory.open_issues.read_text()
    assert len(json.loads(memory.context(PROFILE))["open_issues"]) == 1
    memory.open_issues.unlink()
    memory.context(PROFILE)
    assert memory.open_issues.exists()
    original, issues = memory.resolution_snapshot(PROFILE)
    assert memory.commit_resolution(PROFILE, original, "# Applicant Knowledge\n- Three years of commercial Python.\n",
                                    issues, [ISSUE["id"]]) == 1
    assert not memory.open_issues.exists()
    assert "Three years" in memory.read_knowledge()
    record(None)
    assert memory.open_issues.exists()
    memory.open_issues.write_text(memory.open_issues.read_text().replace("- [ ]", "- [x]"))
    memory.context(PROFILE)
    assert not memory.open_issues.exists()


def test_cannot_resolve_technical_issue_interactively(tmp_path):
    memory = Memory(tmp_path)
    memory.record(output(issues=[ISSUE | {"category": "technical"}]), "failed", PROFILE)
    _, issues = memory.resolution_snapshot(PROFILE)
    assert not issues
    assert memory.open_issues.exists()


def test_legacy_migration_and_cli_view(tmp_path, monkeypatch):
    from applypilot import config

    monkeypatch.setattr(config, "APP_DIR", tmp_path)
    old = tmp_path / "pending_questions.json"
    old.write_text(json.dumps([{"question": "Legacy literal question?", "options": []}]))
    memory = Memory(tmp_path)
    memory.context(PROFILE)
    assert not old.exists()
    assert "Previously unresolved screening knowledge" in read_open_issues()
    assert "Legacy literal question?" not in read_open_issues()

    with sqlite3.connect(memory.database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM legacy_questions").fetchone()[0] == 1

    memory.context(PROFILE)
    assert "observations: 1" in read_open_issues()


def test_malformed_legacy_retained(tmp_path):
    old = tmp_path / "pending_questions.json"
    old.write_text("invalid")
    Memory(tmp_path).context(PROFILE)
    assert old.exists()


def test_missing_reflection_not_silent(tmp_path):
    memory = Memory(tmp_path)
    memory.record("", "needs_review:missing_screening_answer", PROFILE)
    assert "Unidentified screening knowledge gap" in memory.open_issues.read_text()

    with sqlite3.connect(memory.database) as connection:
        payload = json.loads(connection.execute("SELECT payload FROM reflections").fetchone()[0])

    assert "no agent conclusion" in payload["conclusion"]
