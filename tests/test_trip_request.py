"""Tests for the TripRequest input model and its validation entry point."""

from datetime import date

import pytest

from ai_trip_planner.trip_request import (
    ALLOWED_PACES,
    TripRequest,
    TripRequestValidationError,
    parse_trip_request,
)


def _valid_payload(**overrides):
    payload = {
        "destination": "Kyoto",
        "start_date": "2026-04-01",
        "end_date": "2026-04-05",
        "budget": 2500,
        "interests": ["temples", "food"],
        "pace": "moderate",
    }
    payload.update(overrides)
    return payload


def test_parse_valid_payload_exposes_each_field():
    req = parse_trip_request(_valid_payload())

    assert isinstance(req, TripRequest)
    # Distinct values per field so a swapped mapping (e.g. start<->end) is caught.
    assert req.destination == "Kyoto"
    assert req.start_date == date(2026, 4, 1)
    assert req.end_date == date(2026, 4, 5)
    assert req.budget == 2500.0
    assert req.interests == ("temples", "food")
    assert req.pace == "moderate"


def test_accepts_date_objects_and_single_day_trip():
    # end_date == start_date is the inclusive boundary and must be accepted.
    req = parse_trip_request(
        _valid_payload(start_date=date(2026, 4, 1), end_date=date(2026, 4, 1))
    )
    assert req.start_date == req.end_date == date(2026, 4, 1)


def test_destination_must_be_non_empty():
    with pytest.raises(TripRequestValidationError, match="destination"):
        parse_trip_request(_valid_payload(destination="   "))


def test_end_date_before_start_date_is_rejected():
    with pytest.raises(TripRequestValidationError, match="end_date"):
        parse_trip_request(
            _valid_payload(start_date="2026-04-05", end_date="2026-04-01")
        )


def test_budget_must_be_positive():
    # Just-outside the boundary: zero and negative are rejected.
    with pytest.raises(TripRequestValidationError, match="budget"):
        parse_trip_request(_valid_payload(budget=0))
    with pytest.raises(TripRequestValidationError, match="budget"):
        parse_trip_request(_valid_payload(budget=-10))


def test_budget_smallest_positive_is_accepted():
    req = parse_trip_request(_valid_payload(budget=0.01))
    assert req.budget == 0.01


def test_interests_must_be_non_empty_list_of_strings():
    with pytest.raises(TripRequestValidationError, match="interests"):
        parse_trip_request(_valid_payload(interests=[]))
    with pytest.raises(TripRequestValidationError, match="interests"):
        parse_trip_request(_valid_payload(interests=["food", ""]))


def test_pace_out_of_set_is_rejected():
    with pytest.raises(TripRequestValidationError, match="pace"):
        parse_trip_request(_valid_payload(pace="leisurely"))


def test_every_allowed_pace_is_accepted():
    assert ALLOWED_PACES == ("relaxed", "moderate", "packed")
    for pace in ALLOWED_PACES:
        req = parse_trip_request(_valid_payload(pace=pace))
        assert req.pace == pace
