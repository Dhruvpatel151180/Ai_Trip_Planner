"""Concrete geocoding provider client (maps vertical slice).

Geocoding is the mapping capability the itinerary engine will later consume to
place activities at real coordinates. This slice proves the DI seam in
:mod:`ai_trip_planner.providers.base` carries a REAL request/parse cycle for a
second provider, with the network *boundary* mocked — not the core stubbed out.
The provider:

* takes a :class:`~.base.ProviderConfig` and an injected
  :data:`~.base.Transport` via **constructor injection** — no module-level or
  construction-time network call;
* builds a real OpenCage Geocoder request URL from ``config.base_url`` plus
  query parameters, sourcing the API key from the environment variable *named*
  by ``config.api_key_env`` (the config never stores the secret itself);
* parses the real OpenCage ``/geocode/v1/json`` response shape into a typed
  :class:`GeocodingResult` (``lat`` / ``lon`` / ``display_name``);
* surfaces every failure (transport error, missing key, malformed/empty body,
  zero results) as a defined :class:`GeocodingProviderError` — never a silent
  zeroed success.

Tests inject a fake transport returning canned JSON; production binds the real
:func:`~.base.default_transport`.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from urllib.parse import quote_plus

from .base import ProviderConfig, Transport

# OpenCage forward-geocoding endpoint (relative to ``base_url``).
_GEOCODE_PATH = "/geocode/v1/json"
_DEFAULT_TIMEOUT = 5.0


class GeocodingProviderError(RuntimeError):
    """Raised when a geocoding request cannot be completed or parsed.

    Covers a missing API key, a transport-level failure, a malformed or empty
    response body, and a well-formed response with zero results. Carrying a
    single defined exception type means a failure is *surfaced* to the caller
    rather than swallowed into a silent, zeroed "success".
    """


@dataclass(frozen=True)
class GeocodingResult:
    """Typed result of a successful place-name lookup.

    Attributes
    ----------
    display_name:
        Human-readable label of the resolved place (e.g. ``"Paris, France"``).
    lat:
        Latitude in decimal degrees.
    lon:
        Longitude in decimal degrees.
    """

    display_name: str
    lat: float
    lon: float


class GeocodingProvider:
    """Geocoding client built on the injected transport + provider config.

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
            raise GeocodingProviderError(
                f"geocoding API key missing: environment variable "
                f"{self.config.api_key_env!r} is unset or empty"
            )
        return key

    def _build_url(self, place: str, api_key: str) -> str:
        base = self.config.base_url.rstrip("/")
        query = (
            f"q={quote_plus(place)}"
            f"&key={quote_plus(api_key)}"
            f"&limit=1"
        )
        return f"{base}{_GEOCODE_PATH}?{query}"

    def geocode(self, place: str) -> GeocodingResult:
        """Resolve ``place`` to coordinates.

        Raises :class:`GeocodingProviderError` on any missing key, transport
        failure, malformed/empty response, or zero-result response.
        """
        api_key = self._api_key()  # fails loud BEFORE any request is made
        url = self._build_url(place, api_key)

        try:
            response = self.transport(url, timeout=self._timeout)
            raw = response.read()
        except GeocodingProviderError:
            raise
        except Exception as exc:  # transport / network boundary failure
            raise GeocodingProviderError(
                f"geocoding request to {self.config.name!r} failed: {exc}"
            ) from exc

        return self._parse(raw)

    # -- parse ------------------------------------------------------------
    @staticmethod
    def _parse(raw: bytes | str) -> GeocodingResult:
        try:
            payload = json.loads(raw)
            results = payload["results"]
            first = results[0]  # IndexError -> zero results -> surfaced below
            geometry = first["geometry"]
            lat = float(geometry["lat"])
            lon = float(geometry["lng"])
            display_name = first["formatted"]
        except (
            json.JSONDecodeError,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
        ) as exc:
            raise GeocodingProviderError(
                f"malformed, empty, or zero-result geocoding response: {exc}"
            ) from exc

        if not display_name:
            raise GeocodingProviderError(
                "geocoding response missing a place label"
            )

        return GeocodingResult(display_name=display_name, lat=lat, lon=lon)


def geocoding_provider_config() -> ProviderConfig:
    """Return the :class:`ProviderConfig` for the geocoding provider.

    Consumed by the provider registry later. The ``api_key_env`` names the
    environment variable holding the OpenCage API key; the value is never
    stored in the config.
    """
    return ProviderConfig(
        name="opencage",
        api_key_env="OPENCAGE_API_KEY",
        base_url="https://api.opencagedata.com",
        health_url="https://api.opencagedata.com/geocode/v1/json",
    )


__all__ = [
    "GeocodingProvider",
    "GeocodingProviderError",
    "GeocodingResult",
    "geocoding_provider_config",
]
