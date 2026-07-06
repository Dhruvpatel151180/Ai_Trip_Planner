"""Shared foundation for the external-API integration layer.

This module is the *seam* on which every concrete provider client is built.
It deliberately performs **no** network or SDK work at import or construction
time — the HTTP boundary is injected as a :data:`Transport` callable, mirroring
the ``opener`` seam of :func:`ai_trip_planner.diagnostics.checks.check_network`.
That dependency-injection posture is what makes each concrete provider
independently testable offline: a test passes a fake transport, production
binds the real one.

The pieces:

* :data:`Transport`   — the injectable HTTP-boundary callable type.
* :func:`default_transport` — the production default, binding the real
  :func:`urllib.request.urlopen`. It is a function (not a stub) that performs
  the real call only when *invoked*, never at import time.
* :class:`ProviderConfig` — a frozen dataclass of static provider metadata.
* :class:`Provider`   — a :class:`typing.Protocol` describing the contract a
  concrete client must satisfy. Clients take a ``ProviderConfig`` and a
  ``Transport`` via constructor injection so they are swappable/testable.
* :class:`ProviderRegistry` — register / lookup / iterate over configs.
"""

from __future__ import annotations

import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, Iterator, Protocol, runtime_checkable

# ---------------------------------------------------------------------------
# The injectable HTTP boundary
# ---------------------------------------------------------------------------
# A ``Transport`` is any callable that, given a URL (and optional timeout),
# returns some response object. This mirrors ``check_network``'s ``opener``
# seam: production binds the real ``urllib.request.urlopen``; a test binds a
# fake that returns canned bytes. The type is intentionally permissive about
# the return value so a fake can hand back whatever a concrete client parses.
Transport = Callable[..., object]


def default_transport() -> Transport:
    """Return the production HTTP transport.

    Binds the real :func:`urllib.request.urlopen`. No network call happens
    here — the returned callable performs the request only when *invoked* by
    a concrete provider client. Kept as a factory (rather than a bare module
    attribute) so a provider's default argument can defer to it lazily and
    so it can be overridden centrally later without touching call sites.
    """
    return urllib.request.urlopen


# ---------------------------------------------------------------------------
# Static provider metadata
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ProviderConfig:
    """Immutable description of a single external provider.

    Attributes
    ----------
    name:
        Stable identifier used as the registry key (e.g. ``"openweather"``).
    api_key_env:
        Name of the environment variable holding the provider's API key
        (e.g. ``"OPENWEATHER_API_KEY"``). The *value* is never stored here —
        only the variable name — so a config carries no secret.
    base_url:
        Base URL for the provider's API endpoints.
    health_url:
        URL a diagnostics check can hit to verify connectivity.
    """

    name: str
    api_key_env: str
    base_url: str
    health_url: str


# ---------------------------------------------------------------------------
# The provider contract
# ---------------------------------------------------------------------------
@runtime_checkable
class Provider(Protocol):
    """Structural contract every concrete provider client satisfies.

    A concrete client is constructed with a :class:`ProviderConfig` and a
    :data:`Transport` (constructor injection) and exposes them so callers and
    diagnostics can introspect the client without reaching into internals.
    Concrete method signatures (fetch/geocode/recommend/...) are defined by
    each provider; this Protocol pins only the shared, injected surface.
    """

    config: ProviderConfig
    transport: Transport


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
class DuplicateProviderError(KeyError):
    """Raised when registering a provider name that is already registered."""


class ProviderRegistry:
    """Register, look up, and iterate over :class:`ProviderConfig`\\ s.

    Registration is deterministic about collisions: registering a name that
    already exists raises :class:`DuplicateProviderError` rather than silently
    overwriting the earlier config. Use :meth:`replace` to intentionally
    override an existing entry.
    """

    def __init__(self) -> None:
        self._configs: Dict[str, ProviderConfig] = {}

    def register(self, config: ProviderConfig) -> ProviderConfig:
        """Register ``config`` under its ``name``.

        Raises :class:`DuplicateProviderError` if the name is already
        registered. Returns the registered config for convenient chaining.
        """
        if config.name in self._configs:
            raise DuplicateProviderError(
                f"Provider {config.name!r} is already registered"
            )
        self._configs[config.name] = config
        return config

    def replace(self, config: ProviderConfig) -> ProviderConfig:
        """Register ``config``, overwriting any existing entry with its name."""
        self._configs[config.name] = config
        return config

    def get(self, name: str) -> ProviderConfig:
        """Return the config registered under ``name``.

        Raises :class:`KeyError` if no such provider is registered.
        """
        return self._configs[name]

    def __contains__(self, name: object) -> bool:
        return name in self._configs

    def __len__(self) -> int:
        return len(self._configs)

    def __iter__(self) -> Iterator[ProviderConfig]:
        """Iterate over registered configs in registration order."""
        return iter(self._configs.values())

    def names(self) -> Iterator[str]:
        """Iterate over registered provider names in registration order."""
        return iter(self._configs.keys())


__all__ = [
    "Transport",
    "default_transport",
    "ProviderConfig",
    "Provider",
    "ProviderRegistry",
    "DuplicateProviderError",
]
