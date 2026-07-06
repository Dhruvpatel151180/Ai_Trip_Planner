"""Tests for the LLM recommendations provider client.

These tests never touch the real network: they inject a *fake* ``Transport``
(the same injectable HTTP boundary defined in ``providers/base``) that returns
a canned Anthropic messages-API JSON body, and assert the provider builds the
real request to ``config.base_url`` (with the API key sourced from the env var
*named* by ``config.api_key_env`` and a current Claude model id) and parses the
real response shape into recommendation text. A placeholder / empty body must
make an assertion go RED, and a transport error must surface as a defined
failure rather than a silent empty string.
"""

from __future__ import annotations

import json
import urllib.request

import pytest

from ai_trip_planner.providers.base import ProviderConfig, Provider
from ai_trip_planner.providers.llm import (
    LLMProvider,
    LLMProviderError,
    llm_provider_config,
)

# A real Anthropic ``/v1/messages`` response body (trimmed). The text carries a
# DISTINCT, recognizable value so an empty/placeholder parse is caught RED.
_REAL_BODY = {
    "id": "msg_01ABC",
    "type": "message",
    "role": "assistant",
    "model": "claude-opus-4-8",
    "content": [
        {"type": "text", "text": "Day 1: Louvre. Day 2: Montmartre. Day 3: Versailles."}
    ],
    "stop_reason": "end_turn",
}


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload


def _recording_transport(payload: bytes):
    """Return a fake transport that records every request it receives."""
    calls = []

    def transport(request, timeout=None):
        calls.append({"request": request, "timeout": timeout})
        return _FakeResponse(payload)

    return transport, calls


def _config() -> ProviderConfig:
    return llm_provider_config()


def _req_body(request) -> dict:
    """Decode the JSON body of a urllib Request the transport recorded."""
    return json.loads(request.data)


# ---------------------------------------------------------------------------
# Request construction: URL from base_url, key from api_key_env, Claude model
# ---------------------------------------------------------------------------
def test_builds_request_to_base_url_with_current_claude_model(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "SECRET-KEY-123")
    transport, calls = _recording_transport(json.dumps(_REAL_BODY).encode())
    provider = LLMProvider(_config(), transport)

    provider.recommend("Plan a 3-day trip to Paris")

    assert len(calls) == 1, calls
    request = calls[0]["request"]
    assert isinstance(request, urllib.request.Request), type(request)
    # URL is built from the configured base_url, hitting the messages endpoint.
    url = request.full_url
    assert url == "https://api.anthropic.com/v1/messages", url
    # A current Claude model id is sent (sourced from docs, not hardcoded here
    # as anything but the documented Opus family id).
    body = _req_body(request)
    assert body["model"] == "claude-opus-4-8", body["model"]
    # The prompt is delivered as a user message.
    assert body["messages"] == [
        {"role": "user", "content": "Plan a 3-day trip to Paris"}
    ], body["messages"]


def test_api_key_read_from_env_var_named_by_config(monkeypatch):
    # If the provider read the wrong env var, the key would be absent. Point
    # api_key_env at a differently-named variable to prove it is honoured.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ALT_LLM_KEY", "ALT-SECRET-999")
    cfg = ProviderConfig(
        name="anthropic",
        api_key_env="ALT_LLM_KEY",
        base_url="https://api.anthropic.com",
        health_url="https://api.anthropic.com/v1/models",
    )
    transport, calls = _recording_transport(json.dumps(_REAL_BODY).encode())
    provider = LLMProvider(cfg, transport)

    provider.recommend("hi")

    request = calls[0]["request"]
    # The API key is READ FROM THE ENV VAR NAMED BY api_key_env and sent in the
    # x-api-key header (urllib capitalizes header names to "X-api-key").
    assert request.get_header("X-api-key") == "ALT-SECRET-999", dict(request.headers)
    # The anthropic-version header is present.
    assert request.get_header("Anthropic-version") == "2023-06-01", dict(request.headers)


def test_missing_api_key_raises_before_any_request(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    transport, calls = _recording_transport(json.dumps(_REAL_BODY).encode())
    provider = LLMProvider(_config(), transport)

    with pytest.raises(LLMProviderError) as exc:
        provider.recommend("hi")

    assert "ANTHROPIC_API_KEY" in str(exc.value), str(exc.value)
    # Fails loud BEFORE any request is attempted.
    assert calls == [], calls


# ---------------------------------------------------------------------------
# Response parsing: real body -> text; empty/placeholder body -> RED
# ---------------------------------------------------------------------------
def test_parses_recommendation_text_from_real_body(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "SECRET-KEY-123")
    transport, _ = _recording_transport(json.dumps(_REAL_BODY).encode())
    provider = LLMProvider(_config(), transport)

    result = provider.recommend("Plan a 3-day trip to Paris")

    # The exact recommendation text is returned — an empty/stub "" fails this.
    assert result == "Day 1: Louvre. Day 2: Montmartre. Day 3: Versailles.", result


def test_joins_multiple_text_blocks(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "SECRET-KEY-123")
    body = {
        "content": [
            {"type": "text", "text": "First part."},
            {"type": "text", "text": "Second part."},
        ]
    }
    transport, _ = _recording_transport(json.dumps(body).encode())
    provider = LLMProvider(_config(), transport)

    result = provider.recommend("hi")

    assert result == "First part.\nSecond part.", result


def test_empty_content_body_raises_not_silent_empty(monkeypatch):
    # A placeholder / empty body must NOT parse as a silent "" success.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "SECRET-KEY-123")
    transport, _ = _recording_transport(json.dumps({"content": []}).encode())
    provider = LLMProvider(_config(), transport)

    with pytest.raises(LLMProviderError):
        provider.recommend("hi")


def test_malformed_body_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "SECRET-KEY-123")
    transport, _ = _recording_transport(b"not json at all")
    provider = LLMProvider(_config(), transport)

    with pytest.raises(LLMProviderError):
        provider.recommend("hi")


# ---------------------------------------------------------------------------
# Transport error surfaces as a defined failure, not a silent empty string
# ---------------------------------------------------------------------------
def test_transport_error_surfaces_as_defined_failure(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "SECRET-KEY-123")

    def failing_transport(request, timeout=None):
        raise OSError("connection refused")

    provider = LLMProvider(_config(), failing_transport)

    with pytest.raises(LLMProviderError) as exc:
        provider.recommend("hi")

    assert "connection refused" in str(exc.value), str(exc.value)


# ---------------------------------------------------------------------------
# Factory + DI contract
# ---------------------------------------------------------------------------
def test_llm_provider_config_factory():
    cfg = llm_provider_config()
    assert cfg.api_key_env == "ANTHROPIC_API_KEY", cfg.api_key_env
    assert cfg.base_url == "https://api.anthropic.com", cfg.base_url
    assert cfg.health_url, cfg.health_url


def test_no_network_at_construction():
    # Constructor injection only: building the provider makes no call.
    def exploding_transport(request, timeout=None):
        raise AssertionError("transport must not be called at construction")

    provider = LLMProvider(llm_provider_config(), exploding_transport)
    assert isinstance(provider, Provider)
    assert provider.config.name == "anthropic"
