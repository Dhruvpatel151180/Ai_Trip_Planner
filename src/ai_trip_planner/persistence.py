"""JSON persistence core for saved trips.

The persisted unit is a **bundle** of a :class:`~ai_trip_planner.trip_request.TripRequest`
and the :class:`~ai_trip_planner.itinerary.Itinerary` it produced. The bundle
is required because ``Itinerary`` carries no trip metadata (destination, dates,
budget, interests, pace live only on ``TripRequest``); persisting the itinerary
alone would lose the context the user asked to preserve.

A ``SavedTrip`` is the shape::

    {
        "version": 1,
        "request": {destination, start_date, end_date, budget, interests, pace},
        "itinerary": {"days": {"<ISO date>": [{name, category, estimated_cost}, ...]}},
    }

The top-level ``version`` is explicit so the format is forward-evolvable. This
is a data/format contract — there is no DB in this project.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, Mapping

from .itinerary import Activity, DayPlan, Itinerary
from .trip_request import TripRequest

__all__ = [
    "SCHEMA_VERSION",
    "PersistenceError",
    "to_dict",
    "from_dict",
    "save_trip",
    "load_trip",
]

#: The current SavedTrip schema version. Bumped only on a breaking format change.
SCHEMA_VERSION = 1


class PersistenceError(Exception):
    """Raised when a saved trip cannot be read, parsed, or reconstructed.

    Wraps the low-level failure (missing file, invalid JSON, missing/typed
    field) in a single clear, typed error so callers never see a bare
    ``KeyError``/``JSONDecodeError``/``OSError`` traceback.
    """


def to_dict(request: TripRequest, itinerary: Itinerary) -> dict[str, Any]:
    """Return a JSON-serializable ``SavedTrip`` dict for the bundle.

    Dates become ISO strings, ``interests`` a list, every :class:`Activity` a
    ``{name, category, estimated_cost}`` mapping, and days are keyed by ISO date.
    """
    return {
        "version": SCHEMA_VERSION,
        "request": {
            "destination": request.destination,
            "start_date": request.start_date.isoformat(),
            "end_date": request.end_date.isoformat(),
            "budget": request.budget,
            "interests": list(request.interests),
            "pace": request.pace,
        },
        "itinerary": {
            "days": {
                day.date.isoformat(): [
                    {
                        "name": act.name,
                        "category": act.category,
                        "estimated_cost": act.estimated_cost,
                    }
                    for act in day.activities
                ]
                for day in itinerary.days
            }
        },
    }


def from_dict(data: Mapping[str, Any]) -> tuple[TripRequest, Itinerary]:
    """Reconstruct the ``(TripRequest, Itinerary)`` bundle — inverse of :func:`to_dict`.

    Raises :class:`PersistenceError` for any missing/mistyped field or an
    unsupported ``version``, so an incomplete payload never surfaces as a bare
    ``KeyError``/``TypeError``.
    """
    if not isinstance(data, Mapping):
        raise PersistenceError(
            f"saved trip must be a mapping, got {type(data).__name__}"
        )

    try:
        version = data["version"]
        if version != SCHEMA_VERSION:
            raise PersistenceError(
                f"unsupported saved-trip version {version!r}; "
                f"this build reads version {SCHEMA_VERSION}"
            )

        req = data["request"]
        request = TripRequest(
            destination=req["destination"],
            start_date=date.fromisoformat(req["start_date"]),
            end_date=date.fromisoformat(req["end_date"]),
            budget=float(req["budget"]),
            interests=tuple(req["interests"]),
            pace=req["pace"],
        )

        days_map = data["itinerary"]["days"]
        days = tuple(
            DayPlan(
                date=date.fromisoformat(iso_date),
                activities=tuple(
                    Activity(
                        name=act["name"],
                        category=act["category"],
                        estimated_cost=act["estimated_cost"],
                    )
                    for act in activities
                ),
            )
            # Sort by ISO date so day ordering is deterministic regardless of
            # key order in the on-disk JSON.
            for iso_date, activities in sorted(days_map.items())
        )
        itinerary = Itinerary(days=days)
    except PersistenceError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise PersistenceError(f"malformed saved trip: {exc}") from exc

    return request, itinerary


def save_trip(request: TripRequest, itinerary: Itinerary, path: str | Path) -> None:
    """Serialize the bundle and write it as JSON to ``path``."""
    data = to_dict(request, itinerary)
    Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_trip(path: str | Path) -> tuple[TripRequest, Itinerary]:
    """Read a saved trip from ``path`` and return the ``(TripRequest, Itinerary)`` bundle.

    Raises :class:`PersistenceError` if the file is missing, unreadable, not
    valid JSON, or structurally incomplete.
    """
    p = Path(path)
    try:
        raw = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise PersistenceError(f"cannot read saved trip at {p}: {exc}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PersistenceError(f"saved trip at {p} is not valid JSON: {exc}") from exc

    return from_dict(data)
