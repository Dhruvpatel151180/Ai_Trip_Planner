"""Concrete weather provider client (first real request/parse slice).

This is the first concrete proof that the DI seam in
:mod:`ai_trip_planner.providers.base` carries a REAL request/parse cycle with
the network *boundary* mocked — not the core stubbed out. The provider:

* takes a :class:`~.base.ProviderConfig` and an injected
  :data:`~.base.Transport` via **constructor injection** — no module-level or
  construction-time network call;
* builds a real OpenWeatherMap request URL from ``config.base_url`` plus query
  parameters, sourcing the API key from the environment variable *named* by
  ``config.api_key_env`` (the config never stores the secret itself);
* parses the real OpenWeatherMap ``/data/2.5/weather`` JSON response shape into
  a typed :class:`WeatherResult`;
* surfaces every failure (transport error, missing key, malformed/empty body)
  as a defined :class:`WeatherProviderError` — never a silent zeroed success.

Tests inject a fake transport returning canned JSON; production binds the real
:func:`~.base.default_transport`.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from urllib.parse import quote_plus

from .base import ProviderConfig, Transport

# OpenWeatherMap current-weather endpoint (relative to ``base_url``).
_WEATHER_PATH = "/data/2.5/weather"
_DEFAULT_TIMEOUT = 5.0


class WeatherProviderError(RuntimeError):
    """Raised when a weather request cannot be completed or parsed.

    Covers a missing API key, a transport-level failure, and a malformed or
    empty response body. Carrying a single defined exception type means a
    failure is *surfaced* to the caller rather than swallowed into a silent,
    zeroed "success".
    """


@dataclass(frozen=True)
class WeatherResult:
    """Typed result of a successful weather lookup.

    Attributes
    ----------
    location:
        The resolved location name echoed by the provider.
    temperature_c:
        Current temperature in degrees Celsius.
    conditions:
        Human-readable weather description (e.g. ``"scattered clouds"``).
    """

    location: str
    temperature_c: float
    conditions: str


class WeatherProvider:
    """Weather client built on the injected transport + provider config.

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
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> None:
        self.config = config
        self.transport = transport
        self._timeout = timeout

    # -- request ----------------------------------------------------------
    def _api_key(self) -> str:
        key = os.environ.get(self.config.api_key_env)
        if not key:
            raise WeatherProviderError(
                f"weather API key missing: environment variable "
                f"{self.config.api_key_env!r} is unset or empty"
            )
        return key

    def _build_url(self, city: str, api_key: str) -> str:
        base = self.config.base_url.rstrip("/")
        query = (
            f"q={quote_plus(city)}"
            f"&appid={quote_plus(api_key)}"
            f"&units=metric"
        )
        return f"{base}{_WEATHER_PATH}?{query}"

    def current_weather(self, city: str) -> WeatherResult:
        """Fetch and parse current weather for ``city``.

        Raises :class:`WeatherProviderError` on any missing key, transport
        failure, or malformed/empty response.
        """
        api_key = self._api_key()  # fails loud BEFORE any request is made
        url = self._build_url(city, api_key)

        try:
            response = self.transport(url, timeout=self._timeout)
            raw = response.read()
        except WeatherProviderError:
            raise
        except Exception as exc:  # transport / network boundary failure
            raise WeatherProviderError(
                f"weather request to {self.config.name!r} failed: {exc}"
            ) from exc

        return self._parse(raw)

    # -- parse ------------------------------------------------------------
    @staticmethod
    def _parse(raw: bytes | str) -> WeatherResult:
        try:
            payload = json.loads(raw)
            main = payload["main"]
            temperature_c = float(main["temp"])
            weather0 = payload["weather"][0]
            conditions = weather0.get("description") or weather0["main"]
            location = payload["name"]
        except (
            json.JSONDecodeError,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
        ) as exc:
            raise WeatherProviderError(
                f"malformed or empty weather response: {exc}"
            ) from exc

        if not conditions or not location:
            raise WeatherProviderError(
                "weather response missing location or conditions"
            )

        return WeatherResult(
            location=location,
            temperature_c=temperature_c,
            conditions=conditions,
        )


def weather_provider_config() -> ProviderConfig:
    """Return the :class:`ProviderConfig` for the weather provider.

    Consumed by the provider registry later. The ``api_key_env`` names the
    environment variable holding the OpenWeatherMap API key; the value is never
    stored in the config.
    """
    return ProviderConfig(
        name="openweather",
        api_key_env="OPENWEATHER_API_KEY",
        base_url="https://api.openweathermap.org",
        health_url="https://api.openweathermap.org/data/2.5/weather",
    )


__all__ = [
    "WeatherProvider",
    "WeatherProviderError",
    "WeatherResult",
    "weather_provider_config",
]
