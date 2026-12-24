"""Shared test setup: the cover text detector never downloads its model during tests (CI may be offline).
Set SONOMILL_TEXTDET_MODEL to a local copy of the model to run the real-model test."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.append(str(Path(__file__).resolve().parent))
import _own_copy  # noqa: E402,F401  (on a server the tests run in a copy of the app)
import _no_network  # noqa: E402,F401  (and none of them reaches the internet)

if not os.environ.get("SONOMILL_TEXTDET_MODEL"):
    try:
        from sonomill.covers import text as cover_text
        cover_text._tried = True          # behave as if the model were missing: no hints, no network
    except Exception:
        pass
