import json

import pytest
import typer

from applypilot_lab.runtime import config
from applypilot_lab.automation.learning.resolve import _group_issues, resolve_interactively

ISSUES = [
    {
        "id": "go-experience",
        "title": "Go experience",
        "detail": "Go duration",
        "category": "applicant_knowledge",
    },
    {
        "id": "go-production",
        "title": "Production Go",
        "detail": "Production experience",
        "category": "applicant_knowledge",
    },
    {
        "id": "notice-period",
        "title": "Notice period",
        "detail": "Notice duration",
        "category": "applicant_knowledge",
    },
]
GROUPS = [
    {
        "title": "Go experience",
        "question": "Describe Go experience and production use.",
        "issue_ids": ["go-experience", "go-production"],
    },
    {
        "title": "Notice period",
        "question": "How much notice?",
        "issue_ids": ["notice-period"],
    },
]


def test_groups_cover_all_issues():
    assert (
        _group_issues(ISSUES, lambda _: json.dumps({"groups": GROUPS[::-1]}))
        == GROUPS
    )


@pytest.mark.parametrize("groups", [
    GROUPS[:1],
    GROUPS + [GROUPS[0]],
    [{**GROUPS[0], "issue_ids": ["invented"]}, GROUPS[1]],
    [{**GROUPS[0], "issue_ids": ["go-experience", "go-experience"]}, GROUPS[1]],
    [{**GROUPS[0], "question": ""}, GROUPS[1]],
])
def test_invalid_groups_fall_back_to_individual_questions(groups):
    result = _group_issues(ISSUES, lambda _: json.dumps({"groups": groups}))
    assert (
        [group["issue_ids"] for group in result]
        == [[issue["id"]] for issue in ISSUES]
    )


def test_single_issue_needs_no_grouping_call():
    assert (
        _group_issues(
            ISSUES[:1],
            lambda _: pytest.fail("Unexpected model call"),
        )[0]["issue_ids"]
        == ["go-experience"]
    )


class FakeMemory:
    def __init__(self):
        self.committed = None

    def resolution_snapshot(self, profile):
        return "# Applicant Knowledge\n", ISSUES

    def commit_resolution(self, profile, original, updated, snapshot, resolved):
        assert snapshot == ISSUES
        self.committed = (updated, resolved)

        return len(resolved)


def test_group_answer_can_resolve_only_one_member_and_skip_other_group(
    monkeypatch,
):
    memory = FakeMemory()
    monkeypatch.setattr(
        config, "load_profile",
        lambda: {"screening_answers": {}},
    )
    responses = iter(["One year", "/skip"])
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: next(responses))
    monkeypatch.setattr(typer, "confirm", lambda *a, **k: True)
    calls = []

    def ask(prompt):
        calls.append(prompt)

        if len(calls) == 1:
            return json.dumps({"groups": GROUPS})

        data = json.loads(prompt.split("DATA:\n", 1)[1])
        assert (
            [entry["id"] for entry in data["answers"]]
            == ["go-experience", "go-production"]
        )
        assert all(entry["answer"] == "One year" for entry in data["answers"])
        assert all(
            entry["group_question"] == GROUPS[0]["question"]
            for entry in data["answers"]
        )

        return json.dumps({
            "knowledge": "# Applicant Knowledge\n- One year of Go.\n",
            "resolved": ["go-experience"],
            "followups": [],
        })

    resolve_interactively(memory, ask=ask)
    assert (
        memory.committed
        == ("# Applicant Knowledge\n- One year of Go.\n", ["go-experience"])
    )


def test_grouped_quit_does_not_commit(monkeypatch):
    memory = FakeMemory()
    monkeypatch.setattr(
        config, "load_profile",
        lambda: {"screening_answers": {}},
    )
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: "/quit")
    calls = []

    def ask(prompt):
        calls.append(prompt)

        return json.dumps({"groups": GROUPS})

    resolve_interactively(memory, ask=ask)
    assert len(calls) == 1
    assert memory.committed is None


def test_related_issue_count_is_shown_only_for_grouped_questions(
    monkeypatch,
    capsys,
):
    memory = FakeMemory()
    monkeypatch.setattr(
        config, "load_profile",
        lambda: {"screening_answers": {}},
    )
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: "/skip")
    styles = []
    secho = typer.secho

    def styled_output(message, **kwargs):
        styles.append((message, kwargs))
        secho(message, **kwargs)

    monkeypatch.setattr(typer, "secho", styled_output)
    resolve_interactively(memory, ask=lambda _: json.dumps({"groups": GROUPS}))
    output = capsys.readouterr().out
    assert output.count("2 issues related") == 1
    assert "1 issues related" not in output
    assert styles == [("2 issues related", {"italic": True, "dim": True})]
    assert memory.committed is None
