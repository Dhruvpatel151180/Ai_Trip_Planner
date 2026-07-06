"""Default provider-registry assembly + diagnostics wiring.

This is the terminal integration slice: it connects the concrete provider
configs (weather, geocoding, LLM) to the modular health-check utility so the
diagnostics run can actually validate every registered external provider's API
key and network reachability — not just each provider client in isolation.

Two pieces:

* :func:`default_registry` — build the production :class:`ProviderRegistry`
  populated with the weather, geocoding, and LLM :class:`ProviderConfig`\\ s
  from their factories.
* :func:`provider_checks` — turn a registry into a flat list of zero-argument
  diagnostics checks: per registered provider, one
  :func:`~diagnostics.checks.check_api_key` bound to ``config.api_key_env`` and
  one :func:`~diagnostics.checks.check_network` bound to ``config.health_url``.
  The two existing boundary functions are *reused* — no new check logic — and
  their ``env`` / ``opener`` boundaries are injectable so the whole path is
  testable offline. Production leaves them ``None`` so the checks fall back to
  ``os.environ`` and the real ``urllib.request.urlopen``.
"""

from __future__ import annotations

from typing import Callable, List, Mapping, Optional

from diagnostics.checks import CheckResult, check_api_key, check_network

from .base import ProviderRegistry
from .geocoding import geocoding_provider_config
from .llm import llm_provider_config
from .weather import weather_provider_config


def default_registry() -> ProviderRegistry:
    """Return the production registry populated with every provider config.

    Registers, in order, the weather, geocoding, and LLM configs sourced from
    their respective factory functions. Registration order is preserved by the
    registry, so the emitted checks come out weather → geocoding → LLM.
    """
    registry = ProviderRegistry()
    registry.register(weather_provider_config())
    registry.register(geocoding_provider_config())
    registry.register(llm_provider_config())
    return registry


def provider_checks(
    registry: ProviderRegistry,
    *,
    env: Optional[Mapping[str, str]] = None,
    opener: Optional[Callable[..., object]] = None,
) -> List[Callable[[], CheckResult]]:
    """Emit two zero-argument diagnostics checks per registered provider.

    For each :class:`ProviderConfig` in ``registry`` (in registration order)
    this appends:

    * a :func:`~diagnostics.checks.check_api_key` bound to
      ``config.api_key_env``, and
    * a :func:`~diagnostics.checks.check_network` bound to
      ``config.health_url``.

    ``env`` and ``opener`` are the injectable boundaries forwarded straight to
    the underlying checks; leave them ``None`` (the production default) to use
    ``os.environ`` and the real network opener. Each returned callable is
    zero-argument so :func:`~diagnostics.checks.run_all_checks` can invoke it
    uniformly alongside the base checks.
    """
    checks: List[Callable[[], CheckResult]] = []
    for config in registry:
        # ``config=config`` binds the current config per-iteration (avoids the
        # classic late-binding closure bug where every lambda would see the
        # last config). ``env`` / ``opener`` are loop-invariant, so capturing
        # them from the enclosing scope is safe.
        checks.append(
            lambda config=config: check_api_key(config.api_key_env, env=env)
        )
        checks.append(
            lambda config=config: check_network(config.health_url, opener=opener)
        )
    return checks


__all__ = ["default_registry", "provider_checks"]
