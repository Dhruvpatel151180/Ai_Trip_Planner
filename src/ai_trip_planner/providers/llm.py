"""Concrete LLM recommendations provider client (Anthropic Claude).

This is the roadmap's headline capability: turn a trip into recommendation
text by asking a real LLM. Like the weather/geocoding slices, it is built on
the DI seam in :mod:`ai_trip_planner.providers.base` — the HTTP *boundary* is
the injected :data:`~.base.Transport`, so the REAL request-build/parse cycle is
exercised offline in tests with the network mocked, not stubbed out. The
provider:

* takes a :class:`~.base.ProviderConfig` and an injected
  :data:`~.base.Transport` via **constructor injection** — no module-level or
  construction-time network/SDK call;
* builds a real Anthropic Messages API request (``POST {base_url}/v1/messages``)
  sourcing the API key from the environment variable *named* by
  ``config.api_key_env`` (the config never stores the secret itself), sending
  the ``x-api-key`` + ``anthropic-version`` headers the API requires;
* uses a documented current Claude model id — ``claude-opus-4-8``, the current
  Opus-family model per the ``claude-api`` skill's model catalog at build time
  (do NOT hardcode a stale model from memory);
* parses the real Anthropic messages-API response shape
  (``{"content": [{"type": "text", "text": ...}, ...]}``) into recommendation
  text;
* surfaces every failure (missing key, transport error, malformed/empty body)
  as a defined :class:`LLMProviderError` — never a silent empty string.

The transport receives a :class:`urllib.request.Request` (URL + method +
headers + JSON body), matching the production :func:`~.base.default_transport`
(:func:`urllib.request.urlopen`), which accepts a ``Request`` and performs the
POST when invoked. Tests inject a fake transport returning canned JSON.
"""

from __future__ import annotations

import json
import os
import urllib.request

from .base import ProviderConfig, Transport

# Anthropic Messages API endpoint (relative to ``base_url``) and version header.
# Sourced from the ``claude-api`` skill: POST /v1/messages, header
# ``anthropic-version: 2023-06-01``.
_MESSAGES_PATH = "/v1/messages"
_ANTHROPIC_VERSION = "2023-06-01"
# Current Claude model id per the skill's model catalog (Opus family). Not a
# remembered/stale id — the ``claude-api`` skill documents ``claude-opus-4-8``
# as the current, recommended default.
_DEFAULT_MODEL = "claude-opus-4-8"
_DEFAULT_MAX_TOKENS = 1024
_DEFAULT_TIMEOUT = 30.0


class LLMProviderError(RuntimeError):
    """Raised when an LLM recommendation cannot be produced or parsed.

    Covers a missing API key, a transport-level failure, and a malformed or
    empty response body. Carrying a single defined exception type means a
    failure is *surfaced* to the caller rather than swallowed into a silent,
    empty "success".
    """


class LLMProvider:
    """LLM recommendations client built on the injected transport + config.

    Constructor injection only: the HTTP boundary (``transport``) and the
    static metadata (``config``) are supplied by the caller, so the client is
    fully testable offline and performs no network work until a method is
    actually invoked.
    """

    def __init__(
        self,
        config: ProviderConfig,
        transport: Transport,
        *,
        model: str = _DEFAULT_MODEL,
        max_tokens: int = _DEFAULT_MAX_TOKENS,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> None:
        self.config = config
        self.transport = transport
        self._model = model
        self._max_tokens = max_tokens
        self._timeout = timeout

    # -- request ----------------------------------------------------------
    def _api_key(self) -> str:
        key = os.environ.get(self.config.api_key_env)
        if not key:
            raise LLMProviderError(
                f"LLM API key missing: environment variable "
                f"{self.config.api_key_env!r} is unset or empty"
            )
        return key

    def _build_request(self, prompt: str, api_key: str) -> urllib.request.Request:
        base = self.config.base_url.rstrip("/")
        url = f"{base}{_MESSAGES_PATH}"
        body = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        return urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "x-api-key": api_key,
                "anthropic-version": _ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
            method="POST",
        )

    def recommend(self, prompt: str) -> str:
        """Send ``prompt`` to the LLM and return parsed recommendation text.

        Raises :class:`LLMProviderError` on any missing key, transport failure,
        or malformed/empty response.
        """
        api_key = self._api_key()  # fails loud BEFORE any request is made
        request = self._build_request(prompt, api_key)

        try:
            response = self.transport(request, timeout=self._timeout)
            raw = response.read()
        except LLMProviderError:
            raise
        except Exception as exc:  # transport / network boundary failure
            raise LLMProviderError(
                f"LLM request to {self.config.name!r} failed: {exc}"
            ) from exc

        return self._parse(raw)

    # -- parse ------------------------------------------------------------
    @staticmethod
    def _parse(raw: bytes | str) -> str:
        try:
            payload = json.loads(raw)
            blocks = payload["content"]
            texts = [
                block["text"]
                for block in blocks
                if block.get("type", "text") == "text" and block.get("text")
            ]
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise LLMProviderError(
                f"malformed or empty LLM response: {exc}"
            ) from exc

        if not texts:
            raise LLMProviderError(
                "LLM response contained no recommendation text"
            )

        return "\n".join(texts)


def llm_provider_config() -> ProviderConfig:
    """Return the :class:`ProviderConfig` for the LLM recommendations provider.

    Consumed by the provider registry later. The ``api_key_env`` names the
    environment variable holding the Anthropic API key; the value is never
    stored in the config.
    """
    return ProviderConfig(
        name="anthropic",
        api_key_env="ANTHROPIC_API_KEY",
        base_url="https://api.anthropic.com",
        health_url="https://api.anthropic.com/v1/models",
    )


__all__ = [
    "LLMProvider",
    "LLMProviderError",
    "llm_provider_config",
]
