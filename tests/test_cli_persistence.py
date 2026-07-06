"""End-to-end tests for save / load / export wired into the CLI.

These exercise the real ``main(argv)`` invocation surface — no re-implemented
serialization or rendering. They assert the CLI reuses the persistence core
(``save_trip``/``load_trip``) and the Markdown renderer (``render_markdown``):

* ``plan --save f.json`` writes a JSON file that ``load_trip`` reads back into
  an equal ``(request, itinerary)`` bundle;
* ``plan --save f.json`` then ``load f.json`` prints the identical day-by-day
  plan body (proving the saved result survives a reload round-trip);
* the export selector writes Markdown byte-equal to ``render_markdown`` and
  JSON byte-equal to the saved-trip file;
* a missing / malformed file to ``load`` exits non-zero with a stderr message
  and no raw traceback.

Every fixture uses a non-trivial multi-day trip so a stub printer or a swapped
field is caught by a value assertion, not just an exit code.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from ai_trip_planner.cli import main
from ai_trip_planner import persistence
from ai_trip_planner.itinerary import generate_itinerary
from ai_trip_planner.markdown_export import render_markdown
from ai_trip_planner.trip_request import parse_trip_request

_PLAN_ARGV = [
    "plan",
    "--destination", "Lisbon",
    "--start-date", "2026-06-01",
    "--end-date", "2026-06-03",
    "--budget", "500",
    "--interests", "food,art",
    "--pace", "moderate",
]


def _expected_bundle():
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
    return request, generate_itinerary(request)


def test_plan_save_writes_loadable_bundle(tmp_path: Path):
    """AC1: plan --save writes JSON that load_trip reads into an equal bundle."""
    out = tmp_path / "trip.json"
    rc = main([*_PLAN_ARGV, "--save", str(out)])
    assert rc == 0, f"plan --save exited {rc}, expected 0"
    assert out.exists(), "plan --save did not write the file"

    loaded_request, loaded_itinerary = persistence.load_trip(out)
    exp_request, exp_itinerary = _expected_bundle()
    assert loaded_request == exp_request, (
        f"round-tripped request {loaded_request!r} != {exp_request!r}"
    )
    assert loaded_itinerary == exp_itinerary, (
        "round-tripped itinerary differs from the freshly generated one"
    )


def test_plan_save_then_load_prints_identical_body(tmp_path: Path, capsys):
    """AC2 (end-to-end): plan --save then load prints the identical plan body."""
    out = tmp_path / "trip.json"

    rc_plan = main([*_PLAN_ARGV, "--save", str(out)])
    assert rc_plan == 0, f"plan exited {rc_plan}"
    plan_stdout = capsys.readouterr().out

    rc_load = main(["load", str(out)])
    assert rc_load == 0, f"load exited {rc_load}"
    load_stdout = capsys.readouterr().out

    assert load_stdout == plan_stdout, (
        "load output differs from plan output:\n"
        f"--- plan ---\n{plan_stdout}\n--- load ---\n{load_stdout}"
    )
    # Guard against a trivially-empty match: the body must carry real content.
    exp_request, exp_itinerary = _expected_bundle()
    assert f"${exp_itinerary.total_estimated_cost:.2f}" in load_stdout
    assert exp_itinerary.days[0].activities[0].name in load_stdout


def test_export_md_is_byte_equal_to_render_markdown(tmp_path: Path):
    """AC3: the md export equals render_markdown(request, itinerary) exactly."""
    out = tmp_path / "trip.md"
    rc = main([*_PLAN_ARGV, "--save", str(out), "--format", "md"])
    assert rc == 0, f"md export exited {rc}"

    exp_request, exp_itinerary = _expected_bundle()
    expected_md = render_markdown(exp_request, exp_itinerary)
    assert out.read_text(encoding="utf-8") == expected_md, (
        "exported Markdown is not byte-equal to render_markdown output"
    )
    # Distinguish md from json: a json dump would not start with the H1 title.
    assert out.read_text(encoding="utf-8").startswith("# Trip to Lisbon")


def test_export_json_is_byte_equal_to_saved_trip_file(tmp_path: Path):
    """AC3: the json export is byte-equal to a save_trip file for the same trip."""
    exported = tmp_path / "export.json"
    rc = main([*_PLAN_ARGV, "--save", str(exported), "--format", "json"])
    assert rc == 0, f"json export exited {rc}"

    exp_request, exp_itinerary = _expected_bundle()
    reference = tmp_path / "reference.json"
    persistence.save_trip(exp_request, exp_itinerary, reference)
    assert exported.read_bytes() == reference.read_bytes(), (
        "json export is not byte-equal to persistence.save_trip output"
    )


def test_load_missing_file_exits_nonzero_with_stderr(tmp_path: Path, capsys):
    """AC4: a missing file to load exits non-zero with a stderr message, no traceback."""
    missing = tmp_path / "nope.json"
    rc = main(["load", str(missing)])
    captured = capsys.readouterr()
    assert rc != 0, "load of a missing file should exit non-zero"
    assert captured.err.strip(), "expected an error message on stderr"
    assert "Traceback" not in captured.err, "raw traceback leaked to stderr"
    assert captured.out == "", "no plan body should print on error"


def test_load_malformed_file_exits_nonzero_with_stderr(tmp_path: Path, capsys):
    """AC4: a malformed file to load exits non-zero with a stderr message, no traceback."""
    bad = tmp_path / "bad.json"
    bad.write_text("{ this is not json ", encoding="utf-8")
    rc = main(["load", str(bad)])
    captured = capsys.readouterr()
    assert rc != 0, "load of a malformed file should exit non-zero"
    assert captured.err.strip(), "expected an error message on stderr"
    assert "Traceback" not in captured.err, "raw traceback leaked to stderr"
