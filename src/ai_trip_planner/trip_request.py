"""The ``TripRequest`` input model for the itinerary-generation engine.

This is the foundational, validated data model every downstream slice
(generation, formatting, output) consumes. ``parse_trip_request`` turns raw
input (e.g. a JSON-decoded ``dict``) into a validated :class:`TripRequest`, or
raises :class:`TripRequestValidationError` describing the first offending field.

Dependency-light on purpose: standard-library dataclasses + explicit
validators, consistent with the ``src/ai_trip_planner`` layout.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Mapping

__all__ = [
    "ALLOWED_PACES",
    "TripRequest",
    "TripRequestValidationError",
    "parse_trip_request",
]

#: The closed set of accepted trip paces.
ALLOWED_PACES: tuple[str, ...] = ("relaxed", "moderate", "packed")


class TripRequestValidationError(ValueError):
    """Raised when raw input cannot be validated into a :class:`TripRequest`."""


@dataclass(frozen=True)
class TripRequest:
    """A validated trip request.

    Instances are immutable; construct them via :func:`parse_trip_request`,
    which enforces every validation rule.
    """

    destination: str
    start_date: date
    end_date: date
    budget: float
    interests: tuple[str, ...]
    pace: str


def _coerce_date(value: Any, field: str) -> date:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise TripRequestValidationError(
                f"{field} must be an ISO date (YYYY-MM-DD): {value!r}"
            ) from exc
    raise TripRequestValidationError(
        f"{field} must be a date or ISO date string, got {type(value).__name__}"
    )


def parse_trip_request(data: Mapping[str, Any]) -> TripRequest:
    """Validate raw ``data`` and return a :class:`TripRequest`.

    Raises :class:`TripRequestValidationError` for the first rule that fails.
    """

    if not isinstance(data, Mapping):
        raise TripRequestValidationError(
            f"trip request input must be a mapping, got {type(data).__name__}"
        )

    # destination: non-empty string
    destination = data.get("destination")
    if not isinstance(destination, str) or not destination.strip():
        raise TripRequestValidationError("destination must be a non-empty string")
    destination = destination.strip()

    # dates: both required, end_date >= start_date
    if "start_date" not in data:
        raise TripRequestValidationError("start_date is required")
    if "end_date" not in data:
        raise TripRequestValidationError("end_date is required")
    start_date = _coerce_date(data["start_date"], "start_date")
    end_date = _coerce_date(data["end_date"], "end_date")
    if end_date < start_date:
        raise TripRequestValidationError(
            f"end_date ({end_date}) must be on or after start_date ({start_date})"
        )

    # budget: strictly positive amount
    budget = data.get("budget")
    if isinstance(budget, bool) or not isinstance(budget, (int, float)):
        raise TripRequestValidationError("budget must be a positive number")
    if budget <= 0:
        raise TripRequestValidationError(
            f"budget must be a positive amount, got {budget}"
        )

    # interests: non-empty list of non-empty strings
    interests = data.get("interests")
    if not isinstance(interests, (list, tuple)) or len(interests) == 0:
        raise TripRequestValidationError(
            "interests must be a non-empty list of strings"
        )
    if not all(isinstance(item, str) and item.strip() for item in interests):
        raise TripRequestValidationError(
            "interests must contain only non-empty strings"
        )

    # pace: constrained to the allowed set
    pace = data.get("pace")
    if pace not in ALLOWED_PACES:
        raise TripRequestValidationError(
            f"pace must be one of {ALLOWED_PACES}, got {pace!r}"
        )

    return TripRequest(
        destination=destination,
        start_date=start_date,
        end_date=end_date,
        budget=float(budget),
        interests=tuple(interests),
        pace=pace,
    )
