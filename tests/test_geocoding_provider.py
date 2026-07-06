"""Tests for the geocoding provider client.

These tests never touch the real network: they inject a *fake* ``Transport``
(the same injectable HTTP boundary defined in ``providers/base``) that returns
canned OpenCage-shaped geocoding JSON, and assert the provider builds the real
request URL from ``config.base_url`` (sourcing the API key from the env var
*named* by ``config.api_key_env``) and parses the real response shape into a
typed result. A placeholder / empty body must make an assertion go RED, and a
transport error must surface as a defined failure rather than a silent success.
"""

from __future__ import annotations

import json

import pytest

from ai_trip_planner.providers.base import Provider, ProviderConfig
from ai_trip_planner.providers.geocoding import (
    GeocodingProvider,
    GeocodingProviderError,
    GeocodingResult,
    geocoding_provider_config,
)

# A real OpenCage ``/geocode/v1/json`` body (trimmed). Each parsed field carries
# a DISTINCT, recognizable value so a swapped mapping (lat<->lon, or coord<->
# label) yields a wrong, caught result.
_REAL_BODY = {
    "results": [
        {
            "geometry": {"lat": 48.8566, "lng": 2.3522},
            "formatted": "Paris, France",
        }
    ],
    "total_results": 1,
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
        name="opencage",
        api_key_env="OPENCAGE_API_KEY",
        base_url="https://api.opencagedata.com",
        health_url="https://api.opencagedata.com/geocode/v1/json",
    )


# ---------------------------------------------------------------------------
# Request construction: URL from base_url + query, key from api_key_env
# ---------------------------------------------------------------------------
def test_builds_url_from_base_url_and_includes_api_key(monkeypatch):
    monkeypatch.setenv("OPENCAGE_API_KEY", "SECRET-KEY-123")
    transport, calls = _recording_transport(json.dumps(_REAL_BODY).encode())
    provider = GeocodingProvider(_config(), transport)

    provider.geocode("Paris")

    assert len(calls) == 1, calls
    url = calls[0]["url"]
    # URL is built from the configured base_url, not hardcoded elsewhere.
    assert url.startswith("https://api.opencagedata.com/"), url
    # The place name becomes the ``q`` query parameter.
    assert "q=Paris" in url, url
    # The API key is READ FROM THE ENV VAR NAMED BY api_key_env and sent.
    assert "key=SECRET-KEY-123" in url, url


def test_api_key_tracks_the_config_env_var_name(monkeypatch):
    # If the provider read the wrong env var, the key would be absent. Point
    # api_key_env at a differently-named variable to prove it is honoured.
    cfg = ProviderConfig(
        name="opencage",
        api_key_env="ALT_GEO_KEY",
        base_url="https://api.opencagedata.com",
        health_url="https://api.opencagedata.com/geocode/v1/json",
    )
    monkeypatch.delenv("OPENCAGE_API_KEY", raising=False)
    monkeypatch.setenv("ALT_GEO_KEY", "from-alt-var")
    transport, calls = _recording_transport(json.dumps(_REAL_BODY).encode())

    GeocodingProvider(cfg, transport).geocode("Paris")

    assert "key=from-alt-var" in calls[0]["url"], calls[0]["url"]


def test_place_name_is_url_encoded_in_query(monkeypatch):
    monkeypatch.setenv("OPENCAGE_API_KEY", "k")
    transport, calls = _recording_transport(json.dumps(_REAL_BODY).encode())
    provider = GeocodingProvider(_config(), transport)

    provider.geocode("New York")

    # A place with a space must be percent-encoded, not sent raw.
    assert "q=New+York" in calls[0]["url"], calls[0]["url"]


# ---------------------------------------------------------------------------
# Response parsing: real body -> typed result; empty body -> RED
# ---------------------------------------------------------------------------
def test_parses_real_json_body_into_typed_result(monkeypatch):
    monkeypatch.setenv("OPENCAGE_API_KEY", "k")
    transport, _ = _recording_transport(json.dumps(_REAL_BODY).encode())
    provider = GeocodingProvider(_config(), transport)

    result = provider.geocode("Paris")

    assert isinstance(result, GeocodingResult), type(result)
    # Distinct value per field so a swapped mapping (lat<->lon) is caught.
    assert result.lat == 48.8566, result.lat
    assert result.lon == 2.3522, result.lon
    assert result.display_name == "Paris, France", result.display_name


def test_empty_results_is_not_a_silent_success(monkeypatch):
    # DISTINGUISHING: a placeholder/empty body must NOT parse into a zeroed
    # result. A lazy stub that returns GeocodingResult("", 0.0, 0.0) would make
    # this test pass; requiring the error makes it go RED for such a stub.
    monkeypatch.setenv("OPENCAGE_API_KEY", "k")
    transport, _ = _recording_transport(
        json.dumps({"results": [], "total_results": 0}).encode()
    )
    provider = GeocodingProvider(_config(), transport)

    with pytest.raises(GeocodingProviderError):
        provider.geocode("Nowhereville")


def test_empty_body_is_not_a_silent_success(monkeypatch):
    monkeypatch.setenv("OPENCAGE_API_KEY", "k")
    transport, _ = _recording_transport(b"{}")
    provider = GeocodingProvider(_config(), transport)

    with pytest.raises(GeocodingProviderError):
        provider.geocode("Paris")


def test_malformed_json_is_surfaced_as_defined_failure(monkeypatch):
    monkeypatch.setenv("OPENCAGE_API_KEY", "k")
    transport, _ = _recording_transport(b"not json at all")
    provider = GeocodingProvider(_config(), transport)

    with pytest.raises(GeocodingProviderError):
        provider.geocode("Paris")


# ---------------------------------------------------------------------------
# Failure paths: transport error and missing key surface, never swallowed
# ---------------------------------------------------------------------------
def test_transport_error_is_surfaced_not_swallowed(monkeypatch):
    monkeypatch.setenv("OPENCAGE_API_KEY", "k")

    def boom_transport(url, timeout=None):
        raise OSError("connection refused")

    provider = GeocodingProvider(_config(), boom_transport)

    with pytest.raises(GeocodingProviderError) as excinfo:
        provider.geocode("Paris")
    # The underlying cause is preserved, not discarded.
    assert isinstance(excinfo.value.__cause__, OSError), excinfo.value.__cause__


def test_missing_api_key_fails_loud(monkeypatch):
    monkeypatch.delenv("OPENCAGE_API_KEY", raising=False)
    called = []

    def transport(url, timeout=None):
        called.append(url)
        return _FakeResponse(b"{}")

    provider = GeocodingProvider(_config(), transport)

    with pytest.raises(GeocodingProviderError):
        provider.geocode("Paris")
    # It fails BEFORE hitting the transport — no request is made without a key.
    assert called == [], called


# ---------------------------------------------------------------------------
# Constructor injection / Protocol conformance
# ---------------------------------------------------------------------------
def test_provider_satisfies_provider_protocol():
    transport, _ = _recording_transport(b"{}")
    provider = GeocodingProvider(_config(), transport)
    assert isinstance(provider, Provider)
    assert provider.config.name == "opencage"
    assert provider.transport is transport


# ---------------------------------------------------------------------------
# ProviderConfig factory
# ---------------------------------------------------------------------------
def test_geocoding_provider_config_factory_fields():
    cfg = geocoding_provider_config()
    assert isinstance(cfg, ProviderConfig)
    assert cfg.api_key_env == "OPENCAGE_API_KEY", cfg.api_key_env
    assert cfg.base_url == "https://api.opencagedata.com", cfg.base_url
    assert (
        cfg.health_url == "https://api.opencagedata.com/geocode/v1/json"
    ), cfg.health_url
