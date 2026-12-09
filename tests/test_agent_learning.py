import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from applypilot.learning.memory import Memory, read_open_issues
from applypilot.learning.reflection import parse_reflection

PROFILE = {"screening_answers": {"Python professional experience": 3,
                                  "Python total experience": 6,
                                  "Require sponsorship": False}}
ISSUE = {"id": "python-professional-experience", "category": "applicant_knowledge",
         "title": "Python professional experience", "detail": "Clarify commercial Python experience."}
MAPPING = {"variant": "Commercial Python development duration", "source_key": "Python professional experience"}


def output(**fields):
    return f"EVIDENCE: confirmation observed\nREFLECTION: {json.dumps(fields)}\nRESULT:APPLIED"


def test_parser_and_bounds():
    assert not parse_reflection("REFLECTION:invalid")["issues"]
    assert not parse_reflection('REFLECTION:{"issues":[{"id":"../bad"}]}')["issues"]
    assert parse_reflection(output(issues=[ISSUE]))["issues"] == [ISSUE]
    assert not parse_reflection(output(mappings=[{"variant": "x" * 301, "source_key": "a"}]))["mappings"]


def test_shared_memory_persists_and_references_current_answers(tmp_path):
    Memory(tmp_path).record(output(mappings=[MAPPING]), "applied", PROFILE)
    context = json.loads(Memory(tmp_path).context(PROFILE))
    assert context["mappings"][0]["source_key"] == MAPPING["source_key"]
    assert "3" not in context["mappings"][0].values()
    assert not json.loads(Memory(tmp_path).context({}))["mappings"]
    assert (tmp_path / "learning" / "MEMORY.md").exists()


def test_no_learning_from_unconfirmed_or_unknown_source(tmp_path):
    memory = Memory(tmp_path)
    memory.record(output(mappings=[MAPPING]), "failed", PROFILE)
    memory.record(output(mappings=[MAPPING]).replace("EVIDENCE:", "NOT_EVIDENCE:"), "applied", PROFILE)
    memory.record(output(mappings=[MAPPING | {"source_key": "invented"}]), "applied", PROFILE)
    assert not json.loads(memory.context(PROFILE))["mappings"]


def test_conflicting_aliases_are_not_retrieved(tmp_path):
    memory = Memory(tmp_path)
    memory.record(output(mappings=[MAPPING]), "applied", PROFILE)
    memory.record(output(mappings=[MAPPING | {"source_key": "Python total experience"}]), "applied", PROFILE)
    assert not json.loads(memory.context(PROFILE))["mappings"]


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
    memory.record(output(resolved=[{"id": ISSUE["id"], "source_key": MAPPING["source_key"]}]),
                  "applied", PROFILE)
    assert not memory.open_issues.exists()
    record(None)
    assert memory.open_issues.exists()
    memory.open_issues.write_text(memory.open_issues.read_text().replace("- [ ]", "- [x]"))
    memory.context(PROFILE)
    assert not memory.open_issues.exists()


def test_cannot_resolve_technical_issue_from_one_success(tmp_path):
    memory = Memory(tmp_path)
    memory.record(output(issues=[ISSUE | {"category": "technical"}]), "failed", PROFILE)
    memory.record(output(resolved=[{"id": ISSUE["id"], "source_key": MAPPING["source_key"]}]), "applied", PROFILE)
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
