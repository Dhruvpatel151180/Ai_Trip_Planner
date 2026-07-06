"""End-to-end tests for wiring providers into the diagnostics health-check.

These exercise the WHOLE path — ``default_registry`` → ``provider_checks`` →
the reused ``check_api_key`` / ``check_network`` boundary functions →
``run_all_checks`` aggregation — with the ``env`` and ``opener`` boundaries
injected so the run is fully offline. The aggregation logic is never mocked;
only the two external boundaries (environment mapping, network opener) are.
"""

import pytest

from diagnostics.checks import Summary, run_all_checks
from ai_trip_planner.providers.geocoding import geocoding_provider_config
from ai_trip_planner.providers.llm import llm_provider_config
from ai_trip_planner.providers.registry import default_registry, provider_checks
from ai_trip_planner.providers.weather import weather_provider_config

# The three configs the default registry must assemble.
_WEATHER = weather_provider_config()
_GEOCODING = geocoding_provider_config()
_LLM = llm_provider_config()
_ALL = (_WEATHER, _GEOCODING, _LLM)


def _all_keys_env():
    """A seeded env with a DISTINCT, recognizable secret per provider key."""
    return {
        _WEATHER.api_key_env: "weather-secret-AAA",
        _GEOCODING.api_key_env: "geocoding-secret-BBB",
        _LLM.api_key_env: "llm-secret-CCC",
    }


def _ok_opener(url, timeout=None):
    """A network opener that always succeeds (returns a dummy response)."""
    return object()


def _opener_failing_for(bad_url):
    """An opener that raises only for ``bad_url`` and succeeds otherwise."""

    def opener(url, timeout=None):
        if url == bad_url:
            raise OSError(f"cannot reach {url}")
        return object()

    return opener


# ---------------------------------------------------------------------------
# AC 1: shape / binding of the emitted checks
# ---------------------------------------------------------------------------
def test_default_registry_assembles_all_three_providers():
    registry = default_registry()
    names = list(registry.names())
    assert names == [_WEATHER.name, _GEOCODING.name, _LLM.name], (
        f"default registry must register weather, geocoding, LLM in order, "
        f"got {names!r}"
    )


def test_provider_checks_emits_api_key_and_network_bound_per_provider():
    registry = default_registry()
    env = _all_keys_env()
    checks = provider_checks(registry, env=env, opener=_ok_opener)

    # Two checks per provider, in registration order.
    assert len(checks) == 2 * len(_ALL), (
        f"expected {2 * len(_ALL)} checks (2 per provider), got {len(checks)}"
    )

    results = [check() for check in checks]
    names = [r.name for r in results]
    expected = []
    for cfg in _ALL:
        expected.append(f"api_key:{cfg.api_key_env}")
        expected.append(f"network:{cfg.health_url}")
    assert names == expected, (
        f"each provider must yield check_api_key bound to api_key_env and "
        f"check_network bound to health_url, in order; got {names!r}"
    )
    # With all keys present and the opener succeeding, every check passes.
    assert all(r.ok for r in results), (
        f"all provider checks must pass with keys present + opener ok, "
        f"got failures {[r.name for r in results if not r.ok]!r}"
    )


def test_provider_checks_forwards_injected_env_boundary():
    # If the api_key check did NOT honor the injected ``env`` and instead read
    # os.environ, this key (absent from the real environment in CI) would make
    # the api-key check FAIL. So a passing result proves env was forwarded.
    registry = default_registry()
    env = _all_keys_env()
    checks = provider_checks(registry, env=env, opener=_ok_opener)
    api_results = [c() for c in checks if c().name.startswith("api_key:")]
    assert api_results, "expected at least one api_key check"
    assert all(r.ok for r in api_results), (
        "injected env must be forwarded to check_api_key so seeded keys pass"
    )


# ---------------------------------------------------------------------------
# AC 2: END-TO-END happy path through run_all_checks
# ---------------------------------------------------------------------------
def test_run_all_checks_passes_every_provider_when_env_and_opener_ok():
    checks = provider_checks(
        default_registry(), env=_all_keys_env(), opener=_ok_opener
    )
    summary = run_all_checks(checks)

    assert isinstance(summary, Summary)
    assert summary.all_ok is True, (
        f"all provider checks must pass; failures={[r.name for r in summary.failed]!r}"
    )
    assert summary.failed == []
    # Every provider contributed exactly its api-key + network pass.
    passed_names = {r.name for r in summary.results if r.ok}
    for cfg in _ALL:
        assert f"api_key:{cfg.api_key_env}" in passed_names
        assert f"network:{cfg.health_url}" in passed_names


# ---------------------------------------------------------------------------
# AC 3: END-TO-END negative — exactly one provider fails
# ---------------------------------------------------------------------------
def test_run_all_checks_reports_exactly_the_provider_with_missing_key():
    # Drop ONLY the geocoding key; weather + LLM keys remain present.
    env = _all_keys_env()
    del env[_GEOCODING.api_key_env]
    checks = provider_checks(default_registry(), env=env, opener=_ok_opener)
    summary = run_all_checks(checks)

    assert summary.all_ok is False, "a missing key must flip all_ok to False"
    failed_names = [r.name for r in summary.failed]
    assert failed_names == [f"api_key:{_GEOCODING.api_key_env}"], (
        f"exactly the geocoding api-key check must fail, got {failed_names!r}"
    )
    # The other providers' checks must NOT be among the failures.
    assert f"api_key:{_WEATHER.api_key_env}" not in failed_names
    assert f"api_key:{_LLM.api_key_env}" not in failed_names


def test_run_all_checks_reports_exactly_the_provider_with_unreachable_url():
    # Every key present, but the opener raises ONLY for the weather health_url.
    checks = provider_checks(
        default_registry(),
        env=_all_keys_env(),
        opener=_opener_failing_for(_WEATHER.health_url),
    )
    summary = run_all_checks(checks)

    assert summary.all_ok is False, "an unreachable url must flip all_ok to False"
    failed_names = [r.name for r in summary.failed]
    assert failed_names == [f"network:{_WEATHER.health_url}"], (
        f"exactly the weather network check must fail, got {failed_names!r}"
    )
    assert f"network:{_GEOCODING.health_url}" not in failed_names
    assert f"network:{_LLM.health_url}" not in failed_names


# ---------------------------------------------------------------------------
# AC 4: no secret value ever leaks into a CheckResult.detail
# ---------------------------------------------------------------------------
def test_no_secret_value_appears_in_any_check_detail():
    env = _all_keys_env()
    checks = provider_checks(default_registry(), env=env, opener=_ok_opener)
    details = [c().detail for c in checks]
    for secret in env.values():
        for detail in details:
            assert secret not in detail, (
                f"secret value {secret!r} must never appear in a "
                f"CheckResult.detail; leaked in {detail!r}"
            )


# ---------------------------------------------------------------------------
# default_checks() is actually EXTENDED (the value is wired, not just built)
# ---------------------------------------------------------------------------
def test_default_checks_includes_every_provider_check():
    # Exercise the PRODUCTION default set: it must now carry an api-key + a
    # network check for each provider config, proving default_checks() was
    # extended to append the registry's provider checks.
    from diagnostics.checks import default_checks

    results = [c() for c in default_checks()]
    names = {r.name for r in results}
    for cfg in _ALL:
        assert f"api_key:{cfg.api_key_env}" in names, (
            f"default_checks() must include api_key check for {cfg.name}"
        )
        assert f"network:{cfg.health_url}" in names, (
            f"default_checks() must include network check for {cfg.name}"
        )
