"""Command-line entry point for the trip planner.

This module is the *invocation surface* only: it parses argv, hands a plain
dict to :func:`ai_trip_planner.trip_request.parse_trip_request` (reusing that
model's validation rather than re-implementing it), runs
:func:`ai_trip_planner.itinerary.generate_itinerary`, and prints a readable
day-by-day plan. It contains no planning logic of its own.

Validation errors surface as the model's
:class:`~ai_trip_planner.trip_request.TripRequestValidationError` message on
stderr with a non-zero exit code — never a raw traceback.
"""
from __future__ import annotations

import argparse
import sys
from typing import Sequence

from .itinerary import Itinerary, generate_itinerary
from .trip_request import TripRequestValidationError, parse_trip_request


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trip-planner",
        description="Generate a deterministic day-by-day trip itinerary.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan = subparsers.add_parser("plan", help="Generate an itinerary.")
    # None of these are argparse-required: validation is delegated to
    # parse_trip_request so blank/missing values yield a TripRequestValidationError
    # message (not an argparse usage error) per the acceptance criteria.
    plan.add_argument("--destination", default=None)
    plan.add_argument("--start-date", dest="start_date", default=None)
    plan.add_argument("--end-date", dest="end_date", default=None)
    plan.add_argument("--budget", default=None)
    plan.add_argument("--interests", default=None,
                      help="Comma-separated interests, e.g. food,art")
    plan.add_argument("--pace", default=None)
    return parser


def _to_payload(args: argparse.Namespace) -> dict:
    """Assemble a raw payload dict from parsed args (no validation here)."""
    interests_raw = args.interests
    if interests_raw is None:
        interests: list[str] = []
    else:
        interests = [part.strip() for part in interests_raw.split(",")]

    budget: object = args.budget
    if budget is not None:
        try:
            budget = float(budget)
        except (TypeError, ValueError):
            # Leave the un-coerced value; parse_trip_request rejects it with a
            # TripRequestValidationError message.
            budget = args.budget

    return {
        "destination": args.destination,
        "start_date": args.start_date,
        "end_date": args.end_date,
        "budget": budget,
        "interests": interests,
        "pace": args.pace,
    }


def _format_itinerary(itinerary: Itinerary) -> str:
    lines: list[str] = []
    for day in itinerary.days:
        lines.append(f"{day.date.isoformat()}:")
        if not day.activities:
            lines.append("  (no activities within budget)")
        for act in day.activities:
            lines.append(
                f"  - {act.name} [{act.category}] ${act.estimated_cost:.2f}"
            )
    lines.append(f"Total estimated cost: ${itinerary.total_estimated_cost:.2f}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``argv``, run the planner, and print the itinerary.

    Returns 0 on success, a non-zero code on invalid input.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    payload = _to_payload(args)
    try:
        request = parse_trip_request(payload)
    except TripRequestValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    itinerary = generate_itinerary(request)
    print(_format_itinerary(itinerary))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
