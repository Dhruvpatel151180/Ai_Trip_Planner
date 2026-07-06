"""Core settings loader.

The single validated source of truth every provider config and the planner
reads, replacing ad-hoc ``env.get`` scattering.

Design mirrors the diagnostics module's discipline:

* **Injected boundaries** — ``env`` defaults to ``os.environ`` and
  ``dotenv_path`` defaults to the project-root ``.env``; both are injectable
  so the loader is fully testable offline.
* **Explicit precedence** — the ``.env`` file is parsed first, then the
  process ``env`` is overlaid on top, so **process env wins** over ``.env``
  for any key set in both.
* **Aggregate validation** — every missing/empty required key is reported at
  once (not first-fail).
* **Secret-safe** — secret values never appear in ``repr``/``str`` nor in a
  raised validation message; only key *names* are surfaced.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, MutableMapping, Optional

__all__ = ["Settings", "SettingsValidationError", "load_settings"]

# Project root is two levels up from this file: src/ai_trip_planner/config.py
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_DOTENV_PATH = _PROJECT_ROOT / ".env"

# Required keys must be present and non-empty. Provider API keys mirror those
# probed by the diagnostics module.
_REQUIRED_KEYS = ("TRIP_PLANNER_ENV", "ANTHROPIC_API_KEY")

_DEFAULT_TIMEOUT = 30
_TRUE_TOKENS = {"1", "true", "yes", "on", "y", "t"}
_FALSE_TOKENS = {"0", "false", "no", "off", "n", "f", ""}


class SettingsValidationError(Exception):
    """Raised when required settings are missing/empty or fail to coerce.

    The message names every offending key at once and never contains a secret
    *value* — only key names.
    """


@dataclass(frozen=True)
class Settings:
    """Immutable, validated application settings.

    Secret fields set ``repr=False`` so their values never leak through
    ``repr``/``str`` (``str`` falls back to the dataclass ``__repr__``).
    """

    env: str
    anthropic_api_key: str = field(repr=False)
    request_timeout: int = _DEFAULT_TIMEOUT
    debug: bool = False


def _parse_dotenv(dotenv_path: Path) -> dict[str, str]:
    """Parse a ``.env`` file into a mapping.

    Blank lines and ``#`` comment lines are skipped. An optional ``export``
    prefix is accepted and surrounding single/double quotes are stripped.
    A non-existent file yields an empty mapping.
    """
    result: dict[str, str] = {}
    try:
        text = dotenv_path.read_text()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return result

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        result[key] = value
    return result


def _coerce_int(value: str, key: str, errors: list[str]) -> int:
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        # Name the key only — never echo the raw value (may be sensitive).
        errors.append(f"{key} (expected an integer)")
        return _DEFAULT_TIMEOUT


def _coerce_bool(value: str) -> bool:
    token = value.strip().lower()
    if token in _TRUE_TOKENS:
        return True
    if token in _FALSE_TOKENS:
        return False
    # Any other non-empty token is truthy-by-presence but conservative:
    # treat unknown tokens as False to avoid surprising enablement.
    return False


def load_settings(
    env: Optional[Mapping[str, str]] = None,
    dotenv_path: Optional[os.PathLike | str] = None,
) -> Settings:
    """Load and validate settings from a ``.env`` file and the process env.

    Args:
        env: mapping of process environment variables. Defaults to
            ``os.environ``.
        dotenv_path: path to a ``.env`` file. Defaults to the project-root
            ``.env``. A missing file is treated as empty.

    Returns:
        A frozen, validated :class:`Settings`.

    Raises:
        SettingsValidationError: if any required key is missing/empty or a
            typed field fails to coerce. The message names every offending key.
    """
    if env is None:
        env = os.environ
    path = Path(dotenv_path) if dotenv_path is not None else _DEFAULT_DOTENV_PATH

    dotenv_map = _parse_dotenv(path)
    # Process env overlays .env -> process env wins for keys set in both.
    merged: MutableMapping[str, str] = {**dotenv_map, **dict(env)}

    missing: list[str] = []
    for key in _REQUIRED_KEYS:
        value = merged.get(key)
        if value is None or not value.strip():
            missing.append(key)

    coercion_errors: list[str] = []

    timeout_raw = merged.get("TRIP_PLANNER_TIMEOUT")
    if timeout_raw is None or not timeout_raw.strip():
        request_timeout = _DEFAULT_TIMEOUT
    else:
        request_timeout = _coerce_int(timeout_raw, "TRIP_PLANNER_TIMEOUT", coercion_errors)

    debug_raw = merged.get("TRIP_PLANNER_DEBUG", "")
    debug = _coerce_bool(debug_raw)

    problems = list(missing) + coercion_errors
    if problems:
        raise SettingsValidationError(
            "Invalid settings — the following keys are missing, empty, or "
            "malformed: " + ", ".join(problems)
        )

    return Settings(
        env=merged["TRIP_PLANNER_ENV"].strip(),
        anthropic_api_key=merged["ANTHROPIC_API_KEY"].strip(),
        request_timeout=request_timeout,
        debug=debug,
    )
