"""Ensure the ``src`` layout is importable during tests.

Additive to (and harmless alongside) the ``pythonpath = ["src"]`` pytest
config landing via the in-flight scaffold PR: both simply make the
``ai_trip_planner`` package importable from ``src/``.
"""

import sys
from pathlib import Path

_SRC = Path(__file__).parent / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
