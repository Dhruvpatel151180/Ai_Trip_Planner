"""Command-line entry point for the trip planner.

This module is the *invocation surface* only: it parses argv, hands a plain
dict to :func:`ai_trip_planner.trip_request.parse_trip_request` (reusing that
model's validation rather than re-implementing it), runs
:func:`ai_trip_planner.itinerary.generate_itinerary`, and prints a readable
day-by-day plan. It contains no planning logic of its own.

Persistence and export are likewise pure invocation wiring: ``plan --save``
delegates to :func:`ai_trip_planner.persistence.save_trip` (JSON) or
:func:`ai_trip_planner.markdown_export.render_markdown` (Markdown), and the
``load`` command reloads a saved trip via
:func:`ai_trip_planner.persistence.load_trip` and prints the same day-by-day
body ``plan`` would. No serialization or rendering is re-implemented here.

Validation, persistence, and I/O errors surface as a plain message on stderr
with a non-zero exit code — never a raw traceback.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from .itinerary import Itinerary, generate_itinerary
from .markdown_export import render_markdown
from .persistence import PersistenceError, load_trip, save_trip
from .trip_request import (
    TripRequest,
    TripRequestValidationError,
    parse_trip_request,
)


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
    # Persistence / export: --save writes the generated trip to PATH; --format
    # picks the on-disk representation. json reuses the persistence core
    # (byte-equal to save_trip); md reuses the Markdown renderer. The plan is
    # always still printed to stdout regardless of --save.
    plan.add_argument("--save", dest="save", default=None, metavar="PATH",
                      help="Write the generated trip to PATH.")
    plan.add_argument("--format", dest="format", choices=("json", "md"),
                      default="json",
                      help="Format for --save output (default: json).")

    load = subparsers.add_parser(
        "load", help="Print the day-by-day plan from a saved trip JSON file."
    )
    load.add_argument("path", metavar="PATH",
                      help="Path to a saved-trip JSON file.")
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


def _write_export(
    request: TripRequest, itinerary: Itinerary, path: str, fmt: str
) -> None:
    """Write the trip to ``path`` in ``fmt`` by reusing the core writers.

    ``json`` delegates to :func:`persistence.save_trip` so the file is
    byte-equal to a saved trip; ``md`` writes :func:`render_markdown` output.
    """
    if fmt == "md":
        Path(path).write_text(render_markdown(request, itinerary), encoding="utf-8")
    else:
        save_trip(request, itinerary, path)


def _cmd_plan(args: argparse.Namespace) -> int:
    payload = _to_payload(args)
    try:
        request = parse_trip_request(payload)
    except TripRequestValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    itinerary = generate_itinerary(request)

    if args.save is not None:
        try:
            _write_export(request, itinerary, args.save, args.format)
        except OSError as exc:
            print(f"error: cannot write {args.save}: {exc}", file=sys.stderr)
            return 2

    print(_format_itinerary(itinerary))
    return 0


def _cmd_load(args: argparse.Namespace) -> int:
    try:
        _request, itinerary = load_trip(args.path)
    except PersistenceError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(_format_itinerary(itinerary))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``argv``, dispatch the command, and print/write results.

    Returns 0 on success, a non-zero code on invalid input or an I/O failure.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "load":
        return _cmd_load(args)
    return _cmd_plan(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
