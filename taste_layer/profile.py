"""Per-track fading memories, taste clusters and the blended profile."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional

from .config import TasteConfig
from .models import DAY, Event, Track, classify, cosine, decay, normalize, tolist, vadd, vscale


@dataclass
class TrackStats:
    short: float = 0.0          # decayed sum, short half-life (can be negative)
    long: float = 0.0           # decayed sum, long half-life (can be negative)
    banned: bool = False
    liked: bool = False
    win_plays: int = 0          # plays (full+partial+skip) inside the burst window
    win_full: int = 0
    win_skips: int = 0
    last_ts: float = 0.0
    first_ts: float = float("inf")


def compute_track_stats(events: Iterable[Event], tracks: Mapping[str, Track],
                        as_of: float, cfg: TasteConfig) -> dict[str, TrackStats]:
    """Replay the event log up to ``as_of``.

    Production can keep the same numbers as running totals instead
    (total = total * decay(dt) + weight), which gives identical results.
    """
    stats: dict[str, TrackStats] = {}
    win_start = as_of - cfg.burst_window_hours * 3600.0
    for e in events:
        if e.ts > as_of:
            continue                      # never peek at the future
        track = tracks.get(e.track_id)
        if track is None:
            continue                      # deleted / unknown track
        label, w = classify(e, track, cfg)
        age = (as_of - e.ts) / DAY
        s = stats.setdefault(e.track_id, TrackStats())
        hl_s, hl_l = cfg.short_half_life_days, cfg.long_half_life_days
        if e.half_life_days:                  # onboarding picks fade faster than the long memory (30 Nov 2026)
            hl_s, hl_l = min(hl_s, e.half_life_days), min(hl_l, e.half_life_days)
        s.short += w * decay(age, hl_s)
        s.long += w * decay(age, hl_l)
        s.last_ts = max(s.last_ts, e.ts)
        if label in ("full", "partial", "skip"):
            s.first_ts = min(s.first_ts, e.ts)
        if label == "ban":
            s.banned = True
        elif label == "like":
            s.liked = True
        if e.ts >= win_start and label in ("full", "partial", "skip"):
            s.win_plays += 1
            s.win_full += label == "full"
            s.win_skips += label == "skip"
    return stats


# --- clustering ---------------------------------------------------------------

CENTRE_PRIOR = 2.0

@dataclass
class Clustering:
    assign: dict[str, str]                    # track id -> cluster id
    centroids: dict[str, list[float]]         # cluster id -> unit vector (embedding clusters)
    labels: dict[str, str]                    # cluster id -> human label
    next_id: int


def cluster_tracks(track_ids: list[str], tracks: Mapping[str, Track], cfg: TasteConfig,
                   prev_centroids: Optional[Mapping[str, list[float]]] = None,
                   next_id: int = 1, pinned: Optional[Mapping[str, str]] = None) -> Clustering:
    """Group a user's played tracks by sound.

    Tracks with an embedding use a one-pass "leader" clustering seeded with
    last night's centres, so cluster ids stay stable from day to day (the
    burst timer needs that). Tracks without an embedding fall back to their
    genre tag. ``track_ids`` should be ordered strongest-first.
    """
    prev_centroids = prev_centroids or {}
    sums: dict[str, list[float]] = {}
    counts: Counter = Counter()
    centres: dict[str, list[float]] = {cid: normalize(v) for cid, v in prev_centroids.items()}
    assign: dict[str, str] = {}

    for tid in track_ids:
        t = tracks[tid]
        if t.embedding is None:
            assign[tid] = "genre:" + (t.genre or "unknown")
            continue
        v = normalize(t.embedding)
        best_cid, best_sim = None, -2.0
        if pinned and pinned.get(tid) in centres:
            best_cid, best_sim = pinned[tid], 1.0     # a new sound's songs stay together (engine.new_sound_centres)
        else:
            for cid, c in centres.items():
                sim = cosine(v, c)
                if sim > best_sim:
                    best_cid, best_sim = cid, sim
        if best_cid is None or best_sim < cfg.cluster_similarity:
            best_cid = f"c{next_id}"
            next_id += 1
            sums[best_cid] = vscale(v, 0.0)
        if best_cid not in sums:
            # a centre carried over from last night (or a new-sound centre) starts with the weight of CENTRE_PRIOR songs,
            # so its first member does not replace it outright (merged 30 Nov 2026: real vectors are noisier)
            sums[best_cid] = vscale(normalize(centres[best_cid]), CENTRE_PRIOR)
        sums[best_cid] = vadd(sums[best_cid], v)
        counts[best_cid] += 1
        centres[best_cid] = normalize(sums[best_cid])   # running mean
        assign[tid] = best_cid

    centroids = {cid: centres[cid] for cid in counts}  # drop centres nobody joined
    members: dict[str, list[str]] = defaultdict(list)
    for tid, cid in assign.items():
        members[cid].append(tid)
    labels = {}
    for cid, tids in members.items():
        genres = Counter(tracks[t].genre or "unknown" for t in tids)
        labels[cid] = genres.most_common(1)[0][0]
    return Clustering(assign, centroids, labels, next_id)


# --- profile --------------------------------------------------------------------

@dataclass
class ClusterTaste:
    cluster_id: str
    label: str
    n_tracks: int
    short: float
    long: float
    short_share: float = 0.0
    long_share: float = 0.0
    blended: float = 0.0
    window_tracks: int = 0
    window_full: int = 0
    window_skip_rate: float = 0.0
    is_burst: bool = False
    permanent: bool = False
    rotation_slot: bool = False
    burst_reasons: list[str] = field(default_factory=list)  # why it is / isn't a burst


def aggregate_clusters(stats: Mapping[str, TrackStats], clustering: Clustering,
                       cfg: TasteConfig) -> list[ClusterTaste]:
    rows: dict[str, ClusterTaste] = {}
    win_plays: Counter = Counter()
    win_skips: Counter = Counter()
    for tid, cid in clustering.assign.items():
        s = stats[tid]
        row = rows.get(cid)
        if row is None:
            row = rows[cid] = ClusterTaste(cid, clustering.labels.get(cid, cid), 0, 0.0, 0.0)
        row.n_tracks += 1
        row.short += s.short
        row.long += s.long
        if s.win_plays - s.win_skips > 0:
            row.window_tracks += 1
        row.window_full += s.win_full
        win_plays[cid] += s.win_plays
        win_skips[cid] += s.win_skips

    tot_short = sum(max(r.short, 0.0) for r in rows.values()) or 1.0
    tot_long = sum(max(r.long, 0.0) for r in rows.values()) or 1.0
    for cid, r in rows.items():
        r.short_share = max(r.short, 0.0) / tot_short
        r.long_share = max(r.long, 0.0) / tot_long
        r.blended = cfg.short_weight * r.short_share + cfg.long_weight * r.long_share
        r.window_skip_rate = win_skips[cid] / win_plays[cid] if win_plays[cid] else 0.0
        r.permanent = r.long_share >= cfg.permanent_long_share
        r.is_burst, r.burst_reasons = _burst_check(r, cfg)
    return sorted(rows.values(), key=lambda r: r.blended, reverse=True)


def _burst_check(r: ClusterTaste, cfg: TasteConfig) -> tuple[bool, list[str]]:
    checks = [
        (r.short_share >= cfg.burst_ratio * r.long_share,
         f"short/long ratio {r.short_share / r.long_share if r.long_share else float('inf'):.1f} (need {cfg.burst_ratio:g})"),
        (r.short_share >= cfg.burst_min_short_share,
         f"short share {r.short_share:.0%} (need {cfg.burst_min_short_share:.0%})"),
        (r.window_tracks >= cfg.burst_min_tracks,
         f"{r.window_tracks} tracks in {cfg.burst_window_hours:g} h (need {cfg.burst_min_tracks})"),
        (r.window_full >= cfg.burst_min_full_plays,
         f"{r.window_full} full plays (need {cfg.burst_min_full_plays})"),
        (r.window_skip_rate < cfg.burst_max_skip_rate,
         f"skip rate {r.window_skip_rate:.0%} (need < {cfg.burst_max_skip_rate:.0%})"),
    ]
    failed = [msg for ok, msg in checks if not ok]
    return (not failed), (failed or ["all burst checks passed"])


def track_blend_scores(stats: Mapping[str, TrackStats], cfg: TasteConfig) -> dict[str, float]:
    """Each track's share of the blended taste (positive part only)."""
    tot_s = sum(max(s.short, 0.0) for s in stats.values()) or 1.0
    tot_l = sum(max(s.long, 0.0) for s in stats.values()) or 1.0
    return {tid: cfg.short_weight * s.short / tot_s + cfg.long_weight * s.long / tot_l
            for tid, s in stats.items()}


def tag_weights(stats: Mapping[str, TrackStats], tracks: Mapping[str, Track],
                cfg: TasteConfig) -> dict[str, float]:
    """Blended weight per genre/tag, summing to 1 (for dashboards / playlist box)."""
    out: Counter = Counter()
    for tid, score in track_blend_scores(stats, cfg).items():
        if score <= 0 or stats[tid].banned:
            continue
        t = tracks[tid]
        names = {t.genre, *t.tags} - {""}
        for name in names:
            out[name] += score / len(names)
    total = sum(out.values()) or 1.0
    return {k: v / total for k, v in out.most_common()}


def taste_vector(stats: Mapping[str, TrackStats], tracks: Mapping[str, Track],
                 cfg: TasteConfig) -> Optional[list[float]]:
    """Blended average embedding ("where your taste sits"), for Radio/Discovery seeds."""
    acc: Optional[list[float]] = None
    for tid, score in track_blend_scores(stats, cfg).items():
        emb = tracks[tid].embedding
        if score <= 0 or emb is None:
            continue
        v = normalize(emb)
        acc = vscale(v, score) if acc is None else vadd(acc, vscale(v, score))
    return tolist(normalize(acc)) if acc is not None else None
