"""Offline tests for the settings-driven diagnostics check set.

Every test injects `env` so nothing reads the real process environment or a
`.env` on disk. The end-to-end path exercised is:

    load_settings(env=...) -> settings_checks(settings[, env]) -> run_all_checks

which proves the config layer connects to the existing diagnostics
health-check.
"""

import pytest

from ai_trip_planner.config import load_settings
from ai_trip_planner.config_diagnostics import settings_checks
from diagnostics.checks import run_all_checks

# A complete, valid env. The secret value is distinctive so a test can assert
# it never leaks into any CheckResult.detail.
_SECRET = "sk-super-secret-value-xyz"
FULL_ENV = {
    "TRIP_PLANNER_ENV": "production",
    "ANTHROPIC_API_KEY": _SECRET,
}


def test_fully_configured_env_all_ok():
    """A fully-configured injected env yields all_ok=True end-to-end."""
    settings = load_settings(env=FULL_ENV)
    summary = run_all_checks(settings_checks(settings))
    assert summary.all_ok is True, f"expected all_ok, failed={summary.failed!r}"
    # Both required keys are represented as checks.
    names = {r.name for r in summary.results}
    assert names == {"env:TRIP_PLANNER_ENV", "api_key:ANTHROPIC_API_KEY"}, (
        f"unexpected check names: {names!r}"
    )


def test_missing_required_key_fails_naming_key():
    """An env missing a required key -> all_ok=False naming that exact key.

    `settings` is loaded from a full env (load_settings would raise on a
    missing required key), but the diagnostics probe a *different* env that
    lacks ANTHROPIC_API_KEY -- so the config layer flags a misconfigured
    deployment. An always-ok stub would make this assertion RED.
    """
    settings = load_settings(env=FULL_ENV)
    missing_env = {"TRIP_PLANNER_ENV": "production"}  # ANTHROPIC_API_KEY absent
    summary = run_all_checks(settings_checks(settings, env=missing_env))

    assert summary.all_ok is False, "expected failure for env missing a key"
    failed_names = [r.name for r in summary.failed]
    assert failed_names == ["api_key:ANTHROPIC_API_KEY"], (
        f"expected only the missing api key to fail, got {failed_names!r}"
    )
    # The present key still passes -> distinguishes the correct predicate from
    # an "always fail" inverse.
    ok_names = [r.name for r in summary.results if r.ok]
    assert ok_names == ["env:TRIP_PLANNER_ENV"], (
        f"expected the present env var to pass, got {ok_names!r}"
    )


def test_missing_plain_env_var_fails_naming_key():
    """Missing the non-secret required key fails naming env:TRIP_PLANNER_ENV.

    Seeds the inverse of the previous test so flipping which key is probed as
    an api_key vs env_var is caught.
    """
    settings = load_settings(env=FULL_ENV)
    missing_env = {"ANTHROPIC_API_KEY": _SECRET}  # TRIP_PLANNER_ENV absent
    summary = run_all_checks(settings_checks(settings, env=missing_env))

    assert summary.all_ok is False
    failed_names = [r.name for r in summary.failed]
    assert failed_names == ["env:TRIP_PLANNER_ENV"], (
        f"expected only the missing env var to fail, got {failed_names!r}"
    )


def test_secret_value_never_in_any_detail():
    """The secret API-key value never appears in any CheckResult.detail."""
    settings = load_settings(env=FULL_ENV)
    summary = run_all_checks(settings_checks(settings))
    for result in summary.results:
        assert _SECRET not in result.detail, (
            f"secret leaked into detail of {result.name}: {result.detail!r}"
        )


def test_checks_are_zero_arg_callables():
    """settings_checks returns zero-arg callables run_all_checks can invoke."""
    settings = load_settings(env=FULL_ENV)
    checks = settings_checks(settings)
    assert len(checks) == 2
    for check in checks:
        # Callable with no required args; returns a CheckResult.
        result = check()
        assert hasattr(result, "ok") and hasattr(result, "detail")
