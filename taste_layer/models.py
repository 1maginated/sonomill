"""Input records: tracks and listening events."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

from .config import TasteConfig

DAY = 86400.0


@dataclass(frozen=True)
class Track:
    id: str
    artist: str
    title: str = ""
    genre: str = ""                       # primary genre tag (fallback clustering)
    tags: tuple[str, ...] = ()
    duration_s: float = 210.0
    embedding: Optional[tuple[float, ...]] = None  # e.g. AudioMuse-AI / CLAP vector


@dataclass(frozen=True)
class Event:
    """One thing a user did with a track.

    kind = "play" (needs played_s), "like", "ban" or "pick" (an onboarding pick
    with its own weight and half_life_days). Plays come from the
    Navidrome plugin / browser player; scrobbles without a duration count as
    full plays.
    """
    track_id: str
    ts: float                    # unix seconds
    kind: str = "play"
    played_s: Optional[float] = None
    weight: Optional[float] = None         # kind "pick" only: the event's own weight (onboarding picks, 30 Nov 2026)
    half_life_days: Optional[float] = None  # kind "pick" only: fades on its own schedule (shorter than both memories)


def classify(event: Event, track: Track, cfg: TasteConfig) -> tuple[str, float]:
    """Return (label, weight) for an event: full / partial / skip / like / ban."""
    if event.kind == "like":
        return "like", cfg.w_like
    if event.kind == "ban":
        return "ban", cfg.w_ban
    if event.kind == "pick":                 # onboarding: genre/artist pick, keep or skip (sonoweb/onboarding.py)
        return "pick", float(event.weight or 0.0)
    if event.kind != "play":
        raise ValueError(f"unknown event kind {event.kind!r}")
    if event.played_s is None:
        return "full", cfg.w_full
    if event.played_s < cfg.skip_seconds:
        return "skip", cfg.w_skip
    if event.played_s >= cfg.full_play_fraction * track.duration_s:
        return "full", cfg.w_full
    return "partial", cfg.w_partial


def decay(age_days: float, half_life_days: float) -> float:
    """Weight left after age_days with the given half-life (1.0 at age 0)."""
    return 0.5 ** (max(age_days, 0.0) / half_life_days)


# --- small vector helpers ----------------------------------------------------
# Pure Python works everywhere; when numpy is installed (it is on Sonomill servers) the same helpers use it, because
# real CLAP+MERT vectors have ~1,300 dimensions and the library has thousands of tracks (merged 30 Nov 2026).
try:
    import numpy as _np
except ImportError:                      # pragma: no cover - the prototype ran without numpy
    _np = None


def normalize(v: Sequence[float]):
    if _np is not None:
        a = _np.asarray(v, dtype=_np.float64)
        n = float(_np.linalg.norm(a))
        return a / n if n else a
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n else list(v)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if _np is not None:
        a = _np.asarray(a, dtype=_np.float64)
        b = _np.asarray(b, dtype=_np.float64)
        na, nb = float(_np.linalg.norm(a)), float(_np.linalg.norm(b))
        return float(a @ b) / (na * nb) if na and nb else 0.0
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if not na or not nb:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def vadd(a, b):
    """a + b for two vectors (numpy or lists)."""
    if _np is not None:
        return _np.add(a, b)
    return [x + y for x, y in zip(a, b)]


def vscale(a, k: float):
    if _np is not None:
        return _np.multiply(a, k)
    return [k * x for x in a]


def tolist(v) -> list[float]:
    return [float(x) for x in v]
