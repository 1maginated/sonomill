"""The nightly job: events in, taste profile + daily mixes out."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Iterable, Mapping, Optional

from .config import TasteConfig
from .mixes import Mix, build_mixes
from collections import Counter

from .models import DAY, Event, Track, cosine, tolist
from .profile import (ClusterTaste, aggregate_clusters, cluster_tracks,
                      compute_track_stats, tag_weights, taste_vector)


@dataclass
class UserState:
    """What has to survive between nights for one user (store it as JSON)."""
    centroids: dict[str, list[float]] = field(default_factory=dict)
    next_cluster_id: int = 1
    last_burst_ts: dict[str, float] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> "UserState":
        return cls(**json.loads(text))


@dataclass
class NightlyResult:
    as_of: float
    clusters: list[ClusterTaste]          # the weighted taste profile, strongest first
    tag_weights: dict[str, float]
    taste_vector: Optional[list[float]]
    mixes: list[Mix]                      # ranked daily-mix candidates
    state: UserState
    assign: dict = field(default_factory=dict)   # track id -> cluster id (Sonomill: taste-profile.json "tracks")
    stats: dict = field(default_factory=dict)    # track id -> TrackStats

    def cluster(self, label: str) -> Optional[ClusterTaste]:
        return next((c for c in self.clusters if c.label == label), None)

    def to_dict(self) -> dict:
        return {
            "as_of": self.as_of,
            "profile": [asdict(c) for c in self.clusters],
            "tag_weights": self.tag_weights,
            "mixes": [asdict(m) for m in self.mixes],
        }


def new_sound_centres(order, stats, tracks, as_of, cfg, prev):
    """Yesterday's cluster centres, plus one new centre for each group of alike songs first played inside the burst window
    (at least burst_min_tracks of them) that does not sound like any existing cluster (centre cosine below
    new_sound_split_similarity). Those songs are pinned to their new centre tonight, so a new taste shows as one cluster
    (a burst) instead of being spread over older clusters it partly resembles. -> (centres, next id, {track id: centre id})."""
    centroids = {cid: list(v) for cid, v in prev.centroids.items()}
    next_id = prev.next_cluster_id
    pinned: dict[str, str] = {}
    win = as_of - cfg.burst_window_hours * 3600.0
    fresh = [t for t in order if stats[t].first_ts >= win and stats[t].short > 0
             and tracks.get(t) is not None and tracks[t].embedding is not None]
    if len(fresh) < cfg.burst_min_tracks or not centroids:
        return centroids, next_id, pinned
    groups = cluster_tracks(fresh, tracks, cfg)
    members = Counter(groups.assign.values())
    for gid, centre in groups.centroids.items():
        if members[gid] < cfg.burst_min_tracks:
            continue
        best = max(cosine(centre, v) for v in centroids.values())
        if best < cfg.new_sound_split_similarity:
            cid = f"c{next_id}"
            centroids[cid] = centre
            next_id += 1
            pinned.update({t: cid for t, g in groups.assign.items() if g == gid})
    return centroids, next_id, pinned


def run_nightly(events: Iterable[Event], tracks: Mapping[str, Track], as_of: float,
                state: Optional[UserState] = None,
                cfg: Optional[TasteConfig] = None) -> NightlyResult:
    """Run one user's nightly taste update as of ``as_of`` (unix seconds).

    Pure function apart from the returned state: pass yesterday's state in to
    keep cluster ids and burst timers stable.
    """
    cfg = cfg or TasteConfig()
    prev = state or UserState()
    stats = compute_track_stats(events, tracks, as_of, cfg)

    # strongest tracks seed clusters first -> stable, sensible centres
    order = sorted(stats, key=lambda t: (stats[t].long, t), reverse=True)
    centroids, next_id, pinned = new_sound_centres(order, stats, tracks, as_of, cfg, prev)
    clustering = cluster_tracks(order, tracks, cfg, centroids, next_id, pinned)
    clusters = aggregate_clusters(stats, clustering, cfg)

    last_burst = dict(prev.last_burst_ts)
    for c in clusters:
        if c.is_burst:
            last_burst[c.cluster_id] = as_of
        last = last_burst.get(c.cluster_id)
        in_slot = last is not None and as_of - last <= cfg.burst_slot_days * DAY
        if (in_slot and not c.is_burst
                and c.short_share >= cfg.rotation_keep_short_share
                and c.short_share >= cfg.rotation_keep_ratio * c.long_share):
            last_burst[c.cluster_id] = last = as_of     # still in rotation: keep the slot
        c.rotation_slot = (not c.permanent and last is not None
                           and as_of - last <= cfg.burst_slot_days * DAY)
    # forget timers that ran out long ago
    last_burst = {k: v for k, v in last_burst.items()
                  if as_of - v <= 4 * cfg.burst_slot_days * DAY}

    centroids = {cid: [round(x, 6) for x in tolist(v)] for cid, v in clustering.centroids.items()}   # JSON-safe
    new_state = UserState(centroids, clustering.next_id, last_burst)
    mixes = build_mixes(clusters, stats, clustering, tracks, cfg)
    return NightlyResult(as_of, clusters, tag_weights(stats, tracks, cfg),
                         taste_vector(stats, tracks, cfg), mixes, new_state, clustering.assign, stats)
