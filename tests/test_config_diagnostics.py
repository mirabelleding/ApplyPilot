import pytest

from applypilot.config_validation import (
    ConfigError,
    EmployerRegistry,
    ExecutionSettings,
    ProfileConfig,
    SearchConfig,
    validate_config,
    validate_sources,
)
from applypilot.discovery.results import DiscoveryResult, summarize


def test_config_accepts_custom_fields_without_mutating():
    cfg = {"sites": ["linkedin"], "ats_sources": ["ashby"], "custom": {"x": 1}}
    assert validate_config(cfg, SearchConfig, "searches.yaml") is cfg
    assert (
        validate_sources(["ashby", "greenhouse", "ashby"])
        == ("greenhouse", "ashby")
    )


@pytest.mark.parametrize("data,model", [(
    {"sites": ["greenhouse"]},
    SearchConfig,
),
    (
        {"defaults": {"hours_old": -1}},
        SearchConfig,
    ), ({"queries": [{"query": " "}]}, SearchConfig),
    (
        {"employers": {"../bad": {}}},
        EmployerRegistry,
    ), ({"apply_timeout": 0}, ExecutionSettings),
    (
        {"compensation": {"salary_expectation": 100, "salary_range_min": 200}},
        ProfileConfig,
    )])
def test_invalid_configs(data, model):
    with pytest.raises(ConfigError):
        validate_config(data, model, "config")


def test_no_secret_in_validation_error():
    with pytest.raises(ConfigError) as err:
        validate_config(
            {"portal_credentials": "secret-password"},
            ProfileConfig, "profile.json",
        )
    assert "secret-password" not in str(err.value)


def test_discovery_statuses():
    failed = DiscoveryResult.from_provider(
        "jobspy",
        {"queries": 18, "errors": 18, "failed": 18},
    )
    ok = DiscoveryResult.from_provider("ashby", {"attempted": 1, "new": 0})
    partial = DiscoveryResult.from_provider(
        "smartextract",
        {"total": 2, "passed": 1, "failed": 0, "errors": 1},
    )
    assert (
        (failed.status, ok.status, partial.status)
        == ("failed", "ok", "partial")
    )
    assert summarize([failed])["status"] == "failed"
    assert summarize([ok, failed])["status"] == "partial"
