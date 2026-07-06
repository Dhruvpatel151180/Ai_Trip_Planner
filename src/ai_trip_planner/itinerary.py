"""Deterministic, day-by-day itinerary generation engine.

Turns a validated :class:`~ai_trip_planner.trip_request.TripRequest` into a
structured, day-by-day :class:`Itinerary`. This is the product's core: input
validation and diagnostics only describe a trip; this module *plans* one.

Design notes (consistent with the dependency-light ``src/ai_trip_planner``
layout):

* **Rule-based, not an LLM call.** No provider is wired into this repo, so
  generation is a pure, standard-library function over a fixed per-interest
  catalog. Identical input therefore yields identical output.
* **Interests drive categories.** Every activity's ``category`` is one of the
  request's ``interests`` — nothing outside that set ever appears.
* **Pace drives volume.** ``relaxed`` -> 2, ``moderate`` -> 3, ``packed`` -> 4
  activities per day.
* **Budget is intentionally NOT enforced here.** Cost allocation is a
  deliberate follow-on slice (``engine-budget``) that extends this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .trip_request import TripRequest

__all__ = [
    "Activity",
    "DayPlan",
    "Itinerary",
    "PACE_ACTIVITIES_PER_DAY",
    "generate_itinerary",
]

#: How many activities each pace packs into a single day.
PACE_ACTIVITIES_PER_DAY: dict[str, int] = {
    "relaxed": 2,
    "moderate": 3,
    "packed": 4,
}

#: Deterministic per-interest activity catalog. Keys are interest categories;
#: each value is an ordered pool of activity names drawn from in sequence. An
#: interest with no catalog entry falls back to :func:`_fallback_pool`.
_CATALOG: dict[str, tuple[str, ...]] = {
    "food": (
        "Local food market tour",
        "Signature regional dinner",
        "Street food crawl",
        "Hands-on cooking class",
    ),
    "history": (
        "Old town walking tour",
        "Landmark museum visit",
        "Historic district exploration",
        "Guided heritage-site tour",
    ),
    "nature": (
        "Scenic park stroll",
        "Botanical garden visit",
        "Riverside nature walk",
        "Sunset viewpoint hike",
    ),
    "art": (
        "Fine-art gallery visit",
        "Local artisan studio tour",
        "Public mural walking tour",
        "Contemporary art exhibition",
    ),
    "shopping": (
        "Central market browse",
        "Boutique district stroll",
        "Local craft souvenir hunt",
        "Flagship department store visit",
    ),
    "nightlife": (
        "Rooftop bar evening",
        "Live music venue visit",
        "Late-night food and drinks",
        "Neighbourhood pub crawl",
    ),
    "relaxation": (
        "Spa and wellness session",
        "Leisurely cafe afternoon",
        "Quiet garden retreat",
        "Thermal bath visit",
    ),
    "adventure": (
        "Guided outdoor excursion",
        "Adrenaline activity session",
        "Off-the-beaten-path trek",
        "Watersports afternoon",
    ),
}


@dataclass(frozen=True)
class Activity:
    """A single planned activity.

    ``category`` is always one of the request's interests.
    """

    category: str
    name: str

    def to_dict(self) -> dict[str, str]:
        return {"category": self.category, "name": self.name}


@dataclass(frozen=True)
class DayPlan:
    """One calendar day of the itinerary."""

    day_index: int
    date: date
    activities: tuple[Activity, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "day_index": self.day_index,
            "date": self.date.isoformat(),
            "activities": [activity.to_dict() for activity in self.activities],
        }


@dataclass(frozen=True)
class Itinerary:
    """A full, day-by-day trip plan."""

    destination: str
    days: tuple[DayPlan, ...]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable nested structure (dates as ISO strings)."""

        return {
            "destination": self.destination,
            "days": [day.to_dict() for day in self.days],
        }


def _fallback_pool(interest: str) -> tuple[str, ...]:
    """Deterministic activity names for an interest absent from the catalog."""

    label = interest.strip().title()
    return tuple(f"{label} experience {n}" for n in range(1, 5))


def _pool_for(interest: str) -> tuple[str, ...]:
    return _CATALOG.get(interest, _fallback_pool(interest))


def generate_itinerary(request: TripRequest) -> Itinerary:
    """Generate a deterministic day-by-day :class:`Itinerary` for ``request``.

    One :class:`DayPlan` is produced per calendar date from ``start_date`` to
    ``end_date`` inclusive. Each day holds ``pace``-many activities whose
    categories are drawn only from ``request.interests``, cycling through
    interests round-robin and through each interest's catalog in order.
    """

    per_day = PACE_ACTIVITIES_PER_DAY[request.pace]
    interests = request.interests
    num_days = (request.end_date - request.start_date).days + 1

    # Per-interest cursor so each interest's pool advances independently and
    # deterministically across the whole trip (avoids repeating the same name
    # every day while staying reproducible).
    cursors: dict[str, int] = {interest: 0 for interest in interests}

    days: list[DayPlan] = []
    for day_index in range(num_days):
        current_date = request.start_date + timedelta(days=day_index)
        activities: list[Activity] = []
        for slot in range(per_day):
            interest = interests[(day_index * per_day + slot) % len(interests)]
            pool = _pool_for(interest)
            name = pool[cursors[interest] % len(pool)]
            cursors[interest] += 1
            activities.append(Activity(category=interest, name=name))
        days.append(
            DayPlan(
                day_index=day_index,
                date=current_date,
                activities=tuple(activities),
            )
        )

    return Itinerary(destination=request.destination, days=tuple(days))
