"""Tests for the weather provider client.

These tests never touch the real network: they inject a *fake* ``Transport``
(the same injectable HTTP boundary defined in ``providers/base``) that returns
canned OpenWeatherMap-shaped JSON, and assert the provider builds the real
request URL and parses the real response shape. A placeholder / empty body must
make an assertion go RED, and a transport error must surface as a defined
failure rather than a silent success.
"""

from __future__ import annotations

import json

import pytest

from ai_trip_planner.providers.base import ProviderConfig, Provider
from ai_trip_planner.providers.weather import (
    WeatherProvider,
    WeatherProviderError,
    WeatherResult,
    weather_provider_config,
)

# A real OpenWeatherMap ``/data/2.5/weather`` body (trimmed). Each parsed field
# carries a DISTINCT, recognizable value so a swapped mapping is caught.
_REAL_BODY = {
    "name": "Paris",
    "main": {"temp": 21.5, "humidity": 63},
    "weather": [{"main": "Clouds", "description": "scattered clouds"}],
}


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload


def _recording_transport(payload: bytes):
    """Return a fake transport that records every call it receives."""
    calls = []

    def transport(url, timeout=None):
        calls.append({"url": url, "timeout": timeout})
        return _FakeResponse(payload)

    return transport, calls


def _config() -> ProviderConfig:
    return ProviderConfig(
        name="openweather",
        api_key_env="OPENWEATHER_API_KEY",
        base_url="https://api.openweathermap.org",
        health_url="https://api.openweathermap.org/data/2.5/weather",
    )


# ---------------------------------------------------------------------------
# Request construction: URL from base_url + query, key from api_key_env
# ---------------------------------------------------------------------------
def test_builds_url_from_base_url_and_includes_api_key(monkeypatch):
    monkeypatch.setenv("OPENWEATHER_API_KEY", "SECRET-KEY-123")
    transport, calls = _recording_transport(json.dumps(_REAL_BODY).encode())
    provider = WeatherProvider(_config(), transport)

    provider.current_weather("Paris")

    assert len(calls) == 1, calls
    url = calls[0]["url"]
    # URL is built from the configured base_url, not hardcoded elsewhere.
    assert url.startswith("https://api.openweathermap.org/"), url
    # The location becomes a query parameter.
    assert "q=Paris" in url, url
    # The API key is READ FROM THE ENV VAR NAMED BY api_key_env and sent.
    assert "appid=SECRET-KEY-123" in url, url


def test_api_key_tracks_the_config_env_var_name(monkeypatch):
    # If the provider read the wrong env var, the key would be absent. Point
    # api_key_env at a differently-named variable to prove it is honoured.
    cfg = ProviderConfig(
        name="openweather",
        api_key_env="ALT_WEATHER_KEY",
        base_url="https://api.openweathermap.org",
        health_url="https://api.openweathermap.org/data/2.5/weather",
    )
    monkeypatch.delenv("OPENWEATHER_API_KEY", raising=False)
    monkeypatch.setenv("ALT_WEATHER_KEY", "from-alt-var")
    transport, calls = _recording_transport(json.dumps(_REAL_BODY).encode())

    WeatherProvider(cfg, transport).current_weather("Paris")

    assert "appid=from-alt-var" in calls[0]["url"], calls[0]["url"]


# ---------------------------------------------------------------------------
# Response parsing: real body -> typed result; empty body -> RED
# ---------------------------------------------------------------------------
def test_parses_real_json_body_into_typed_result(monkeypatch):
    monkeypatch.setenv("OPENWEATHER_API_KEY", "k")
    transport, _ = _recording_transport(json.dumps(_REAL_BODY).encode())
    provider = WeatherProvider(_config(), transport)

    result = provider.current_weather("Paris")

    assert isinstance(result, WeatherResult), type(result)
    # Distinct value per field so a swapped mapping is caught.
    assert result.location == "Paris", result.location
    assert result.temperature_c == 21.5, result.temperature_c
    assert result.conditions == "scattered clouds", result.conditions


def test_empty_body_is_not_a_silent_success(monkeypatch):
    # DISTINGUISHING: a placeholder/empty body must NOT parse into a zeroed
    # result. A lazy stub that returns WeatherResult("", 0.0, "") would make
    # this test pass; requiring the error makes it go RED for such a stub.
    monkeypatch.setenv("OPENWEATHER_API_KEY", "k")
    transport, _ = _recording_transport(b"{}")
    provider = WeatherProvider(_config(), transport)

    with pytest.raises(WeatherProviderError):
        provider.current_weather("Paris")


def test_malformed_json_is_surfaced_as_defined_failure(monkeypatch):
    monkeypatch.setenv("OPENWEATHER_API_KEY", "k")
    transport, _ = _recording_transport(b"not json at all")
    provider = WeatherProvider(_config(), transport)

    with pytest.raises(WeatherProviderError):
        provider.current_weather("Paris")


# ---------------------------------------------------------------------------
# Failure paths: transport error and missing key surface, never swallowed
# ---------------------------------------------------------------------------
def test_transport_error_is_surfaced_not_swallowed(monkeypatch):
    monkeypatch.setenv("OPENWEATHER_API_KEY", "k")

    def boom_transport(url, timeout=None):
        raise OSError("connection refused")

    provider = WeatherProvider(_config(), boom_transport)

    with pytest.raises(WeatherProviderError) as excinfo:
        provider.current_weather("Paris")
    # The underlying cause is preserved, not discarded.
    assert isinstance(excinfo.value.__cause__, OSError), excinfo.value.__cause__


def test_missing_api_key_fails_loud(monkeypatch):
    monkeypatch.delenv("OPENWEATHER_API_KEY", raising=False)
    called = []

    def transport(url, timeout=None):
        called.append(url)
        return _FakeResponse(b"{}")

    provider = WeatherProvider(_config(), transport)

    with pytest.raises(WeatherProviderError):
        provider.current_weather("Paris")
    # It fails BEFORE hitting the transport — no request is made without a key.
    assert called == [], called


# ---------------------------------------------------------------------------
# Constructor injection / Protocol conformance
# ---------------------------------------------------------------------------
def test_provider_satisfies_provider_protocol(monkeypatch):
    transport, _ = _recording_transport(b"{}")
    provider = WeatherProvider(_config(), transport)
    assert isinstance(provider, Provider)
    assert provider.config.name == "openweather"
    assert provider.transport is transport


# ---------------------------------------------------------------------------
# ProviderConfig factory
# ---------------------------------------------------------------------------
def test_weather_provider_config_factory_fields():
    cfg = weather_provider_config()
    assert isinstance(cfg, ProviderConfig)
    assert cfg.api_key_env == "OPENWEATHER_API_KEY", cfg.api_key_env
    assert cfg.base_url == "https://api.openweathermap.org", cfg.base_url
    assert (
        cfg.health_url == "https://api.openweathermap.org/data/2.5/weather"
    ), cfg.health_url
