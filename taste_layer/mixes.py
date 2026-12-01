"""Turn the taste profile into ranked Daily Mix candidates."""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Mapping

from .config import TasteConfig
from .models import Track, cosine, normalize
from .profile import ClusterTaste, Clustering, TrackStats, track_blend_scores


@dataclass
class MixTrack:
    track_id: str
    artist: str
    title: str
    familiar: bool       # True = the user has played it, False = similar unplayed track
    score: float


@dataclass
class Mix:
    name: str
    kind: str            # "daily" or "rotation"
    cluster_id: str
    label: str
    weight: float        # cluster's blended share of the user's taste
    tracks: list[MixTrack] = field(default_factory=list)


def _stable_jitter(tid: str) -> float:
    """Deterministic tiny tie-breaker so equal scores don't depend on dict order."""
    return int(hashlib.md5(tid.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF * 1e-6


def _pick(pool: list[tuple[float, str]], n: int, tracks: Mapping[str, Track],
          artist_counts: Counter, cfg: TasteConfig) -> list[tuple[float, str]]:
    """Greedy MMR pick with a per-artist cap. pool = [(relevance, track_id)]."""
    if n <= 0 or not pool:
        return []
    pool = sorted(pool, reverse=True)[: max(5 * n, 50)]
    top = pool[0][0] or 1.0
    cand = [(rel / top, rel, tid) for rel, tid in pool]
    chosen: list[tuple[float, str]] = []
    chosen_vecs: list[list[float]] = []
    while len(chosen) < n and cand:
        best_i, best_val = None, None
        for i, (nrel, _, tid) in enumerate(cand):
            t = tracks[tid]
            if artist_counts[t.artist] >= cfg.max_per_artist:
                continue
            sim = 0.0
            if t.embedding is not None and chosen_vecs:
                v = normalize(t.embedding)
                sim = max(cosine(v, c) for c in chosen_vecs)
            val = cfg.mmr_lambda * nrel - (1 - cfg.mmr_lambda) * sim
            if best_val is None or val > best_val:
                best_i, best_val = i, val
        if best_i is None:
            break                                   # every remaining artist is capped
        _, rel, tid = cand.pop(best_i)
        chosen.append((rel, tid))
        artist_counts[tracks[tid].artist] += 1
        if tracks[tid].embedding is not None:
            chosen_vecs.append(normalize(tracks[tid].embedding))
    return chosen


def _interleave(fam: list, new: list) -> list:
    """Spread new tracks evenly between familiar ones."""
    out, i, j = [], 0, 0
    while i < len(fam) or j < len(new):
        take_fam = j >= len(new) or (i < len(fam) and i * len(new) <= j * len(fam))
        if take_fam:
            out.append(fam[i]); i += 1
        else:
            out.append(new[j]); j += 1
    return out


def _build_one(cid: str, familiar_frac: float, fam_pool, new_pool,
               tracks: Mapping[str, Track], cfg: TasteConfig) -> list[MixTrack]:
    n_fam = round(cfg.mix_length * familiar_frac)
    n_new = cfg.mix_length - n_fam
    artists: Counter = Counter()
    fam = _pick(fam_pool, n_fam, tracks, artists, cfg)
    new = _pick(new_pool, n_new, tracks, artists, cfg)
    # top up from the other pool if one side ran short
    if len(fam) < n_fam:
        used = {t for _, t in new}
        new += _pick([p for p in new_pool if p[1] not in used], n_fam - len(fam), tracks, artists, cfg)
    elif len(new) < n_new:
        used = {t for _, t in fam}
        fam += _pick([p for p in fam_pool if p[1] not in used], n_new - len(new), tracks, artists, cfg)
    fam_set = {t for _, t in fam}
    out = []
    for rel, tid in _interleave(fam, new):
        t = tracks[tid]
        out.append(MixTrack(tid, t.artist, t.title, tid in fam_set, rel))
    return out


def build_mixes(clusters: list[ClusterTaste], stats: Mapping[str, TrackStats],
                clustering: Clustering, tracks: Mapping[str, Track],
                cfg: TasteConfig) -> list[Mix]:
    scores = track_blend_scores(stats, cfg)

    # Familiar pools: tracks the user played, with net positive taste and not banned.
    fam_pools: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for tid, cid in clustering.assign.items():
        s = stats[tid]
        if s.banned or scores[tid] <= 0:
            continue
        fam_pools[cid].append((scores[tid] + _stable_jitter(tid), tid))

    # New pools: unplayed library tracks near a cluster (by sound, else by genre).
    new_pools: dict[str, list[tuple[float, str]]] = defaultdict(list)
    genre_clusters = {cid for cid in clustering.labels if cid.startswith("genre:")}
    for tid, t in tracks.items():
        if tid in stats:
            continue
        if t.embedding is not None and clustering.centroids:
            v = normalize(t.embedding)
            cid, sim = max(((c, cosine(v, vec)) for c, vec in clustering.centroids.items()),
                           key=lambda x: x[1])
            if sim >= cfg.new_track_similarity:
                new_pools[cid].append((sim + _stable_jitter(tid), tid))
        else:
            gid = "genre:" + (t.genre or "unknown")
            if gid in genre_clusters:
                new_pools[gid].append((0.5 + _stable_jitter(tid), tid))

    def enough(c: ClusterTaste) -> bool:
        return len(fam_pools.get(c.cluster_id, ())) >= cfg.min_cluster_tracks_for_mix

    rotation = sorted((c for c in clusters if c.rotation_slot and enough(c)),
                      key=lambda c: c.short_share, reverse=True)[: cfg.max_rotation_slots]
    regular = [c for c in clusters if c.permanent and enough(c)]   # already sorted by blended
    regular = regular[: max(cfg.max_mixes - len(rotation), 0)]

    mixes: list[Mix] = []
    for c in rotation:
        mixes.append(Mix(f"New in your rotation: {c.label}", "rotation", c.cluster_id, c.label,
                         c.blended,
                         _build_one(c.cluster_id, cfg.rotation_familiar_fraction,
                                    fam_pools[c.cluster_id], new_pools.get(c.cluster_id, []),
                                    tracks, cfg)))
    for n, c in enumerate(regular, start=1):
        mixes.append(Mix(f"Daily Mix {n}: {c.label}", "daily", c.cluster_id, c.label, c.blended,
                         _build_one(c.cluster_id, cfg.mix_familiar_fraction,
                                    fam_pools[c.cluster_id], new_pools.get(c.cluster_id, []),
                                    tracks, cfg)))
    return mixes
