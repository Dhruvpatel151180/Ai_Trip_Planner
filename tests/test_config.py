"""Offline tests for the core settings loader.

Every test injects `env` and a tmp `dotenv_path`, so nothing reads the real
process environment or the project-root `.env`.
"""

import pytest

from ai_trip_planner.config import (
    Settings,
    SettingsValidationError,
    load_settings,
)

# A complete, valid env with distinct recognizable values per field so a
# swapped mapping (e.g. env<->timeout) would be caught.
FULL_ENV = {
    "TRIP_PLANNER_ENV": "production",
    "ANTHROPIC_API_KEY": "sk-secret-abc123",
    "TRIP_PLANNER_TIMEOUT": "45",
    "TRIP_PLANNER_DEBUG": "true",
}


def _write_dotenv(tmp_path, body):
    p = tmp_path / ".env"
    p.write_text(body)
    return p


def test_env_only(tmp_path):
    """A fully-populated process env with an empty .env returns typed Settings."""
    dotenv = _write_dotenv(tmp_path, "")
    settings = load_settings(env=dict(FULL_ENV), dotenv_path=dotenv)

    assert isinstance(settings, Settings)
    assert settings.env == "production"
    assert settings.anthropic_api_key == "sk-secret-abc123"
    # int coercion
    assert settings.request_timeout == 45
    assert isinstance(settings.request_timeout, int)
    # bool coercion
    assert settings.debug is True


def test_dotenv_only(tmp_path):
    """With an empty process env, values come from the .env file."""
    dotenv = _write_dotenv(
        tmp_path,
        "TRIP_PLANNER_ENV=staging\n"
        "ANTHROPIC_API_KEY=sk-from-dotenv\n"
        "TRIP_PLANNER_TIMEOUT=10\n"
        "# a comment line\n"
        "TRIP_PLANNER_DEBUG=false\n",
    )
    settings = load_settings(env={}, dotenv_path=dotenv)

    assert settings.env == "staging"
    assert settings.anthropic_api_key == "sk-from-dotenv"
    assert settings.request_timeout == 10
    assert settings.debug is False


def test_process_env_overrides_dotenv(tmp_path):
    """Process env wins over .env for a key set in BOTH.

    The .env value is deliberately DIFFERENT so an 'env-only' or 'dotenv-wins'
    implementation produces a different, caught result.
    """
    dotenv = _write_dotenv(
        tmp_path,
        "TRIP_PLANNER_ENV=from-dotenv\n"
        "ANTHROPIC_API_KEY=sk-from-dotenv\n",
    )
    env = {
        "TRIP_PLANNER_ENV": "from-process-env",
        "ANTHROPIC_API_KEY": "sk-from-process-env",
    }
    settings = load_settings(env=env, dotenv_path=dotenv)

    assert settings.env == "from-process-env"
    assert settings.anthropic_api_key == "sk-from-process-env"


def test_dotenv_fills_keys_absent_from_process_env(tmp_path):
    """Keys only in .env are still resolved when not in process env."""
    dotenv = _write_dotenv(tmp_path, "ANTHROPIC_API_KEY=sk-from-dotenv\n")
    env = {"TRIP_PLANNER_ENV": "production"}
    settings = load_settings(env=env, dotenv_path=dotenv)

    assert settings.env == "production"  # from process env
    assert settings.anthropic_api_key == "sk-from-dotenv"  # from .env


def test_missing_keys_names_every_missing_key(tmp_path):
    """Two missing required keys -> message names BOTH (not first-fail)."""
    dotenv = _write_dotenv(tmp_path, "")
    with pytest.raises(SettingsValidationError) as excinfo:
        load_settings(env={}, dotenv_path=dotenv)

    msg = str(excinfo.value)
    assert "TRIP_PLANNER_ENV" in msg, msg
    assert "ANTHROPIC_API_KEY" in msg, msg


def test_empty_required_value_counts_as_missing(tmp_path):
    """A present-but-empty required key is treated as missing and named."""
    dotenv = _write_dotenv(tmp_path, "")
    env = {"TRIP_PLANNER_ENV": "production", "ANTHROPIC_API_KEY": "   "}
    with pytest.raises(SettingsValidationError) as excinfo:
        load_settings(env=env, dotenv_path=dotenv)

    msg = str(excinfo.value)
    assert "ANTHROPIC_API_KEY" in msg, msg
    # The satisfied key must NOT be reported missing.
    assert "TRIP_PLANNER_ENV" not in msg, msg


def test_secret_never_in_repr_str_or_error(tmp_path):
    """The secret value must not leak through repr/str or a raised message."""
    secret = "sk-super-secret-DO-NOT-LEAK"

    # repr / str of a valid Settings
    settings = load_settings(
        env={"TRIP_PLANNER_ENV": "production", "ANTHROPIC_API_KEY": secret},
        dotenv_path=tmp_path / ".env",
    )
    assert secret not in repr(settings)
    assert secret not in str(settings)

    # raised validation message when another key is missing but the secret IS set
    with pytest.raises(SettingsValidationError) as excinfo:
        load_settings(
            env={"ANTHROPIC_API_KEY": secret},  # TRIP_PLANNER_ENV missing
            dotenv_path=tmp_path / ".env",
        )
    assert secret not in str(excinfo.value)


def test_missing_dotenv_file_is_ok(tmp_path):
    """A non-existent dotenv_path is fine as long as process env satisfies keys."""
    settings = load_settings(
        env=dict(FULL_ENV),
        dotenv_path=tmp_path / "does-not-exist.env",
    )
    assert settings.env == "production"


def test_optional_fields_default_when_absent(tmp_path):
    """Optional typed fields fall back to defaults when unset."""
    settings = load_settings(
        env={"TRIP_PLANNER_ENV": "production", "ANTHROPIC_API_KEY": "sk-x"},
        dotenv_path=tmp_path / ".env",
    )
    assert settings.request_timeout == 30  # default
    assert settings.debug is False  # default


def test_bad_int_timeout_raises_named_error(tmp_path):
    """A non-integer timeout is reported by name, not a bare ValueError."""
    with pytest.raises(SettingsValidationError) as excinfo:
        load_settings(
            env={
                "TRIP_PLANNER_ENV": "production",
                "ANTHROPIC_API_KEY": "sk-x",
                "TRIP_PLANNER_TIMEOUT": "not-a-number",
            },
            dotenv_path=tmp_path / ".env",
        )
    assert "TRIP_PLANNER_TIMEOUT" in str(excinfo.value)


def test_settings_is_frozen(tmp_path):
    """Settings is immutable."""
    settings = load_settings(
        env={"TRIP_PLANNER_ENV": "production", "ANTHROPIC_API_KEY": "sk-x"},
        dotenv_path=tmp_path / ".env",
    )
    with pytest.raises(Exception):
        settings.env = "mutated"  # type: ignore[misc]
