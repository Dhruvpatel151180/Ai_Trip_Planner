"""Tests for the saved-trip JSON persistence core.

The persisted unit is a *bundle* of ``(TripRequest, Itinerary)`` because the
``Itinerary`` object carries no trip metadata. These tests pin the lossless
round-trip contract in three layers (dict, disk, error) and are written
red-first: an always-empty-dict stub of ``to_dict``/``from_dict`` fails them.
"""
from __future__ import annotations

import json
from datetime import date

import pytest

from ai_trip_planner.itinerary import Activity, DayPlan, Itinerary, generate_itinerary
from ai_trip_planner.persistence import (
    PersistenceError,
    from_dict,
    load_trip,
    save_trip,
    to_dict,
)
from ai_trip_planner.trip_request import TripRequest


def _make_bundle() -> tuple[TripRequest, Itinerary]:
    """A fully-populated bundle with DISTINCT values per field.

    Distinct dates / a non-round budget / a multi-item interests tuple /
    a non-default pace make a swapped or defaulted field detectable.
    """
    request = TripRequest(
        destination="Lisbon",
        start_date=date(2026, 5, 1),
        end_date=date(2026, 5, 3),
        budget=1234.56,
        interests=("food", "history", "nature"),
        pace="packed",
    )
    itinerary = generate_itinerary(request)
    return request, itinerary


def test_to_dict_is_json_serializable_and_carries_every_field() -> None:
    request, itinerary = _make_bundle()
    d = to_dict(request, itinerary)

    # Must survive json.dumps (dates as ISO strings, interests as list, etc.).
    json.dumps(d)

    assert d["version"] == 1, d.get("version")
    req = d["request"]
    assert req["destination"] == "Lisbon", req["destination"]
    assert req["start_date"] == "2026-05-01", req["start_date"]
    assert req["end_date"] == "2026-05-03", req["end_date"]
    assert req["budget"] == 1234.56, req["budget"]
    assert req["interests"] == ["food", "history", "nature"], req["interests"]
    assert req["pace"] == "packed", req["pace"]

    # Days keyed by ISO date; every activity carries name/category/cost.
    days = d["itinerary"]["days"]
    assert set(days) == {"2026-05-01", "2026-05-02", "2026-05-03"}, sorted(days)
    first = days["2026-05-01"]
    assert len(first) == len(itinerary.days[0].activities), first
    act0 = first[0]
    assert act0["name"] == itinerary.days[0].activities[0].name, act0
    assert act0["category"] == itinerary.days[0].activities[0].category, act0
    assert (
        act0["estimated_cost"] == itinerary.days[0].activities[0].estimated_cost
    ), act0


def test_from_dict_is_exact_inverse_of_to_dict() -> None:
    request, itinerary = _make_bundle()

    r2, i2 = from_dict(to_dict(request, itinerary))

    # Equality is structural across ALL fields — a dropped/defaulted field
    # would make one of these go red.
    assert r2 == request, f"{r2!r} != {request!r}"
    assert r2.destination == request.destination
    assert r2.start_date == request.start_date
    assert r2.end_date == request.end_date
    assert r2.budget == request.budget
    assert r2.interests == request.interests
    assert r2.pace == request.pace
    assert i2 == itinerary, f"{i2!r} != {itinerary!r}"
    assert i2.total_estimated_cost == itinerary.total_estimated_cost


def test_disk_round_trip(tmp_path) -> None:
    request, itinerary = _make_bundle()
    path = tmp_path / "trip.json"

    save_trip(request, itinerary, path)
    assert path.exists(), "save_trip should write a file"
    # It is real JSON on disk.
    json.loads(path.read_text(encoding="utf-8"))

    r2, i2 = load_trip(path)
    assert r2 == request, f"{r2!r} != {request!r}"
    assert i2 == itinerary, f"{i2!r} != {itinerary!r}"


def test_load_missing_file_raises_persistence_error(tmp_path) -> None:
    with pytest.raises(PersistenceError):
        load_trip(tmp_path / "does_not_exist.json")


def test_load_malformed_json_raises_persistence_error(tmp_path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{ this is not valid json", encoding="utf-8")
    with pytest.raises(PersistenceError):
        load_trip(path)


def test_from_dict_incomplete_bundle_raises_persistence_error() -> None:
    # Missing the "request" key entirely — must be a clear typed error,
    # not a bare KeyError traceback.
    with pytest.raises(PersistenceError):
        from_dict({"version": 1, "itinerary": {"days": {}}})


def test_from_dict_rejects_unsupported_version() -> None:
    request, itinerary = _make_bundle()
    payload = to_dict(request, itinerary)
    payload["version"] = 999
    with pytest.raises(PersistenceError):
        from_dict(payload)
