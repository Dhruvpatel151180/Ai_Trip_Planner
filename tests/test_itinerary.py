"""Tests for the deterministic itinerary engine, including budget awareness."""
from __future__ import annotations

from datetime import date

import pytest

from ai_trip_planner.itinerary import (
    PACE_ACTIVITY_COUNTS,
    Activity,
    DayPlan,
    Itinerary,
    generate_itinerary,
)
from ai_trip_planner.trip_request import TripRequest, parse_trip_request


def _request(**overrides) -> TripRequest:
    base = dict(
        destination="Lisbon",
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 3),  # 3-day span
        budget=100_000.0,           # ample by default
        interests=("food", "art", "history"),
        pace="moderate",            # 3 activities/day
    )
    base.update(overrides)
    return TripRequest(**base)


# --- engine-core: skeleton generation ---------------------------------------

def test_day_count_equals_date_span():
    itin = generate_itinerary(_request())
    assert len(itin.days) == 3, f"expected 3 days, got {len(itin.days)}"
    assert [d.date for d in itin.days] == [
        date(2026, 8, 1),
        date(2026, 8, 2),
        date(2026, 8, 3),
    ]


def test_single_day_span():
    itin = generate_itinerary(_request(end_date=date(2026, 8, 1)))
    assert len(itin.days) == 1, f"expected 1 day, got {len(itin.days)}"


def test_per_day_count_matches_pace_mapping():
    for pace, expected in PACE_ACTIVITY_COUNTS.items():
        itin = generate_itinerary(_request(pace=pace))
        for day in itin.days:
            assert len(day.activities) == expected, (
                f"pace={pace}: day {day.date} had {len(day.activities)} "
                f"activities, expected {expected}"
            )


def test_categories_subset_of_interests():
    interests = ("food", "nature")
    itin = generate_itinerary(_request(interests=interests))
    for day in itin.days:
        for act in day.activities:
            assert act.category in interests, (
                f"activity {act.name!r} has category {act.category!r} "
                f"not in interests {interests}"
            )


# --- cost allocation (this slice) -------------------------------------------

def test_every_activity_has_positive_cost():
    itin = generate_itinerary(_request())
    all_acts = [a for day in itin.days for a in day.activities]
    assert all_acts, "expected at least one activity"
    for act in all_acts:
        assert act.estimated_cost > 0, (
            f"activity {act.name!r} has non-positive cost {act.estimated_cost}"
        )


def test_total_estimated_cost_equals_sum():
    itin = generate_itinerary(_request())
    expected = sum(a.estimated_cost for day in itin.days for a in day.activities)
    assert itin.total_estimated_cost == pytest.approx(expected), (
        f"total_estimated_cost {itin.total_estimated_cost} != sum {expected}"
    )
    # distinct from a wrong impl that returns 0 or the count
    assert itin.total_estimated_cost > 0


def test_tight_budget_is_honored():
    # Build the naive (budget-ignoring) plan to learn its cost, then pick a
    # budget strictly below it so a no-op stub would FAIL this assertion.
    ample = generate_itinerary(_request(budget=1_000_000.0))
    naive_total = ample.total_estimated_cost
    tight = naive_total / 2.0
    assert tight < naive_total  # sanity: the budget really is binding

    itin = generate_itinerary(_request(budget=tight))
    assert itin.total_estimated_cost <= tight, (
        f"total {itin.total_estimated_cost} exceeds tight budget {tight}"
    )
    # and it must still contain at least one activity — reduction, not wipeout
    assert any(day.activities for day in itin.days)


def test_ample_budget_keeps_full_pace_counts():
    interests = ("food", "art", "history")
    req = _request(interests=interests, pace="packed", budget=1_000_000.0)
    itin = generate_itinerary(req)
    expected_per_day = PACE_ACTIVITY_COUNTS["packed"]
    for day in itin.days:
        assert len(day.activities) == expected_per_day, (
            f"ample budget dropped activities: day {day.date} had "
            f"{len(day.activities)}, expected {expected_per_day}"
        )
        for act in day.activities:
            assert act.category in interests


def test_reduction_is_deterministic():
    ample = generate_itinerary(_request(budget=1_000_000.0))
    tight = ample.total_estimated_cost * 0.6
    first = generate_itinerary(_request(budget=tight))
    second = generate_itinerary(_request(budget=tight))
    sig = lambda it: [
        [(a.name, a.category, a.estimated_cost) for a in d.activities]
        for d in it.days
    ]
    assert sig(first) == sig(second), "reduction is not deterministic"


# --- end-to-end -------------------------------------------------------------

def test_end_to_end_from_parse_trip_request():
    payload = {
        "destination": "Kyoto",
        "start_date": "2026-09-10",
        "end_date": "2026-09-13",  # 4-day span
        "budget": 900.0,           # tight enough to bind against naive plan
        "interests": ["food", "history", "nature"],
        "pace": "moderate",        # 3/day
    }
    request = parse_trip_request(payload)
    itin = generate_itinerary(request)

    # day count == date span (inclusive)
    assert len(itin.days) == 4
    # per-day count == pace mapping is only guaranteed when budget is ample;
    # here we assert the invariants that always hold:
    for day in itin.days:
        for act in day.activities:
            assert act.category in request.interests
            assert act.estimated_cost > 0
    # budget honored end-to-end
    assert itin.total_estimated_cost <= request.budget, (
        f"e2e total {itin.total_estimated_cost} exceeds budget {request.budget}"
    )


def test_end_to_end_ample_budget_full_counts():
    payload = {
        "destination": "Kyoto",
        "start_date": "2026-09-10",
        "end_date": "2026-09-13",
        "budget": 1_000_000.0,
        "interests": ["food", "history", "nature"],
        "pace": "moderate",
    }
    request = parse_trip_request(payload)
    itin = generate_itinerary(request)
    assert len(itin.days) == 4
    for day in itin.days:
        assert len(day.activities) == PACE_ACTIVITY_COUNTS["moderate"]
        for act in day.activities:
            assert act.category in request.interests
    assert itin.total_estimated_cost <= request.budget
