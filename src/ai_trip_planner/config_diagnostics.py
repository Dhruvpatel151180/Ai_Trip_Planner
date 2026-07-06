"""Settings-driven diagnostics.

Closes the loop between the core settings loader (:mod:`ai_trip_planner.config`)
and the existing modular diagnostics health-check (:mod:`diagnostics.checks`),
so a misconfigured deployment is caught by a single runnable
:func:`diagnostics.checks.run_all_checks` pass.

:func:`settings_checks` turns the loaded :class:`~ai_trip_planner.config.Settings`
(specifically its required-key contract) into a list of zero-argument
diagnostics checks, reusing :func:`diagnostics.checks.check_env_var` /
:func:`diagnostics.checks.check_api_key`. Because those boundary functions never
echo the value they probe, **secret values never appear in any**
``CheckResult.detail``.

The required-key *contract* comes from the settings module; the *environment*
that contract is validated against defaults to the settings' own (already
validated) values, but can be injected so an arbitrary deployment env is
checkable fully offline.
"""

from __future__ import annotations

from typing import Callable, List, Mapping, Optional

from ai_trip_planner.config import Settings, _REQUIRED_KEYS
from diagnostics.checks import CheckResult, check_api_key, check_env_var

__all__ = ["settings_checks"]


def _is_secret_key(key: str) -> bool:
    """True when ``key`` names a secret credential (checked via check_api_key)."""
    return key.endswith("_API_KEY") or key.endswith("_KEY") or key.endswith("_TOKEN")


def _settings_env(settings: Settings) -> dict[str, str]:
    """Reconstruct the required-key -> value mapping a valid Settings embodies.

    A successfully loaded Settings always carries a non-empty value for every
    required key, so the checks derived from this mapping all pass -- proving
    the config layer and diagnostics connect on the happy path.
    """
    return {
        "TRIP_PLANNER_ENV": settings.env,
        "ANTHROPIC_API_KEY": settings.anthropic_api_key,
    }


def settings_checks(
    settings: Settings,
    env: Optional[Mapping[str, str]] = None,
) -> List[Callable[[], CheckResult]]:
    """Derive zero-argument diagnostics checks from a loaded ``settings``.

    One check is emitted per required key in the settings contract
    (``config._REQUIRED_KEYS``). A secret key (e.g. ``ANTHROPIC_API_KEY``) is
    probed with :func:`~diagnostics.checks.check_api_key`; any other required
    key with :func:`~diagnostics.checks.check_env_var`. Neither includes the
    probed value in its ``CheckResult.detail``.

    Args:
        settings: the loaded, validated settings whose required-key contract
            drives the check set.
        env: the environment mapping to validate against. Defaults to the
            settings' own (already validated) values, so a single-argument
            call yields an all-OK check set. Inject an alternative mapping to
            validate an arbitrary deployment env offline.

    Returns:
        A list of zero-argument callables, each returning a
        :class:`~diagnostics.checks.CheckResult`, suitable for direct handoff
        to :func:`diagnostics.checks.run_all_checks`.
    """
    probe: Mapping[str, str] = dict(env) if env is not None else _settings_env(settings)

    checks: List[Callable[[], CheckResult]] = []
    for key in _REQUIRED_KEYS:
        if _is_secret_key(key):
            checks.append(lambda k=key: check_api_key(k, probe))
        else:
            checks.append(lambda k=key: check_env_var(k, probe))
    return checks
