from applypilot_lab.runtime import config
from applypilot_lab.runtime.config.paths import ensure_dirs


def test_ensure_dirs_does_not_create_optional_document_dirs(
    tmp_path,
    monkeypatch,
):
    for key, name in {
        "APP_DIR": "",
        "DB_DIR": "db",
        "SETTINGS_DIR": "settings",
        "LOG_DIR": "logs",
        "CHROME_WORKER_DIR": "chrome-workers",
        "APPLY_WORKER_DIR": "apply-workers",
        "REVIEW_DIR": "reviews",
        "GMAIL_DIR": "gmail",
        "TAILORED_DIR": "tailored_resumes",
        "COVER_LETTER_DIR": "cover_letters",
    }.items():
        monkeypatch.setattr(config, key, tmp_path / name)
    ensure_dirs()
    assert (tmp_path / "db").is_dir()
    assert (tmp_path / "settings").is_dir()
    assert not (tmp_path / "tailored_resumes").exists()
    assert not (tmp_path / "cover_letters").exists()


def test_memory_database_location(tmp_path):
    from applypilot_lab.automation.learning.memory import Memory
    assert Memory(tmp_path).database == tmp_path / "db" / "memory.db"
