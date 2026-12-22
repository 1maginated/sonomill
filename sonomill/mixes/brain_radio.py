#!/usr/bin/env python3
r"""Preview a personalized one-song radio run and, on explicit apply, append it to Navidrome's saved queue.

The selected seed anchors the sound match. Existing recommendation scores supply the taste, genre,
freshness, rating and skip evidence. `flow.py` supplies transition costs for ordering the short run.
Preview is the default. The optional server-queue handoff requires AmpSonic's Manual sync mode, an already
saved queue, an explicit --apply flag, and typing APPEND. AmpSonic must then Load from Server by hand.

Examples:
  python -m sonomill.mixes.brain_radio --recent-added
  python -m sonomill.mixes.brain_radio --seed VIDEO_ID --mode balanced
  python -m sonomill.mixes.brain_radio --seed VIDEO_ID --exclude ALREADY_QUEUED_ID
  python -m sonomill.mixes.brain_radio --saved-current --append-to-server-queue
  python -m sonomill.mixes.brain_radio --saved-current --append-to-server-queue --apply
"""
import argparse
import json
import os
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

import sonomill.mixes   # first: puts the app folder on the import path
HERE = sonomill.mixes.app_folder()

from sonomill.listening import digest  # noqa: E402
from sonomill.mixes import flow  # noqa: E402
from sonomill.discovery import recommend  # noqa: E402
from sonomill.discovery.recommend_apply import KEYFILE, ND  # noqa: E402
from sonomill.discovery import similar  # noqa: E402
import sonopaths  # noqa: E402

MODE_WEIGHTS = {
    "familiar": (0.65, 0.35, 0.0),
    "balanced": (0.55, 0.40, 0.05),
    "explore": (0.42, 0.43, 0.15),
}
QUEUE_COUNT = 7
MAX_ARTIST = 2
MAX_CLUSTER = 2
MAX_NEAR_DUPLICATE = 0.94
QUEUE_SNAPSHOTS = HERE / "digest" / "brain-radio-queue-snapshots"


def norm_text(value):
    folded = unicodedata.normalize("NFKD", str(value or "")).casefold()
    return "".join(c for c in folded if c.isalnum())


def taste_percentiles(rows):
    ordered = sorted(rows, key=lambda r: (-float(r.get("score", 0)), r["id"]))
    n = max(1, len(ordered) - 1)
    return {row["id"]: 1.0 - rank / n for rank, row in enumerate(ordered)}


def recent_vector_seed(ids):
    positions = digest.full_positions()
    available = set(ids)
    for sid, _position in sorted(positions.items(), key=lambda item: item[1]):
        if sid in available:
            return sid
    raise RuntimeError("the newest songs in the Full playlist do not have audio vectors yet")


def resolve_seed(query, ids, meta):
    sid = similar.resolve(query, meta, ids)
    if sid not in ids:
        raise RuntimeError("the seed does not have an audio vector yet")
    return sid


def server_login():
    if not KEYFILE.exists():
        raise RuntimeError("Navidrome login is not configured; run python -m sonomill.accounts.set_login first")
    lines = [line.strip() for line in KEYFILE.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if len(lines) < 2:
        raise RuntimeError("Navidrome login file is incomplete")
    return ND(os.environ.get("SONO_NAVIDROME_URL") or "http://%s:4533" % __import__("sonopaths").TAILSCALE_IP, lines[0], lines[1])


def read_saved_queue(nd):
    queue = nd.call("getPlayQueue").get("playQueue") or {}
    entries = queue.get("entry") or []
    if isinstance(entries, dict):
        entries = [entries]
    ids = [str(entry["id"]) for entry in entries if isinstance(entry, dict) and entry.get("id")]
    current = str(queue.get("current") or "")
    if not ids or not current or current not in ids:
        raise RuntimeError("Navidrome has no saved queue with a valid current song. In AmpSonic, set Sync Queue Between Devices to Manual and tap Save to Server first.")
    return {"ids": ids, "current": current, "position": int(queue.get("position") or 0),
            "changed": queue.get("changed")}


def library_id_maps():
    db = digest.load_db()
    _songs, nd2vid = digest.build_songs(db)
    priority = {}
    for ndid, path, *_rest in db["songs"]:
        vid = nd2vid.get(ndid)
        if not vid:
            continue
        norm_path = str(path).replace("\\", "/")
        rank = 0 if norm_path.startswith(sonopaths.MAIN_PREFIX) else 1 if norm_path.startswith("Discovery Trial/") else 2
        old = priority.get(vid)
        if old is None or rank < old[0]:
            priority[vid] = (rank, ndid)
    vid2nd = {vid: row[1] for vid, row in priority.items()}
    return nd2vid, vid2nd


def queue_fingerprint(queue):
    raw = {"ids": queue["ids"], "current": queue["current"], "position": queue["position"]}
    import hashlib
    return hashlib.sha256(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def save_queue_append(nd, original, add_ids, seed_id):
    # Refuse a stale preview so another device's queue edits are never silently overwritten.
    latest = read_saved_queue(nd)
    if queue_fingerprint(latest) != queue_fingerprint(original):
        raise RuntimeError("the saved queue changed after preview; nothing was written. Save the current AmpSonic queue and preview again")
    snapshot = {"saved_at": datetime.now().astimezone().isoformat(), "queue": original,
                "brain_radio_added_ids": add_ids, "seed_video_id": seed_id}
    QUEUE_SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    snap = QUEUE_SNAPSHOTS / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
    snap.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    wanted = original["ids"] + list(add_ids)
    nd.call("savePlayQueue", id=wanted, current=original["current"], position=original["position"])
    verify = read_saved_queue(nd)
    if verify["ids"] != wanted or verify["current"] != original["current"] or verify["position"] != original["position"]:
        raise RuntimeError("Navidrome did not return the appended queue exactly as saved. Original queue snapshot: %s" % snap)
    return snap


def build(seed, count, mode, exclude):
    now = time.time()
    # This is the same read-only analysis used by recommendation reports. It makes a temporary
    # database snapshot and does not write a playlist, tag, server DB, or player queue.
    recommend.analyse(now, count=80)
    rows = recommend.LAST_ROWS
    if not rows:
        raise RuntimeError("the recommendation brain produced no eligible candidates")

    ids, index, matrix, _model_weights, vector_note = recommend.vector_data()
    seed_id = recent_vector_seed(ids) if seed == "__recent_added__" else resolve_seed(seed, ids, similar.read_jsonl(similar.META))
    if seed_id not in index:
        raise RuntimeError("the seed vector disappeared from the current model set")

    row_by_id = {row["id"]: row for row in rows if row["id"] in index}
    blocked = set(exclude) | {seed_id} | set(__import__("sonomill.mixes.video_mixes", fromlist=["_"]).stems())   # 20 Nov 2026: no video mixes or loops (mixlist.py, PL-02)
    candidates = [row for sid, row in row_by_id.items() if sid not in blocked]
    if not candidates:
        raise RuntimeError("no candidates remain after seed and queue exclusions")

    taste = taste_percentiles(candidates)
    sound_weight, taste_weight, novelty_weight = MODE_WEIGHTS[mode]
    seed_vec = matrix[index[seed_id]]
    seed_sim = {row["id"]: float(matrix[index[row["id"]]] @ seed_vec) for row in candidates}
    sim_lo = min(seed_sim.values())
    sim_hi = max(seed_sim.values())
    sim_span = max(1e-9, sim_hi - sim_lo)

    aud = similar.read_jsonl(similar.AUDIO)
    meta = similar.read_jsonl(similar.META)
    genres = similar.read_jsonl(similar.RESULTS)
    bpm = {sid: float(row["bpm"]) for sid, row in aud.items() if row.get("bpm")}

    scored = {}
    for row in candidates:
        sid = row["id"]
        sound = max(0.0, min(1.0, (seed_sim[sid] - sim_lo) / sim_span))
        fresh = 1.0 if row.get("unplayed") else 0.0
        row["brain_radio_score"] = sound_weight * sound + taste_weight * taste[sid] + novelty_weight * fresh
        row["seed_similarity"] = seed_sim[sid]
        row["seed_similarity_rank"] = sound
        scored[sid] = row

    # Keep the transition matrix bounded while retaining a broad pool for the greedy chain.
    pool = sorted(scored.values(), key=lambda r: (-r["brain_radio_score"], r["id"]))[:160]
    paths = [sonopaths.MAIN_PREFIX + seed_id + ".mp3"] + [sonopaths.MAIN_PREFIX + row["id"] + ".mp3" for row in pool]
    costs, _energy = flow.cost_matrix([Path(p).stem for p in paths])
    selected = [seed_id]
    artist_count = Counter()
    cluster_count = Counter()
    chosen_rows = []
    remaining = {row["id"]: row for row in pool}
    while remaining and len(chosen_rows) < count:
        current = selected[-1]
        current_idx = 0 if current == seed_id else 1 + next(i for i, r in enumerate(pool) if r["id"] == current)
        choices = []
        for sid, row in remaining.items():
            artist = norm_text(row.get("artist")) or "(unknown)"
            cluster = row.get("cluster") or "(unknown)"
            if artist_count[artist] >= MAX_ARTIST or cluster_count[cluster] >= MAX_CLUSTER:
                continue
            title_key = norm_text(row.get("title"))
            if title_key and any(
                norm_text(row.get("title")) == norm_text(other.get("title")) and
                norm_text(row.get("artist")) == norm_text(other.get("artist"))
                for other in chosen_rows
            ):
                continue
            row_idx = 1 + next(i for i, candidate in enumerate(pool) if candidate["id"] == sid)
            near = max(float(matrix[index[sid]] @ matrix[index[chosen]]) for chosen in selected)
            if near >= MAX_NEAR_DUPLICATE:
                continue
            transition_cost = float(costs[current_idx, row_idx])
            transition_fit = float(np.exp(-0.55 * max(0.0, transition_cost)))
            chain_score = 0.78 * float(row["brain_radio_score"]) + 0.22 * transition_fit
            choices.append((chain_score, sid, row, transition_cost, transition_fit))
        if not choices:
            break
        _score, sid, row, transition_cost, transition_fit = max(choices, key=lambda x: (x[0], x[1]))
        row["transition_cost"] = transition_cost
        row["transition_fit"] = transition_fit
        chosen_rows.append(row)
        selected.append(sid)
        artist = norm_text(row.get("artist")) or "(unknown)"
        cluster = row.get("cluster") or "(unknown)"
        artist_count[artist] += 1
        cluster_count[cluster] += 1
        remaining.pop(sid)

    seed_meta = meta.get(seed_id) or {}
    seed_genres = genres.get(seed_id, {}).get("genres") or []
    return {
        "seed": {"id": seed_id, "title": seed_meta.get("title") or seed_id,
                 "artist": seed_meta.get("artist") or "", "genres": seed_genres,
                 "bpm": bpm.get(seed_id)},
        "mode": mode,
        "model_note": vector_note,
        "count": len(chosen_rows),
        "recommendations": [
            {"id": row["id"], "title": row["title"], "artist": row["artist"],
             "genres": row.get("genres") or [], "bpm": bpm.get(row["id"]),
             "score": round(row["brain_radio_score"], 4),
             "seed_similarity": round(row["seed_similarity"], 4),
             "brain_score": round(float(row["score"]), 4),
             "transition_fit": round(row["transition_fit"], 3),
             "reasons": row.get("reasons") or []}
            for row in chosen_rows
        ],
    }


def main():
    from sonomill.core import users   # multi-user slice 3: Brain Radio is owner-only (plan 7 q1); another user's run stops here
    if not users.has(users.current(), "brain_radio"):
        print("brain_radio: owner-only feature; nothing to do for %s" % users.current())
        return 0
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Preview a personalized next-song queue; never writes a playlist or queue.")
    seeds = ap.add_mutually_exclusive_group(required=False)
    seeds.add_argument("--seed", help="song id or unique part of a title")
    seeds.add_argument("--recent-added", action="store_true", help="use the newest Full playlist song with a vector")
    seeds.add_argument("--saved-current", action="store_true", help="use the current song in Navidrome's saved queue")
    ap.add_argument("--append-to-server-queue", action="store_true", help="preview appending to the saved server queue; write requires --apply and typed confirmation")
    ap.add_argument("--apply", action="store_true", help="save the appended queue to Navidrome after typing APPEND")
    ap.add_argument("--count", type=int, default=QUEUE_COUNT, help="recommendations after the seed (default: 7)")
    ap.add_argument("--mode", choices=tuple(MODE_WEIGHTS), default="balanced")
    ap.add_argument("--exclude", action="append", default=[], help="queued song id to leave out; may be repeated")
    args = ap.parse_args()
    if not 1 <= args.count <= 20:
        ap.error("--count must be from 1 to 20")
    if args.apply and not args.append_to_server_queue:
        ap.error("--apply requires --append-to-server-queue")
    if args.append_to_server_queue and not args.saved_current:
        ap.error("--append-to-server-queue requires --saved-current so the live seed and queue can be verified")
    if not args.saved_current and not args.seed and not args.recent_added:
        ap.error("choose --seed, --recent-added, or --saved-current")
    try:
        nd = original = None
        exclude = list(args.exclude)
        seed = "__recent_added__" if args.recent_added else args.seed
        queue_ids = []
        nd2vid = vid2nd = None
        if args.saved_current:
            nd = server_login()
            original = read_saved_queue(nd)
            nd2vid, vid2nd = library_id_maps()
            seed = nd2vid.get(original["current"])
            if not seed:
                raise RuntimeError("the saved current song is not mapped to a library track")
            queue_ids = original["ids"]
            exclude.extend(nd2vid[mid] for mid in queue_ids if mid in nd2vid)
        result = build(seed, args.count, args.mode, exclude)
        add_ids = []
        if args.append_to_server_queue:
            add_ids = [vid2nd[row["id"]] for row in result["recommendations"] if row["id"] in vid2nd]
            if not add_ids:
                raise RuntimeError("no recommendations qualified; refusing an empty queue write")
            if len(add_ids) != len(result["recommendations"]):
                raise RuntimeError("one or more recommendations have no Navidrome media ID; refusing a partial queue append")
            if set(add_ids) & set(queue_ids):
                raise RuntimeError("a recommended Navidrome ID is already in the saved queue; refusing a duplicate append")
    except Exception as exc:
        ap.exit(2, "Brain Radio preview unavailable: %s\n" % exc)

    seed = result["seed"]
    if args.apply:
        print("Brain Radio queue append")
    elif args.append_to_server_queue:
        print("Brain Radio queue append preview (saved queue unchanged)")
    else:
        print("Brain Radio preview (read-only; no queue changed)")
    print("Mode: %s | %s" % (result["mode"].title(), result["model_note"]))
    print("Seed: %s — %s%s%s" % (seed["title"], seed["artist"],
          " | " if seed["genres"] else "", ", ".join(seed["genres"])))
    if seed["bpm"]:
        print("      %.0f BPM" % seed["bpm"])
    print("\nNext (%d):" % result["count"])
    for n, row in enumerate(result["recommendations"], 1):
        tags = ", ".join(row["genres"][:2])
        bpm_text = " | %.0f BPM" % row["bpm"] if row["bpm"] else ""
        reason = "; ".join(row["reasons"][:2])
        print("%2d. %s — %s%s%s" % (n, row["title"], row["artist"],
              (" | " + tags) if tags else "", bpm_text))
        print("    seed %.3f | taste %.3f | transition %.2f | %s" % (
            row["seed_similarity"], row["brain_score"], row["transition_fit"], reason))
    if result["count"] < args.count:
        print("\nOnly %d of %d requested tracks passed the diversity filters." % (result["count"], args.count))
    if args.append_to_server_queue:
        print("\nSaved queue: %d tracks; current track and position will be preserved." % len(original["ids"]))
        print("Planned append: %d tracks. Automatic sync should show it in AmpSonic; Manual mode requires Load from Server." % len(add_ids))
        if args.apply:
            try:
                answer = input("Type APPEND to write this queue to Navidrome (no playback starts): ")
            except EOFError:
                ap.exit(2, "No interactive confirmation received; nothing was written.\n")
            if answer.strip() != "APPEND":
                ap.exit(2, "Confirmation did not match; nothing was written.\n")
            try:
                snap = save_queue_append(nd, original, add_ids, seed["id"])
            except Exception as exc:
                ap.exit(2, "Queue append failed: %s\n" % exc)
            print("Saved and verified the appended server queue. Snapshot: %s" % snap)


if __name__ == "__main__":
    main()
