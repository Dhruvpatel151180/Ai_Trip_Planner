"""External-API integration layer for the AI Trip Planner.

This package is the seam on which each concrete provider (weather, maps /
geocoding, LLM recommendations) lands as an independent slice. The shared
foundation lives in :mod:`ai_trip_planner.providers.base`.

Nothing here performs a real network or SDK call at import or construction
time; the HTTP boundary is an injectable :data:`~.base.Transport`.
"""

from .base import (
    DuplicateProviderError,
    Provider,
    ProviderConfig,
    ProviderRegistry,
    Transport,
    default_transport,
)

__all__ = [
    "Transport",
    "default_transport",
    "ProviderConfig",
    "Provider",
    "ProviderRegistry",
    "DuplicateProviderError",
]
