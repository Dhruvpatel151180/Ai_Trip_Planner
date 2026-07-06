"""Tests for the deterministic day-by-day itinerary generation engine."""

import json
from datetime import date

import pytest

from ai_trip_planner.itinerary import (
    Activity,
    DayPlan,
    Itinerary,
    generate_itinerary,
)
from ai_trip_planner.trip_request import TripRequest


def _request(**overrides) -> TripRequest:
    """Build a TripRequest with ample budget so budget-slice work stays green."""

    params = {
        "destination": "Kyoto",
        "start_date": date(2026, 4, 1),
        "end_date": date(2026, 4, 3),
        "budget": 1_000_000.0,
        "interests": ("food", "history"),
        "pace": "moderate",
    }
    params.update(overrides)
    return TripRequest(**params)


def test_one_dayplan_per_calendar_date_consecutive_from_start():
    # 3-day inclusive range -> exactly 3 DayPlans on consecutive dates.
    req = _request(start_date=date(2026, 4, 1), end_date=date(2026, 4, 3))
    itinerary = generate_itinerary(req)

    assert isinstance(itinerary, Itinerary)
    assert len(itinerary.days) == 3, f"expected 3 days, got {len(itinerary.days)}"
    assert [d.date for d in itinerary.days] == [
        date(2026, 4, 1),
        date(2026, 4, 2),
        date(2026, 4, 3),
    ], "day dates must be consecutive from start_date"
    assert [d.day_index for d in itinerary.days] == [0, 1, 2]


def test_single_day_range_yields_one_day():
    req = _request(start_date=date(2026, 5, 10), end_date=date(2026, 5, 10))
    itinerary = generate_itinerary(req)
    assert len(itinerary.days) == 1
    assert itinerary.days[0].date == date(2026, 5, 10)


@pytest.mark.parametrize(
    "pace,expected",
    [("relaxed", 2), ("moderate", 3), ("packed", 4)],
)
def test_pace_sets_activities_per_day(pace, expected):
    req = _request(pace=pace)
    itinerary = generate_itinerary(req)
    for day in itinerary.days:
        assert len(day.activities) == expected, (
            f"pace={pace} expected {expected} activities/day, "
            f"got {len(day.activities)} on {day.date}"
        )


def test_changing_pace_changes_per_day_count():
    # A stub returning a fixed count (independent of pace) fails this.
    relaxed = generate_itinerary(_request(pace="relaxed"))
    packed = generate_itinerary(_request(pace="packed"))
    relaxed_count = len(relaxed.days[0].activities)
    packed_count = len(packed.days[0].activities)
    assert relaxed_count == 2, f"relaxed should be 2, got {relaxed_count}"
    assert packed_count == 4, f"packed should be 4, got {packed_count}"
    assert relaxed_count != packed_count


def test_categories_restricted_to_single_interest():
    req = _request(interests=("food",), pace="packed")
    itinerary = generate_itinerary(req)
    categories = {a.category for day in itinerary.days for a in day.activities}
    assert categories == {"food"}, (
        f"only 'food' activities expected, saw categories {categories}"
    )


def test_second_interest_widens_the_pool():
    single = generate_itinerary(_request(interests=("food",), pace="packed"))
    both = generate_itinerary(_request(interests=("food", "history"), pace="packed"))

    single_cats = {a.category for d in single.days for a in d.activities}
    both_cats = {a.category for d in both.days for a in d.activities}

    assert single_cats == {"food"}
    assert both_cats == {"food", "history"}, (
        f"both interests should appear, saw {both_cats}"
    )
    # Every category must still be a requested interest — never something else.
    assert both_cats <= {"food", "history"}


def test_categories_never_leak_outside_requested_interests():
    req = _request(interests=("nature",), pace="packed")
    itinerary = generate_itinerary(req)
    for day in itinerary.days:
        for activity in day.activities:
            assert activity.category == "nature", (
                f"leaked category {activity.category!r} not in interests"
            )


def test_to_dict_round_trips_through_json_with_iso_dates():
    req = _request(start_date=date(2026, 4, 1), end_date=date(2026, 4, 2))
    itinerary = generate_itinerary(req)
    payload = itinerary.to_dict()

    # Round-trippable through json.dumps without a custom encoder.
    encoded = json.dumps(payload)
    decoded = json.loads(encoded)

    assert decoded["destination"] == "Kyoto"
    assert isinstance(decoded["days"], list) and len(decoded["days"]) == 2
    # Dates serialized as ISO strings.
    assert decoded["days"][0]["date"] == "2026-04-01"
    assert decoded["days"][1]["date"] == "2026-04-02"
    first_activity = decoded["days"][0]["activities"][0]
    assert "category" in first_activity and "name" in first_activity


def test_determinism_identical_input_identical_output():
    req_a = _request()
    req_b = _request()
    a = generate_itinerary(req_a)
    b = generate_itinerary(req_b)
    assert a == b, "identical requests must produce equal itineraries"
    assert a.to_dict() == b.to_dict()


def test_dataclasses_are_frozen():
    activity = Activity(category="food", name="Tasting")
    day = DayPlan(day_index=0, date=date(2026, 4, 1), activities=(activity,))
    with pytest.raises(Exception):
        activity.category = "history"  # type: ignore[misc]
    with pytest.raises(Exception):
        day.day_index = 5  # type: ignore[misc]
