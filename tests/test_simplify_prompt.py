import importlib.util

import dotenv
import pytest
from applypilot_lab.automation.apply.prompt import builder as prompt
from applypilot_lab.runtime import config


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, False),
        ("true", True),
        ("false", False),
        (" TRUE ", True),
    ],
)
def test_simplify_configuration(
    monkeypatch,
    tmp_path,
    value,
    expected,
):
    monkeypatch.setenv("APPLYPILOT_DIR", str(tmp_path))
    monkeypatch.delenv("APPLYPILOT_SIMPLIFY_ENABLED", raising=False)
    monkeypatch.setenv("APPLYPILOT_TAILOR_RESUME", "true")
    monkeypatch.setattr(
        dotenv, "load_dotenv",
        lambda *args, **kwargs: None,
    )

    if value is not None:
        monkeypatch.setenv("APPLYPILOT_SIMPLIFY_ENABLED", value)

    spec = importlib.util.spec_from_file_location(
        "config_test", config.__file__,
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.SIMPLIFY_ENABLED is expected


def test_simplify_invalid_configuration(monkeypatch, tmp_path):
    monkeypatch.setenv("APPLYPILOT_DIR", str(tmp_path))
    monkeypatch.setenv("APPLYPILOT_SIMPLIFY_ENABLED", "yes")
    monkeypatch.setenv("APPLYPILOT_TAILOR_RESUME", "true")
    monkeypatch.setattr(
        dotenv, "load_dotenv",
        lambda *args, **kwargs: None,
    )
    spec = importlib.util.spec_from_file_location(
        "config_test", config.__file__,
    )
    module = importlib.util.module_from_spec(spec)

    with pytest.raises(
        ValueError,
        match="APPLYPILOT_SIMPLIFY_ENABLED must be true or false",
    ):
        spec.loader.exec_module(module)


def test_simplify_configuration_from_dotenv(monkeypatch, tmp_path):
    monkeypatch.setenv("APPLYPILOT_DIR", str(tmp_path))
    monkeypatch.delenv("APPLYPILOT_SIMPLIFY_ENABLED", raising=False)
    monkeypatch.setenv("APPLYPILOT_TAILOR_RESUME", "true")
    (tmp_path / "settings").mkdir(parents=True, exist_ok=True)
    (tmp_path / "settings" / ".env").write_text(
        "APPLYPILOT_SIMPLIFY_ENABLED=true\n",
        encoding="utf-8",
    )
    spec = importlib.util.spec_from_file_location(
        "config_test", config.__file__,
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.SIMPLIFY_ENABLED is True


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("dry_run", [False, True])
def test_prompt_selects_completion_workflow(
    monkeypatch,
    tmp_path,
    enabled,
    dry_run,
):
    monkeypatch.setattr(config, "SIMPLIFY_ENABLED", enabled)
    monkeypatch.setattr(config, "load_search_config", lambda: {})
    monkeypatch.setattr(config, "load_blocked_sso", lambda: [])
    monkeypatch.setattr(prompt, "load_agent_context", lambda *_: "{}")
    monkeypatch.setattr(
        prompt,
        "load_applicant_knowledge",
        lambda: "",
    )
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n")
    job = {
        "title": "Software Engineer",
        "url": "https://example.com/job",
        "tailored_resume_path": str(resume),
    }
    profile = {
        "personal": {
            "full_name": "Example Applicant",
            "email": "applicant@example.com",
            "phone": "5550100",
        },
        "work_authorization": {},
        "compensation": {"salary_expectation": 100000},
    }
    text = prompt.build_prompt(
        job, "Resume text",
        worker_dir=tmp_path / "worker",
        dry_run=dry_run,
        profile=profile,
    )
    assert "== FORM COMPLETION POLICY ==" in text
    assert "Complete ONLY outstanding mandatory fields" in text
    assert (
        "Do not verify, audit, compare, rewrite or reconstruct"
        in text
    )
    assert "Once readiness is established, proceed directly" in text
    assert "without a separate audit" in text
    assert "Preserve existing attachments" in text
    assert (
        "Do not generate, tailor, rename, reconstruct or convert documents"
        in text
    )
    assert (
        "only to meet" in text
        and "an explicit mandatory employer requirement" in text
    )
    assert "Do not manufacture a new document" in text
    assert "If identity\n  cannot be established" not in text
    assert "PRIMARY AUTOFILL AND COMPLETION" not in text

    if dry_run:
        assert "DRY RUN: Never trigger final submission" in text
        assert "NORMAL MODE: Submit" not in text

    else:
        assert (
            "NORMAL MODE: Submit only when permitted and authorized"
            in text
        )
        assert "DRY RUN: Never trigger final submission" not in text

    if enabled:
        assert "== SIMPLIFY AUTOFILL ==" in text
        assert "simplify/autofill" in text
        assert "SIMPLIFY:<STATUS>" in text
        assert "Autofill This Page" in text
        assert "submission-readiness control" in text
        assert (
            "screenshot is mandatory before native completion"
            in text
        )
        assert (
            "If visual readiness is established, follow step 2"
            in text
        )
        assert "== NATIVE FORM COMPLETION ==" not in text

    else:
        assert "== NATIVE FORM COMPLETION ==" in text
        assert "simplify" not in text.casefold()
        assert "Autofill This Page" not in text
        assert "browser_wait_for" not in text
