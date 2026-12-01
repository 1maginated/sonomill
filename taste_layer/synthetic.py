"""Synthetic library and listening histories for the simulation and tests."""

from __future__ import annotations

import random
from typing import Optional

from .models import DAY, Event, Track, normalize

START = 1_767_225_600.0   # 1 Jan 2026 00:00 UTC; "day d" starts at START + d*DAY
DIM = 16

# genre -> (related genre, how close) so some genres sound alike (J-pop ~ electronic)
GENRES = {
    "rock": None,
    "hip-hop": None,
    "electronic": None,
    "j-pop": ("electronic", 0.55),
    "jazz": ("hip-hop", 0.35),
    "polka": None,
    "hyperpop": ("electronic", 0.45),
}


def make_library(tracks_per_genre: int = 60, artists_per_genre: int = 12, seed: int = 7,
                 with_embeddings: bool = True) -> dict[str, Track]:
    rng = random.Random(seed)
    centres: dict[str, list[float]] = {}
    for g, rel in GENRES.items():
        base = normalize([rng.gauss(0, 1) for _ in range(DIM)])
        if rel:
            other, w = rel
            base = normalize([w * a + (1 - w) * b for a, b in zip(centres[other], base)])
        centres[g] = base
    lib: dict[str, Track] = {}
    for g, c in centres.items():
        for i in range(tracks_per_genre):
            emb = None
            if with_embeddings:
                emb = tuple(normalize([x + rng.gauss(0, 0.09) for x in c]))
            tid = f"{g}-{i:03d}"
            lib[tid] = Track(tid, artist=f"{g} artist {i % artists_per_genre}",
                             title=f"{g} song {i}", genre=g, tags=(g,),
                             duration_s=rng.uniform(150, 300), embedding=emb)
    return lib


class Listener:
    """Generates plays with realistic habits: favourites get replayed, some skips."""

    def __init__(self, lib: dict[str, Track], seed: int = 1,
                 skip_rate: float = 0.08, partial_rate: float = 0.10, like_rate: float = 0.02):
        self.lib = lib
        self.rng = random.Random(seed)
        self.skip_rate, self.partial_rate, self.like_rate = skip_rate, partial_rate, like_rate
        self.by_genre: dict[str, list[str]] = {}
        for tid, t in lib.items():
            self.by_genre.setdefault(t.genre, []).append(tid)
        # each listener has a personal favourite order per genre
        for g in self.by_genre:
            self.rng.shuffle(self.by_genre[g])
        self.events: list[Event] = []

    def _pick(self, genre: str, pool_size: Optional[int]) -> str:
        pool = self.by_genre[genre][: pool_size or len(self.by_genre[genre])]
        weights = [1 / (r + 1) ** 0.8 for r in range(len(pool))]
        return self.rng.choices(pool, weights)[0]

    def play_day(self, day: int, mix: dict[str, float], n_plays: int,
                 pool_size: Optional[int] = 40, skip_rate: Optional[float] = None,
                 hours: tuple[float, float] = (8, 23)) -> None:
        """Play n_plays tracks on `day`, genres drawn by the `mix` proportions."""
        genres, weights = zip(*mix.items())
        sr = self.skip_rate if skip_rate is None else skip_rate
        for _ in range(n_plays):
            g = self.rng.choices(genres, weights)[0]
            tid = self._pick(g, pool_size)
            ts = START + day * DAY + self.rng.uniform(*hours) * 3600
            dur = self.lib[tid].duration_s
            r = self.rng.random()
            if r < sr:
                played = self.rng.uniform(3, 25)
            elif r < sr + self.partial_rate:
                played = dur * self.rng.uniform(0.35, 0.7)
            else:
                played = dur
            self.events.append(Event(tid, ts, "play", played))
            if played == dur and self.rng.random() < self.like_rate:
                self.events.append(Event(tid, ts + 1, "like"))

    def play_track(self, day: int, tid: str, hour: float = 20.0) -> None:
        self.events.append(Event(tid, START + day * DAY + hour * 3600, "play",
                                 self.lib[tid].duration_s))


BASE_MIX = {"rock": 0.45, "hip-hop": 0.35, "electronic": 0.20}


def baseline(listener: Listener, days: int, plays_per_day: int = 30, start_day: int = 0) -> None:
    for d in range(start_day, start_day + days):
        listener.play_day(d, BASE_MIX, plays_per_day)


def morning(day: int, hour: float = 6.0) -> float:
    """Timestamp of the nightly run on the morning of `day`."""
    return START + day * DAY + hour * 3600
