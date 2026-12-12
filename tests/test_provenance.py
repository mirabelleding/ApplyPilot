"""Source revision detection for checkouts and installed distributions."""
import json
import subprocess
from importlib.metadata import PackageNotFoundError
from types import SimpleNamespace

import pytest
from applypilot_lab.runtime.infrastructure import provenance

COMMIT = "a" * 40


def metadata(monkeypatch, data):
    def distribution(name):
        assert name == "applypilot-laboratoire"

        return SimpleNamespace(read_text=lambda filename: data)

    monkeypatch.setattr(provenance, "distribution", distribution)


@pytest.mark.parametrize(
    "data, expected",
    [
        (
            json.dumps({
                "vcs_info": {"vcs": "git", "commit_id": COMMIT},
            }),
            COMMIT,
        ),
        (
            json.dumps({
                "vcs_info": {"vcs": "git", "commit_id": "B" * 64},
            }),
            "b" * 64,
        ),
        (
            json.dumps({
                "vcs_info": {"vcs": "git", "commit_id": "main"},
            }),
            None,
        ),
        (
            json.dumps({
                "vcs_info": {"vcs": "svn", "commit_id": COMMIT},
            }),
            None,
        ),
        (json.dumps({"dir_info": {"editable": True}}), None),
        (json.dumps({"vcs_info": []}), None),
        ("[]", None),
        ("not JSON", None),
        (None, None),
    ],
)
def test_installed_commit(monkeypatch, data, expected):
    metadata(monkeypatch, data)
    assert provenance.installed_git_commit() == expected


def test_missing_distribution(monkeypatch):
    def missing(name):
        raise PackageNotFoundError(name)

    monkeypatch.setattr(provenance, "distribution", missing)
    assert provenance.installed_git_commit() is None


def test_checkout_version(tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", *args],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    git("init")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Test")
    source = tmp_path / "source.py"
    source.write_text("pass\n", encoding="utf-8")
    git("add", "source.py")
    git("commit", "-m", "initial")
    commit = git("rev-parse", "HEAD")
    assert provenance.checkout_git_version(tmp_path) == commit
    source.write_text("# changed\n", encoding="utf-8")
    assert (
        provenance.checkout_git_version(tmp_path)
        == f"{commit}-dirty"
    )
    git("restore", "source.py")
    (tmp_path / "new.py").touch()
    assert (
        provenance.checkout_git_version(tmp_path)
        == f"{commit}-dirty"
    )


def test_source_checkout_precedes_metadata(monkeypatch, tmp_path):
    source = (
        (
            tmp_path / "src" / "applypilot_lab" / "runtime"
            / "infrastructure"
        )
        / "provenance.py"
    )
    monkeypatch.setattr(provenance, "__file__", str(source))
    monkeypatch.setattr(
        provenance,
        "installed_git_commit",
        lambda: COMMIT,
    )
    assert provenance.git_version() == COMMIT
    # A Git worktree has a .git file rather than a directory.
    (tmp_path / ".git").touch()
    monkeypatch.setattr(
        provenance,
        "checkout_git_version",
        lambda root: "b" * 40,
    )
    assert provenance.git_version() == "b" * 40
    monkeypatch.setattr(
        provenance,
        "checkout_git_version",
        lambda root: None,
    )
    assert provenance.git_version() is None
