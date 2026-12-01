"""Sonomill per-user taste layer (merged from prototypes/taste-layer on 30 Nov 2026; taste.py is the Sonomill glue).

Short + long fading memories over each user's plays, taste clusters, a
"New in your rotation" slot for sudden new interests, and ranked Daily Mix
candidates. CPU only; uses numpy when installed, pure Python otherwise.
"""

from .config import TasteConfig, load_config
from .engine import NightlyResult, UserState, run_nightly
from .models import Event, Track

__all__ = ["TasteConfig", "load_config", "run_nightly", "NightlyResult", "UserState",
           "Event", "Track"]
