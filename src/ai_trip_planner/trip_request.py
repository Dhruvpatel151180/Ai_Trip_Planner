"""Immutable trip request model and validating parser.

Vendored to match the ``trip-inputs`` slice so this module can be developed
and tested in isolation before that PR merges. Identical construction &
validation contract.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

# Closed set of accepted planning paces.
VALID_PACES = ("relaxed", "moderate", "packed")


@dataclass(frozen=True)
class TripRequest:
    """A validated, immutable trip request."""

    destination: str
    start_date: date
    end_date: date
    budget: float
    interests: tuple[str, ...]
    pace: str


def _parse_date(value: object, field: str) -> date:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:  # pragma: no cover - message asserted below
            raise ValueError(f"{field} is not a valid ISO date: {value!r}") from exc
    raise ValueError(f"{field} must be an ISO date string or date, got {type(value).__name__}")


def parse_trip_request(payload: dict) -> TripRequest:
    """Validate a raw payload and build a :class:`TripRequest`.

    Raises ``ValueError`` for any invalid field.
    """
    destination = payload.get("destination")
    if not isinstance(destination, str) or not destination.strip():
        raise ValueError("destination must be a non-empty string")

    start_date = _parse_date(payload.get("start_date"), "start_date")
    end_date = _parse_date(payload.get("end_date"), "end_date")
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date")

    budget = payload.get("budget")
    if not isinstance(budget, (int, float)) or isinstance(budget, bool) or budget <= 0:
        raise ValueError("budget must be a positive number")

    interests_raw = payload.get("interests")
    if not isinstance(interests_raw, (list, tuple)) or len(interests_raw) == 0:
        raise ValueError("interests must be a non-empty list")
    interests = tuple(str(i).strip() for i in interests_raw)
    if any(not i for i in interests):
        raise ValueError("interests must not contain empty values")

    pace = payload.get("pace")
    if pace not in VALID_PACES:
        raise ValueError(f"pace must be one of {VALID_PACES}, got {pace!r}")

    return TripRequest(
        destination=destination.strip(),
        start_date=start_date,
        end_date=end_date,
        budget=float(budget),
        interests=interests,
        pace=pace,
    )
