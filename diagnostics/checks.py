"""Modular runtime diagnostics for the AI Trip Planner.

Each check is a discrete, independently-callable function that verifies a
single runtime prerequisite and returns a structured :class:`CheckResult`.
Every check takes its external boundary (the environment mapping, the network
opener, the import callable) as an injectable argument so it can be exercised
in isolation without touching the real world.

The :func:`run_all_checks` aggregate runner invokes a set of checks and
returns a :class:`Summary` describing whether everything is OK and, if not,
exactly which checks failed.
"""

from __future__ import annotations

import importlib
import os
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, List, Mapping, Optional


@dataclass(frozen=True)
class CheckResult:
    """Outcome of a single diagnostic check."""

    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class Summary:
    """Aggregate outcome of running a set of checks."""

    results: List[CheckResult] = field(default_factory=list)

    @property
    def failed(self) -> List[CheckResult]:
        """The subset of results whose check did not pass."""
        return [r for r in self.results if not r.ok]

    @property
    def all_ok(self) -> bool:
        """True only when every check passed."""
        return all(r.ok for r in self.results)


# ---------------------------------------------------------------------------
# Discrete, independently-callable checks
# ---------------------------------------------------------------------------
def check_env_var(
    var_name: str, env: Optional[Mapping[str, str]] = None
) -> CheckResult:
    """Pass when ``var_name`` is present and non-empty in ``env``."""
    env = os.environ if env is None else env
    name = f"env:{var_name}"
    value = env.get(var_name)
    if value:
        return CheckResult(name, True, f"Environment variable {var_name} is set")
    return CheckResult(
        name, False, f"Environment variable {var_name} is missing or empty"
    )


def check_api_key(
    key_name: str, env: Optional[Mapping[str, str]] = None
) -> CheckResult:
    """Pass when the API key named ``key_name`` is available and non-empty.

    The secret value itself is never included in the detail message.
    """
    env = os.environ if env is None else env
    name = f"api_key:{key_name}"
    value = env.get(key_name)
    if value:
        return CheckResult(name, True, f"API key {key_name} is available")
    return CheckResult(name, False, f"API key {key_name} is missing or empty")


def check_network(
    url: str,
    opener: Optional[Callable[..., object]] = None,
    timeout: float = 5.0,
) -> CheckResult:
    """Pass when ``url`` can be reached via ``opener`` without raising.

    ``opener`` is the injectable network boundary; it defaults to
    :func:`urllib.request.urlopen`. Any exception (timeout, connection
    error, HTTP error) is treated as a failed connectivity check.
    """
    if opener is None:
        opener = urllib.request.urlopen
    name = f"network:{url}"
    try:
        opener(url, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - any failure means unreachable
        return CheckResult(name, False, f"Cannot reach {url}: {exc}")
    return CheckResult(name, True, f"Reached {url}")


def check_dependency(
    module_name: str,
    importer: Optional[Callable[[str], object]] = None,
) -> CheckResult:
    """Pass when ``module_name`` can be imported via ``importer``.

    ``importer`` is the injectable import boundary; it defaults to
    :func:`importlib.import_module`.
    """
    if importer is None:
        importer = importlib.import_module
    name = f"dependency:{module_name}"
    try:
        importer(module_name)
    except Exception as exc:  # noqa: BLE001 - import failure means unavailable
        return CheckResult(
            name, False, f"Required dependency {module_name} is not importable: {exc}"
        )
    return CheckResult(name, True, f"Dependency {module_name} is importable")


# ---------------------------------------------------------------------------
# Default production check set + aggregate runner
# ---------------------------------------------------------------------------
def default_checks() -> List[Callable[[], CheckResult]]:
    """The production set of zero-argument checks run by default.

    Each entry binds a concrete prerequisite for the Trip Planner. They are
    zero-argument so :func:`run_all_checks` can invoke them uniformly.
    """
    return [
        lambda: check_env_var("TRIP_PLANNER_ENV"),
        lambda: check_api_key("OPENAI_API_KEY"),
        lambda: check_network("https://api.openai.com"),
        lambda: check_dependency("urllib.request"),
    ]


def run_all_checks(
    checks: Optional[List[Callable[[], CheckResult]]] = None,
) -> Summary:
    """Run every check and return an aggregate :class:`Summary`.

    ``checks`` is a list of zero-argument callables each returning a
    :class:`CheckResult`. When omitted, the production :func:`default_checks`
    set is used.
    """
    if checks is None:
        checks = default_checks()
    results = [check() for check in checks]
    return Summary(results=results)
