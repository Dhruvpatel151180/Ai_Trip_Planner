"""Tests for the trip-planner CLI entry point.

The CLI is a thin invocation surface: it parses argv, reuses
``parse_trip_request`` for validation and ``generate_itinerary`` for planning,
and prints a readable day-by-day plan. These tests assert the printed output
matches what ``generate_itinerary`` actually produces (so a hardcoded/stub
printer goes RED) and that invalid input exits non-zero with the
``TripRequestValidationError`` message on stderr (never a raw traceback).
"""
from __future__ import annotations

from ai_trip_planner.cli import main
from ai_trip_planner.itinerary import generate_itinerary
from ai_trip_planner.trip_request import parse_trip_request

_VALID_ARGV = [
    "plan",
    "--destination", "Lisbon",
    "--start-date", "2026-06-01",
    "--end-date", "2026-06-03",
    "--budget", "500",
    "--interests", "food,art",
    "--pace", "moderate",
]


def _expected_itinerary():
    """Build the itinerary the CLI should print, straight from the engine."""
    request = parse_trip_request(
        {
            "destination": "Lisbon",
            "start_date": "2026-06-01",
            "end_date": "2026-06-03",
            "budget": 500,
            "interests": ["food", "art"],
            "pace": "moderate",
        }
    )
    return generate_itinerary(request)


def test_valid_plan_prints_engine_output_and_returns_zero(capsys):
    itinerary = _expected_itinerary()

    exit_code = main(_VALID_ARGV)
    out = capsys.readouterr().out

    assert exit_code == 0, f"expected exit 0, got {exit_code!r}"

    # Every day's date must appear.
    for day in itinerary.days:
        assert day.date.isoformat() in out, f"missing date {day.date} in:\n{out}"

    # Every seeded activity name AND its estimated cost must appear. A stub
    # printer that does not walk the real itinerary cannot reproduce these.
    seen_activity = False
    for day in itinerary.days:
        for act in day.activities:
            assert act.name in out, f"missing activity {act.name!r} in:\n{out}"
            assert f"{act.estimated_cost:.2f}" in out, (
                f"missing cost {act.estimated_cost} in:\n{out}"
            )
            seen_activity = True
    assert seen_activity, "itinerary fixture produced no activities"

    # The exact total from the engine must be printed (not a hardcoded number).
    expected_total = itinerary.total_estimated_cost
    assert f"{expected_total:.2f}" in out, (
        f"missing total_estimated_cost {expected_total} in:\n{out}"
    )


def test_total_matches_engine_exactly_not_a_stub(capsys):
    """Guard against a hardcoded total: the printed total equals the engine's."""
    itinerary = _expected_itinerary()
    main(_VALID_ARGV)
    out = capsys.readouterr().out
    # The engine reduces to budget; for this request the total is well-defined.
    assert f"{itinerary.total_estimated_cost:.2f}" in out


def test_invalid_blank_destination_exits_nonzero_with_stderr(capsys):
    exit_code = main(
        [
            "plan",
            "--destination", "   ",
            "--start-date", "2026-06-01",
            "--end-date", "2026-06-03",
            "--budget", "500",
            "--interests", "food",
            "--pace", "moderate",
        ]
    )
    captured = capsys.readouterr()
    assert exit_code != 0, "blank destination must exit non-zero"
    assert "destination" in captured.err, f"expected error on stderr, got: {captured.err!r}"
    assert "Traceback" not in captured.err, "raw traceback must not escape"


def test_invalid_end_before_start_exits_nonzero(capsys):
    exit_code = main(
        [
            "plan",
            "--destination", "Lisbon",
            "--start-date", "2026-06-03",
            "--end-date", "2026-06-01",
            "--budget", "500",
            "--interests", "food",
            "--pace", "moderate",
        ]
    )
    captured = capsys.readouterr()
    assert exit_code != 0, "end-date before start-date must exit non-zero"
    assert "end_date" in captured.err
    assert "Traceback" not in captured.err


def test_invalid_nonpositive_budget_exits_nonzero(capsys):
    exit_code = main(
        [
            "plan",
            "--destination", "Lisbon",
            "--start-date", "2026-06-01",
            "--end-date", "2026-06-03",
            "--budget", "0",
            "--interests", "food",
            "--pace", "moderate",
        ]
    )
    captured = capsys.readouterr()
    assert exit_code != 0, "non-positive budget must exit non-zero"
    assert "budget" in captured.err
    assert "Traceback" not in captured.err
