"""Tests for the provider abstraction base.

These prove the DI seam works offline: a fake ``Transport`` is injected into a
test-only fake ``Provider`` and a parsed value comes back with no real network
call. They also pin the frozen-config contract, the registry's deterministic
duplicate handling, and the no-network-at-import invariant.
"""

from __future__ import annotations

import dataclasses

import pytest

from ai_trip_planner.providers import (
    DuplicateProviderError,
    Provider,
    ProviderConfig,
    ProviderRegistry,
    default_transport,
)


def _config(name: str = "openweather") -> ProviderConfig:
    # Distinct, recognizable value per field so a swapped mapping is caught.
    return ProviderConfig(
        name=name,
        api_key_env="OPENWEATHER_API_KEY",
        base_url="https://api.openweathermap.org",
        health_url="https://api.openweathermap.org/health",
    )


# ---------------------------------------------------------------------------
# ProviderConfig
# ---------------------------------------------------------------------------
def test_provider_config_fields_are_readable():
    cfg = _config()
    assert cfg.name == "openweather", cfg.name
    assert cfg.api_key_env == "OPENWEATHER_API_KEY", cfg.api_key_env
    assert cfg.base_url == "https://api.openweathermap.org", cfg.base_url
    assert cfg.health_url == "https://api.openweathermap.org/health", cfg.health_url


def test_provider_config_is_frozen():
    cfg = _config()
    with pytest.raises(dataclasses.FrozenInstanceError):
        cfg.name = "other"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# ProviderRegistry
# ---------------------------------------------------------------------------
def test_registry_get_returns_registered_config():
    reg = ProviderRegistry()
    cfg = _config()
    reg.register(cfg)
    assert reg.get("openweather") is cfg


def test_registry_iterates_in_registration_order():
    reg = ProviderRegistry()
    a = _config("weather")
    b = _config("maps")
    reg.register(a)
    reg.register(b)
    assert list(reg) == [a, b], list(reg)
    assert list(reg.names()) == ["weather", "maps"], list(reg.names())
    assert len(reg) == 2
    assert "weather" in reg
    assert "nope" not in reg


def test_registry_duplicate_name_raises():
    reg = ProviderRegistry()
    reg.register(_config("weather"))
    with pytest.raises(DuplicateProviderError):
        reg.register(_config("weather"))


def test_registry_replace_overwrites_existing():
    reg = ProviderRegistry()
    reg.register(_config("weather"))
    new = ProviderConfig(
        name="weather",
        api_key_env="NEW_KEY",
        base_url="https://new.example",
        health_url="https://new.example/health",
    )
    reg.replace(new)
    assert reg.get("weather") is new
    assert reg.get("weather").api_key_env == "NEW_KEY"
    assert len(reg) == 1


def test_registry_get_missing_raises_keyerror():
    reg = ProviderRegistry()
    with pytest.raises(KeyError):
        reg.get("absent")


# ---------------------------------------------------------------------------
# Constructor DI: a fake provider + fake transport, no real network
# ---------------------------------------------------------------------------
class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload


class _FakeWeatherClient:
    """Test-only concrete provider proving constructor injection works.

    It never imports or touches ``urllib``; it calls the injected transport,
    which — in tests — is a fake returning canned bytes.
    """

    def __init__(self, config: ProviderConfig, transport) -> None:
        self.config = config
        self.transport = transport

    def current_temp(self, city: str) -> int:
        resp = self.transport(f"{self.config.base_url}/weather?q={city}")
        # Trivial "parse": the fake hands back the temperature as ASCII bytes.
        return int(resp.read().decode())


def test_fake_provider_parses_value_via_injected_transport():
    calls = []

    def fake_transport(url, timeout=5.0):
        calls.append(url)
        return _FakeResponse(b"21")

    client = _FakeWeatherClient(_config(), fake_transport)
    assert client.current_temp("Paris") == 21
    # The transport WAS the boundary that ran — proves DI wired the fake in.
    assert calls == ["https://api.openweathermap.org/weather?q=Paris"], calls


def test_fake_client_satisfies_provider_protocol():
    client = _FakeWeatherClient(_config(), lambda url, timeout=5.0: _FakeResponse(b"0"))
    # Structural Protocol check: it exposes the injected config + transport.
    assert isinstance(client, Provider)


# ---------------------------------------------------------------------------
# Production default + no network at import
# ---------------------------------------------------------------------------
def test_default_transport_is_real_urlopen_not_a_stub():
    import urllib.request

    assert default_transport() is urllib.request.urlopen


def test_importing_package_performs_no_network(monkeypatch):
    # Make any real network attempt during (re)import explode. Importing the
    # package must NOT touch the network at import or construction time.
    import socket

    def _boom(*args, **kwargs):
        raise AssertionError("network access during import")

    monkeypatch.setattr(socket.socket, "connect", _boom)

    import importlib

    import ai_trip_planner.providers as pkg
    import ai_trip_planner.providers.base as base

    importlib.reload(base)
    importlib.reload(pkg)
    # Constructing a config also must not hit the network.
    ProviderConfig("x", "X_KEY", "https://x", "https://x/health")
