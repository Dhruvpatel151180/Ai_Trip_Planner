"""Human-readable Markdown export for a generated itinerary.

``render_markdown(request, itinerary)`` renders the LIVE object graph — the
real :class:`~ai_trip_planner.trip_request.TripRequest` and
:class:`~ai_trip_planner.itinerary.Itinerary` — into a shareable Markdown
document, NOT a template with placeholder text. The CLI export command reuses
this renderer.

The rendered structure mirrors the plain-text CLI formatter for parity:

* an H1 title naming the destination and the inclusive ISO date span;
* one ``## <ISO date>`` section per day;
* one bullet per activity: ``- <name> [<category>] $<cost>``;
* an explicit "no activities within budget" note for empty days;
* a closing total line equal to ``itinerary.total_estimated_cost``.

This module renders the object directly and does NOT depend on the JSON
persistence core, so it can be built and tested in parallel.
"""
from __future__ import annotations

from .itinerary import Itinerary
from .trip_request import TripRequest

__all__ = ["render_markdown"]

#: Parity with the CLI text formatter's empty-day note.
_NO_ACTIVITIES_NOTE = "no activities within budget"


def _format_cost(amount: float) -> str:
    """Format a cost as fixed two-decimal currency, e.g. ``$95.00``."""
    return f"${amount:.2f}"


def render_markdown(request: TripRequest, itinerary: Itinerary) -> str:
    """Render ``itinerary`` for ``request`` as a Markdown document string."""
    lines: list[str] = [
        f"# Trip to {request.destination} "
        f"({request.start_date.isoformat()} to {request.end_date.isoformat()})",
    ]

    for day in itinerary.days:
        lines.append("")
        lines.append(f"## {day.date.isoformat()}")
        if not day.activities:
            lines.append(f"_{_NO_ACTIVITIES_NOTE}_")
            continue
        for act in day.activities:
            lines.append(
                f"- {act.name} [{act.category}] "
                f"{_format_cost(act.estimated_cost)}"
            )

    lines.append("")
    lines.append(
        f"**Total estimated cost: "
        f"{_format_cost(itinerary.total_estimated_cost)}**"
    )

    return "\n".join(lines)
