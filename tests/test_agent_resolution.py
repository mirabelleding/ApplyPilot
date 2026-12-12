import json

import pytest
import typer

from applypilot_lab.runtime import config
from applypilot_lab.automation.learning.memory import Memory
from applypilot_lab.automation.learning.resolve import _proposal, resolve_interactively

ISSUE = {
    "id": "notice-period",
    "category": "applicant_knowledge",
    "title": "Notice period",
    "detail": "Required employment notice period.",
}
PROFILE = {"screening_answers": {}}
UPDATED = "# Applicant Knowledge\n\n- Notice period: two weeks.\n"


def prepare(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "load_profile", lambda: PROFILE)
    memory = Memory(tmp_path)
    memory.record(
        "REFLECTION: " + json.dumps({"issues": [ISSUE]}),
        "failed", PROFILE,
    )

    return memory


def proposal(_):
    return json.dumps({
        "knowledge": UPDATED,
        "resolved": [ISSUE["id"]],
        "followups": [],
    })


def test_interactive_confirmation(tmp_path, monkeypatch):
    memory = prepare(tmp_path, monkeypatch)
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: "Two weeks")
    monkeypatch.setattr(typer, "confirm", lambda *a, **k: True)
    resolve_interactively(memory, ask=proposal)
    assert memory.read_knowledge() == UPDATED
    assert not memory.open_issues.exists()


def test_decline_does_not_save(tmp_path, monkeypatch):
    memory = prepare(tmp_path, monkeypatch)
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: "Two weeks")
    monkeypatch.setattr(typer, "confirm", lambda *a, **k: False)
    resolve_interactively(memory, ask=proposal)
    assert not memory.knowledge.exists()
    assert memory.open_issues.exists()


def test_quit_does_not_call_model(tmp_path, monkeypatch):
    memory = prepare(tmp_path, monkeypatch)
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: "/quit")
    resolve_interactively(
        memory,
        ask=lambda _: pytest.fail("Should not call model"),
    )
    assert not memory.knowledge.exists()
    assert memory.open_issues.exists()


def test_proposal_cannot_close_unanswered_issue():
    with pytest.raises(ValueError):
        _proposal("# Applicant Knowledge\n", {}, [], proposal)


def test_stale_knowledge_cannot_be_overwritten(tmp_path, monkeypatch):
    memory = prepare(tmp_path, monkeypatch)
    original, issues = memory.resolution_snapshot(PROFILE)
    memory.knowledge.write_text("# Applicant Knowledge\n- New fact.\n")

    with pytest.raises(ValueError):
        memory.commit_resolution(
            PROFILE, original, UPDATED,
            issues,
            [ISSUE["id"]],
        )

    assert "New fact" in memory.read_knowledge()
    assert memory.open_issues.exists()


def test_reopened_issue_is_not_closed_by_stale_snapshot(tmp_path, monkeypatch):
    memory = prepare(tmp_path, monkeypatch)
    original, issues = memory.resolution_snapshot(PROFILE)
    memory.record(
        "REFLECTION: " + json.dumps({"issues": [ISSUE]}),
        "failed", PROFILE,
    )
    assert (
        memory.commit_resolution(
            PROFILE, original, UPDATED,
            issues,
            [ISSUE["id"]],
        )
        == 0
    )
    assert memory.open_issues.exists()


def test_followup_resolves_after_clarification(tmp_path, monkeypatch):
    memory = prepare(tmp_path, monkeypatch)
    responses = iter(["Two", "Weeks"])
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: next(responses))
    monkeypatch.setattr(typer, "confirm", lambda *a, **k: True)
    calls = []

    def ask(prompt):
        calls.append(prompt)

        if len(calls) == 1:
            return json.dumps({
                "knowledge": "# Applicant Knowledge\n",
                "resolved": [],
                "followups": [{"id": ISSUE["id"], "question": "What unit?"}],
            })

        assert "Weeks" in prompt

        return proposal(prompt)

    resolve_interactively(memory, ask=ask)
    assert memory.read_knowledge() == UPDATED
    assert not memory.open_issues.exists()
