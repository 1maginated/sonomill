"""All tuning numbers for the taste layer, in one place.

Every default here is a *proposal* from the research report
("Next day recs and playlist box.md"), not a measured fact. Change them in
``tuning.toml`` (or pass a TasteConfig) and re-run ``simulate.py`` to see the
effect, then tune against real skip/completion logs after a few weeks.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, fields, replace
from pathlib import Path


@dataclass(frozen=True)
class TasteConfig:
    # --- How much each listening event counts --------------------------------
    w_full: float = 1.0        # played (nearly) to the end
    w_partial: float = 0.3     # played past the skip limit but not to the end
    w_skip: float = -0.5       # stopped before skip_seconds
    w_like: float = 3.0        # starred / hearted
    w_ban: float = -5.0        # "never play this again"
    skip_seconds: float = 30.0
    full_play_fraction: float = 0.8   # played >= 80% of the track = full play

    # --- The two fading memories ---------------------------------------------
    short_half_life_days: float = 2.0
    long_half_life_days: float = 90.0
    short_weight: float = 0.30        # blend = short_weight*short + (1-short_weight)*long

    # --- Taste clusters (nightly) --------------------------------------------
    cluster_similarity: float = 0.80  # cosine to a cluster centre needed to join it
    # A group of songs first played inside the burst window that sound alike gets its own cluster when its centre is less
    # like every existing cluster centre than this. Without it, a new sound can be absorbed piecemeal into several older
    # clusters and never look like a burst (seen on real CLAP+MERT vectors, 30 Nov 2026). 1.0 = always split, -1 = never.
    new_sound_split_similarity: float = 0.70
    new_track_similarity: float = 0.75  # cosine an unplayed track needs to be suggested

    # --- Burst ("New in your rotation") --------------------------------------
    burst_ratio: float = 4.0              # short share >= 4x long share
    burst_min_short_share: float = 0.15   # >= 15% of recent listening
    burst_window_hours: float = 72.0
    burst_min_tracks: int = 6             # distinct tracks played in the window
    burst_min_full_plays: int = 12        # full plays in the window
    burst_max_skip_rate: float = 0.40
    burst_slot_days: float = 5.0          # slot lasts this long after the last burst night
    # While a cluster already holds the slot, it keeps it (timer refreshed) as
    # long as it is still clearly in rotation, so it can't drop out in the gap
    # before it earns a permanent mix. Set rotation_keep_short_share = 1.0 to
    # turn this off and follow the report's plain "5 days after last burst".
    rotation_keep_short_share: float = 0.10
    rotation_keep_ratio: float = 2.0
    permanent_long_share: float = 0.05    # cluster earns a normal Daily Mix at 5% long-term
    max_rotation_slots: int = 1

    # --- Mix building ----------------------------------------------------------
    max_mixes: int = 6
    mix_length: int = 30
    mix_familiar_fraction: float = 0.75       # normal Daily Mix: 75% played / 25% new
    rotation_familiar_fraction: float = 0.60  # rotation mix: 60% played / 40% new
    max_per_artist: int = 3
    mmr_lambda: float = 0.7                   # 1.0 = pure relevance, lower = more variety
    min_cluster_tracks_for_mix: int = 3

    def __post_init__(self) -> None:
        problems = []
        if not 0.0 <= self.short_weight <= 1.0:
            problems.append("short_weight must be between 0 and 1")
        if self.short_half_life_days <= 0 or self.long_half_life_days <= 0:
            problems.append("half-lives must be positive")
        if self.short_half_life_days >= self.long_half_life_days:
            problems.append("short half-life must be shorter than the long one")
        for name in ("mix_familiar_fraction", "rotation_familiar_fraction",
                     "burst_max_skip_rate", "burst_min_short_share",
                     "permanent_long_share", "mmr_lambda",
                     "rotation_keep_short_share"):
            if not 0.0 <= getattr(self, name) <= 1.0:
                problems.append(f"{name} must be between 0 and 1")
        if not 0.0 < self.full_play_fraction <= 1.0:
            problems.append("full_play_fraction must be in (0, 1]")
        if self.mix_length < 1 or self.max_mixes < 1 or self.max_per_artist < 1:
            problems.append("mix_length, max_mixes and max_per_artist must be >= 1")
        if problems:
            raise ValueError("Invalid taste config: " + "; ".join(problems))

    @property
    def long_weight(self) -> float:
        return 1.0 - self.short_weight

    def with_overrides(self, **kwargs) -> "TasteConfig":
        return replace(self, **kwargs)


def load_config(path: str | Path | None = None) -> TasteConfig:
    """Defaults, overridden by any keys found in a TOML file.

    The TOML may be flat or grouped in tables ([memories], [burst], ...);
    table names are ignored, only the key names matter.
    """
    if path is None:
        return TasteConfig()
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    flat: dict = {}
    for key, value in raw.items():
        if isinstance(value, dict):
            flat.update(value)
        else:
            flat[key] = value
    known = {f.name for f in fields(TasteConfig)}
    unknown = sorted(set(flat) - known)
    if unknown:
        raise ValueError(f"Unknown tuning keys in {path}: {', '.join(unknown)}")
    return TasteConfig(**flat)
