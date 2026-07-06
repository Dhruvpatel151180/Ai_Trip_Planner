"""Smoke test proving the package imports and the test harness runs."""

import ai_trip_planner


def test_package_imports():
    assert ai_trip_planner is not None


def test_package_exposes_version():
    assert ai_trip_planner.__version__ == "0.0.1"
