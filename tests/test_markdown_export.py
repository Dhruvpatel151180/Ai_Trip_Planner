"""Tests for the Markdown itinerary export renderer.

These pin the human-facing Markdown contract against the LIVE object graph
(a real ``TripRequest`` + a real ``Itinerary``), not a template. They are
written red-first: an empty-string / placeholder build fails the seeded-name,
destination, total, and no-activities-note assertions below.
"""
from __future__ import annotations

from datetime import date

from ai_trip_planner.itinerary import Activity, DayPlan, Itinerary
from ai_trip_planner.markdown_export import render_markdown
from ai_trip_planner.trip_request import TripRequest


def _request() -> TripRequest:
    # DISTINCT start/end dates so a swapped date is detectable.
    return TripRequest(
        destination="Lisbon",
        start_date=date(2026, 5, 1),
        end_date=date(2026, 5, 3),
        budget=500.0,
        interests=("food", "art"),
        pace="moderate",
    )


def _itinerary() -> Itinerary:
    # Day 1 has a distinctly-named, distinctly-costed activity; day 2 is empty
    # (the no-activities-within-budget branch); day 3 has another activity.
    return Itinerary(
        days=(
            DayPlan(
                date=date(2026, 5, 1),
                activities=(
                    Activity(
                        name="Seeded Cooking Class",
                        category="food",
                        estimated_cost=95.0,
                    ),
                ),
            ),
            DayPlan(date=date(2026, 5, 2), activities=()),
            DayPlan(
                date=date(2026, 5, 3),
                activities=(
                    Activity(
                        name="Gallery Walk",
                        category="art",
                        estimated_cost=20.0,
                    ),
                ),
            ),
        )
    )


def test_h1_contains_destination_and_inclusive_date_span() -> None:
    out = render_markdown(_request(), _itinerary())
    lines = out.splitlines()
    assert lines, "output must be non-empty"
    h1 = lines[0]
    assert h1.startswith("# "), f"first line must be an H1, got {h1!r}"
    assert "Lisbon" in h1, f"H1 must name the destination, got {h1!r}"
    assert "2026-05-01" in h1, f"H1 must contain ISO start date, got {h1!r}"
    assert "2026-05-03" in h1, f"H1 must contain ISO end date, got {h1!r}"


def test_every_day_is_a_dated_section() -> None:
    out = render_markdown(_request(), _itinerary())
    for iso in ("2026-05-01", "2026-05-02", "2026-05-03"):
        assert f"## {iso}" in out, f"missing dated section for {iso}: {out!r}"


def test_activity_bullet_has_name_category_and_cost() -> None:
    out = render_markdown(_request(), _itinerary())
    # The seeded name must survive verbatim — a placeholder build fails here.
    assert "Seeded Cooking Class" in out, f"seeded activity name absent: {out!r}"
    assert "food" in out, "activity category absent"
    assert "$95.00" in out, f"activity cost absent/misformatted: {out!r}"
    # Bullet form for the seeded activity.
    assert "- Seeded Cooking Class" in out, "activity not rendered as a bullet"


def test_empty_day_renders_no_activities_note() -> None:
    out = render_markdown(_request(), _itinerary())
    assert "no activities within budget" in out, (
        f"empty day must render the parity note: {out!r}"
    )


def test_total_line_equals_itinerary_total_as_currency() -> None:
    itin = _itinerary()
    out = render_markdown(_request(), itin)
    assert itin.total_estimated_cost == 115.0  # 95 + 20, sanity
    assert f"${itin.total_estimated_cost:.2f}" in out, (
        f"total line must equal itinerary total as currency: {out!r}"
    )
    assert "$115.00" in out


def test_placeholder_build_would_fail() -> None:
    # A distinguishing test: swap in an itinerary with a different name and
    # confirm the renderer reflects the ACTUAL object, not a canned string.
    other = Itinerary(
        days=(
            DayPlan(
                date=date(2026, 5, 1),
                activities=(
                    Activity(
                        name="Totally Different Activity",
                        category="art",
                        estimated_cost=10.0,
                    ),
                ),
            ),
        )
    )
    out = render_markdown(_request(), other)
    assert "Totally Different Activity" in out
    assert "Seeded Cooking Class" not in out
