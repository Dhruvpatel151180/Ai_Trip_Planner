"""Deterministic, rule-based itinerary engine.

The engine turns a validated :class:`~ai_trip_planner.trip_request.TripRequest`
into a day-by-day :class:`Itinerary`. Generation honors three dimensions:

* **dates**   — one :class:`DayPlan` per calendar day in the inclusive span.
* **pace**    — the number of activities per day (see ``PACE_ACTIVITY_COUNTS``).
* **interests** — every activity's ``category`` is one of the request interests.

This slice adds the **budget** dimension: each :class:`Activity` carries a
positive ``estimated_cost``, the itinerary exposes ``total_estimated_cost``,
and when the naive pace-mapped plan would exceed ``request.budget`` the plan is
deterministically reduced until it fits.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .trip_request import TripRequest

# Pace -> activities per day. This mapping is the engine-core contract.
PACE_ACTIVITY_COUNTS: dict[str, int] = {
    "relaxed": 2,
    "moderate": 3,
    "packed": 4,
}

# Seeded per-activity costs, grouped by interest category. Every cost is
# strictly positive. Ordering is stable so generation is deterministic.
_CATALOG: dict[str, tuple[tuple[str, float], ...]] = {
    "food": (
        ("Market breakfast", 25.0),
        ("Street food tour", 45.0),
        ("Cooking class", 95.0),
        ("Tasting menu dinner", 180.0),
    ),
    "art": (
        ("Sculpture garden", 15.0),
        ("Gallery walk", 20.0),
        ("Modern art museum", 30.0),
        ("Hands-on art workshop", 70.0),
    ),
    "history": (
        ("History museum", 22.0),
        ("Old town walking tour", 28.0),
        ("Castle entry", 40.0),
        ("Guided ruins tour", 60.0),
    ),
    "nature": (
        ("Scenic viewpoint", 5.0),
        ("Coastal hike", 12.0),
        ("Botanical garden", 18.0),
        ("Guided kayak trip", 55.0),
    ),
    "shopping": (
        ("Artisan market stroll", 10.0),
        ("Boutique district", 35.0),
        ("Department store haul", 120.0),
        ("Vintage market", 24.0),
    ),
    "nightlife": (
        ("Live music bar", 30.0),
        ("Rooftop cocktails", 55.0),
        ("Jazz club", 40.0),
        ("Night food crawl", 48.0),
    ),
}


@dataclass(frozen=True)
class Activity:
    """A single scheduled activity with an estimated cost."""

    name: str
    category: str
    estimated_cost: float

    def __post_init__(self) -> None:
        if self.estimated_cost <= 0:
            raise ValueError(
                f"estimated_cost must be positive, got {self.estimated_cost}"
            )


@dataclass(frozen=True)
class DayPlan:
    """The plan for a single calendar day."""

    date: date
    activities: tuple[Activity, ...]


@dataclass(frozen=True)
class Itinerary:
    """A full multi-day itinerary."""

    days: tuple[DayPlan, ...]

    @property
    def total_estimated_cost(self) -> float:
        """Sum of every activity's estimated cost across all days."""
        return sum(
            act.estimated_cost for day in self.days for act in day.activities
        )


def _variants(category: str) -> tuple[tuple[str, float], ...]:
    """Return the (name, cost) templates for a category.

    Known categories come from ``_CATALOG``; any other interest gets a
    deterministic synthetic set so unusual interests still produce a plan.
    """
    known = _CATALOG.get(category)
    if known is not None:
        return known
    return tuple(
        (f"{category.title()} experience {i + 1}", 20.0 + 10.0 * i)
        for i in range(4)
    )


def _naive_activities(request: TripRequest, day_index: int) -> list[Activity]:
    """Build the pace-mapped activities for one day, ignoring budget.

    Categories round-robin over ``request.interests`` across the whole trip so
    every category is drawn from the requested interests, and variants cycle
    within each category to avoid trivial repetition.
    """
    per_day = PACE_ACTIVITY_COUNTS[request.pace]
    interests = request.interests
    activities: list[Activity] = []
    for slot in range(per_day):
        global_slot = day_index * per_day + slot
        category = interests[global_slot % len(interests)]
        variants = _variants(category)
        name, cost = variants[global_slot % len(variants)]
        activities.append(
            Activity(name=name, category=category, estimated_cost=cost)
        )
    return activities


def _reduce_to_budget(
    day_activities: list[list[Activity]], budget: float
) -> list[list[Activity]]:
    """Deterministically drop the costliest activities until within budget.

    Removal order: highest cost first; ties broken by later day, then later
    slot, so the result is stable across runs. Stops as soon as the running
    total is at or below ``budget``.
    """
    # Flatten with stable coordinates for deterministic tie-breaking.
    flat: list[tuple[int, int, Activity]] = []
    for d_idx, acts in enumerate(day_activities):
        for s_idx, act in enumerate(acts):
            flat.append((d_idx, s_idx, act))

    total = sum(item[2].estimated_cost for item in flat)
    if total <= budget:
        return day_activities

    # Sort candidates for removal: costliest first, then latest position.
    removal_order = sorted(
        flat,
        key=lambda item: (item[2].estimated_cost, item[0], item[1]),
        reverse=True,
    )

    removed: set[tuple[int, int]] = set()
    for d_idx, s_idx, act in removal_order:
        if total <= budget:
            break
        removed.add((d_idx, s_idx))
        total -= act.estimated_cost

    return [
        [act for s_idx, act in enumerate(acts) if (d_idx, s_idx) not in removed]
        for d_idx, acts in enumerate(day_activities)
    ]


def generate_itinerary(request: TripRequest) -> Itinerary:
    """Generate a deterministic, budget-aware itinerary for ``request``."""
    span_days = (request.end_date - request.start_date).days + 1

    naive: list[list[Activity]] = [
        _naive_activities(request, day_index) for day_index in range(span_days)
    ]

    fitted = _reduce_to_budget(naive, request.budget)

    days = tuple(
        DayPlan(
            date=request.start_date + timedelta(days=day_index),
            activities=tuple(fitted[day_index]),
        )
        for day_index in range(span_days)
    )
    return Itinerary(days=days)
