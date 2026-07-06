"""Unit tests for the modular diagnostics / health-check utility.

Each check is exercised in isolation with ITS OWN external boundary mocked
(the environment mapping, the network opener, the import callable). The
module's aggregation logic (``run_all_checks``) is NEVER mocked — it is run
for real against real check functions so the summary reflects the product,
not a fake.
"""

import pytest

from diagnostics import (
    CheckResult,
    Summary,
    check_api_key,
    check_dependency,
    check_env_var,
    check_network,
    run_all_checks,
)


# --------------------------------------------------------------------------
# check_env_var
# --------------------------------------------------------------------------
def test_env_var_present_passes():
    result = check_env_var("TRIP_REGION", env={"TRIP_REGION": "eu-west"})
    assert isinstance(result, CheckResult)
    assert result.name == "env:TRIP_REGION"
    assert result.ok is True, f"expected ok=True, got detail={result.detail!r}"


def test_env_var_missing_fails():
    result = check_env_var("TRIP_REGION", env={})
    assert result.name == "env:TRIP_REGION"
    assert result.ok is False, "missing env var must fail"
    assert "TRIP_REGION" in result.detail


def test_env_var_empty_string_fails():
    # An empty value is as good as missing — the boundary just past presence.
    result = check_env_var("TRIP_REGION", env={"TRIP_REGION": ""})
    assert result.ok is False, "empty env var must fail"


# --------------------------------------------------------------------------
# check_api_key
# --------------------------------------------------------------------------
def test_api_key_present_passes():
    result = check_api_key("OPENAI_API_KEY", env={"OPENAI_API_KEY": "sk-abc123"})
    assert result.name == "api_key:OPENAI_API_KEY"
    assert result.ok is True, f"expected ok=True, got detail={result.detail!r}"
    # The secret value must never leak into the human-readable detail.
    assert "sk-abc123" not in result.detail


def test_api_key_missing_fails():
    result = check_api_key("OPENAI_API_KEY", env={})
    assert result.name == "api_key:OPENAI_API_KEY"
    assert result.ok is False, "missing api key must fail"
    assert "OPENAI_API_KEY" in result.detail


# --------------------------------------------------------------------------
# check_network
# --------------------------------------------------------------------------
def test_network_reachable_passes():
    calls = {}

    def fake_opener(url, timeout):
        calls["url"] = url
        calls["timeout"] = timeout
        return object()  # a truthy "response"

    result = check_network(
        "https://api.example.com/health", opener=fake_opener, timeout=3.0
    )
    assert result.name == "network:https://api.example.com/health"
    assert result.ok is True, f"expected reachable, got detail={result.detail!r}"
    assert calls == {"url": "https://api.example.com/health", "timeout": 3.0}


def test_network_unreachable_fails():
    def raising_opener(url, timeout):
        raise TimeoutError("connection timed out")

    result = check_network(
        "https://api.example.com/health", opener=raising_opener
    )
    assert result.name == "network:https://api.example.com/health"
    assert result.ok is False, "unreachable service must fail"
    assert "timed out" in result.detail


# --------------------------------------------------------------------------
# check_dependency
# --------------------------------------------------------------------------
def test_dependency_importable_passes():
    def fake_importer(name):
        return object()

    result = check_dependency("requests", importer=fake_importer)
    assert result.name == "dependency:requests"
    assert result.ok is True, f"expected importable, got detail={result.detail!r}"


def test_dependency_missing_fails():
    def raising_importer(name):
        raise ModuleNotFoundError(f"No module named {name!r}")

    result = check_dependency("requests", importer=raising_importer)
    assert result.name == "dependency:requests"
    assert result.ok is False, "missing dependency must fail"
    assert "requests" in result.detail


# --------------------------------------------------------------------------
# run_all_checks — aggregation (NOT mocked)
# --------------------------------------------------------------------------
def _passing_check(name):
    return lambda: CheckResult(name=name, ok=True, detail=f"{name} ok")


def _failing_check(name):
    return lambda: CheckResult(name=name, ok=False, detail=f"{name} broken")


def test_summary_all_pass_is_all_ok_with_empty_failures():
    summary = run_all_checks(
        checks=[_passing_check("a"), _passing_check("b"), _passing_check("c")]
    )
    assert isinstance(summary, Summary)
    assert summary.all_ok is True, "every check passed → summary must be all_ok"
    assert summary.failed == [], f"expected no failures, got {summary.failed!r}"
    assert len(summary.results) == 3


def test_summary_collects_only_failed_checks_by_name():
    summary = run_all_checks(
        checks=[
            _passing_check("env"),
            _failing_check("api_key"),
            _passing_check("network"),
            _failing_check("dependency"),
        ]
    )
    assert summary.all_ok is False, "a failing check must flip all_ok to False"
    failed_names = [r.name for r in summary.failed]
    assert failed_names == ["api_key", "dependency"], (
        f"failure list must contain only the failed checks by name, "
        f"got {failed_names!r}"
    )
    # The passing checks must NOT appear in the failure list.
    assert "env" not in failed_names
    assert "network" not in failed_names


def test_run_all_checks_default_runs_real_check_functions():
    # Exercise the PRODUCTION default check set (no injected fakes) so the
    # real composition of check functions is proven to run and produce a
    # Summary — not just the injected-list path.
    summary = run_all_checks()
    assert isinstance(summary, Summary)
    assert len(summary.results) >= 4, "default set must cover all four categories"
    names = {r.name.split(":", 1)[0] for r in summary.results}
    assert {"env", "api_key", "network", "dependency"} <= names
    # all_ok must be consistent with the collected failures.
    assert summary.all_ok == (summary.failed == [])
