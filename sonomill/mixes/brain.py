#!/usr/bin/env python3
r"""brain.py - the library brain's say in the Daily mixes (31 Oct 2026).

What it does
  Every night (run-digest.ps1, about 3:31 AM, before the 4 AM mix flip) `python -m sonomill.mixes.brain --build` scores EVERY song in the library with
  the same evidence recommend.py uses (sound similarity to what you played lately via the CLAP+MERT vectors, long-term and recent
  taste by cluster and genre, time-of-day context, skips, stars, freshness and trip context) and saves a weight per song in
  C:\navidrome\digest\brain-scores.json.  The weight is 0.45 for the lowest-scored song up to 1.75 for the highest (by rank, so the
  spread stays the same however the raw scores move).

  freshness.py multiplies that weight into the draw each Daily mix already makes (replays x newness x skips x BRAIN), so a song that
  fits you now is up to about four times more likely to be picked than one that does not.  Nothing is excluded: the weighted draw only
  changes odds, the cooldown and the genre pools in daily-mixes.py are untouched.

  How strongly each mix listens to the brain (weight ** strength): genre mixes 1.0, Hype/Steady/Calm 0.8, Wild Card and Radio 0.5
  (they are meant to surprise, and Radio has its own similarity logic).

Safety
  * Switch off: environment variable MIX_BRAIN=0 (or ENABLED = False).  A missing, unreadable or older-than-72-h score file means every
    weight is 1.0, exactly the behaviour before the brain.  Build refuses to replace the file when fewer than 200 songs scored.
  * Reads a COPY of Navidrome's database (through recommend.py/digest.py); writes only digest\brain-scores.json.
  * Never touches a music file, tag, playlist or Navidrome row.

Run:  python -m sonomill.mixes.brain --build     (rebuild the weights; about a minute)
      python -m sonomill.mixes.brain --show      (distribution, top and bottom songs)
      python -m sonomill.mixes.brain --mixes     (how the CURRENT daily mix lists score, from D:\Music\daily-mixes-state.json)
"""
import sonomill.mixes   # first: puts the app folder on the import path
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = sonomill.mixes.app_folder()
from sonomill.core import users as _users   # multi-user slice 3: per-user state; the owner's paths are unchanged (users.state_dir)
from sonomill.core.durable import replace_retry
OUT = _users.state_dir()
SCORES = OUT / "brain-scores.json"
MIX_STATE = _users.state_path("daily-mixes-state.json", legacy=str(_sp.MUSIC / r"daily-mixes-state.json"))

ENABLED = os.environ.get("MIX_BRAIN", "1") != "0"
MAX_AGE_HOURS = 72.0
LOW, SPAN = 0.45, 1.30              # weight = LOW + SPAN * rank percentile (0..1)
DEFAULT_STRENGTH = 1.0
STRENGTH = {"Daily - Wild Card": 0.5, "Daily - Radio": 0.5, "Daily - Hype": 0.8, "Daily - Steady": 0.8, "Daily - Calm": 0.8}
# 11 Dec 2026 (roadmap item 12): the ranking is calibrated before ranks become weights (calibrate.order), so the top of the
# list keeps the listener's long-term genre mix. The 9 Dec skew report found phonk at 62.6% of the top 10% (29% of the
# library, 43% of plays) and Gym at 96.6%. BRAIN_CALIBRATE=0 = the plain score order, as before.
CALIBRATE = os.environ.get("BRAIN_CALIBRATE", "1") != "0"
MIN_SCORED = 200                    # the owner's guard against a broken scoring run (listeners: 20)

_cache = {"mtime": None, "weights": {}, "made": 0.0}


def _stem(song):
    """'FULL PLAYLIST V2/abc.mp3' or 'abc.mp3' or 'abc' -> 'abc' (same rule as freshness.py)."""
    from sonomill.core import songkey   # 17 Dec 2026 (48a): one key rule for every format
    return songkey.of(song)


def _load():
    try:
        st = SCORES.stat()
    except OSError:
        return {}
    if _cache["mtime"] != st.st_mtime:
        try:
            data = json.loads(SCORES.read_text(encoding="utf-8"))
            weights, made = data.get("weights", {}), float(data.get("generated", 0))
        except Exception:
            weights, made = {}, 0.0
        _cache.update(mtime=st.st_mtime, weights=weights, made=made)
    # the age is asked every time: a program that runs for days kept using scores it had read while they were fresh
    return _cache["weights"] if time.time() - _cache.get("made", 0.0) <= MAX_AGE_HOURS * 3600 else {}


def weight(song, mix=None):
    """Brain weight of a song id, file name or library path in the given mix (1.0 = no opinion)."""
    if not ENABLED:
        return 1.0
    w = _load().get(_stem(song))
    if w is None:
        return 1.0
    return float(w) ** STRENGTH.get(mix, DEFAULT_STRENGTH)


def _songs_before():
    """How many songs the last build scored; 0 when there was none."""
    try:
        return len(json.loads(SCORES.read_text(encoding="utf-8")).get("weights") or {})
    except (OSError, ValueError, AttributeError):
        return 0


def build(now=None):
    from sonomill.discovery import recommend
    now = float(now or time.time())
    recommend.analyse(now, 20, keep_all=True)
    rows = sorted(recommend.LAST_ROWS, key=lambda r: r["score"])
    n = len(rows)
    # 21 Nov 2026 (listener isolation): a listener's own library is small (80 songs for u2), so 200 would never be reached;
    # the owner keeps the 200 guard against a broken scoring run.
    # 24 Dec 2026 (roadmap 85): the guard only holds once a build had that many songs; a new install may own fewer than 200.
    floor = MIN_SCORED if _users.current() == _users.OWNER_UID and _songs_before() >= MIN_SCORED else 20
    if n < floor:
        raise RuntimeError("only %d songs scored; the old weights were kept" % n)
    calibrated = False
    if CALIBRATE:
        try:
            rows = calibrated_rows(rows)
            calibrated = True
        except Exception as e:   # a calibration problem never costs the night's weights
            print("brain: calibration skipped (%s); plain score order used" % e, file=sys.stderr)
    weights = {r["id"]: round(LOW + SPAN * i / (n - 1), 3) for i, r in enumerate(rows)}

    def brief(r):
        return {"id": r["id"], "title": r["title"], "artist": r["artist"], "score": r["score"], "plays": r["plays"],
                "skip_penalty": r["skip_penalty"], "reasons": r["reasons"][:3]}

    payload = {"generated": int(now), "built_at": datetime.fromtimestamp(now).isoformat(timespec="seconds"), "songs": n,
               "low": LOW, "span": SPAN, "strength": STRENGTH, "calibrated": calibrated, "weights": weights,
               "top": [brief(r) for r in rows[::-1][:25]], "bottom": [brief(r) for r in rows[:25]]}
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = SCORES.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    replace_retry(tmp, SCORES)
    return payload


def _library_genres():
    """{song id: [genres]} from the Genre field the mixes use (daily-mixes-cache.json), so activity tags such as Gym count."""
    from sonomill.mixes import calibrate
    return calibrate.library_genres(_sp.MUSIC / "daily-mixes-cache.json")


def calibrated_rows(rows):
    """rows (lowest score first) reordered so each block of the ranking keeps the long-term genre mix (calibrate.order).

    Target per genre = 0.7 x its share of the listener's plays (Navidrome play counts) + 0.3 x its library share, plus
    calibrate's head-room. Songs are only moved between blocks, never dropped or re-scored, and one genre's songs keep
    their order. Returns rows in the same lowest-first order build() expects."""
    from sonomill.mixes import calibrate
    tags = _library_genres()
    genres_of = {r["id"]: (tags.get(r["id"]) or r.get("genres") or []) for r in rows}
    plays = [r["id"] for r in rows for _ in range(int(r.get("plays") or 0))]
    tgt = calibrate.target(plays, list(genres_of), genres_of)
    block = max(10, len(rows) // 20)       # blocks of 5% of the library: the top 10% is two calibrated blocks
    by_id = {r["id"]: r for r in rows}
    best_first = calibrate.order([r["id"] for r in reversed(rows)], genres_of, tgt, block)
    return [by_id[i] for i in reversed(best_first)]


def show():
    d = json.loads(SCORES.read_text(encoding="utf-8"))
    print("brain-scores.json: %d songs scored, built %s" % (d["songs"], d["built_at"]))
    print("weight range %.2f to %.2f (strength per mix: %s, default %.1f)" % (d["low"], d["low"] + d["span"], d["strength"], DEFAULT_STRENGTH))
    print("\nhighest brain scores:")
    for r in d["top"][:10]:
        print("  %.3f  %s - %s   [%s]" % (r["score"], r["artist"], r["title"], "; ".join(r["reasons"])))
    print("\nlowest brain scores:")
    for r in d["bottom"][:10]:
        print("  %.3f  %s - %s   [plays %d, skip %.2f]" % (r["score"], r["artist"], r["title"], r["plays"], r["skip_penalty"]))


def mixes():
    state = json.loads(MIX_STATE.read_text(encoding="utf-8"))
    w = _load()
    print("%-34s %5s %6s %8s" % ("mix", "songs", "scored", "mean w"))
    for name, cur in sorted(state.get("mixes", {}).items()):
        tr = cur.get("tracks", [])
        got = [w[_stem(t)] for t in tr if _stem(t) in w]
        print("%-34s %5d %6d %8.3f" % (name[:34], len(tr), len(got), (sum(got) / len(got)) if got else 0.0))
    print("(a random draw averages about %.2f; higher means the mix leans to songs the brain likes)" % (LOW + SPAN / 2))


def preview(rows, top_frac=0.1):
    """Read-only: genre-family shares of the top `top_frac` of the ranking, plain score order vs calibrated.
    rows lowest score first, as recommend.LAST_ROWS sorted by score. -> {"plain": {...}, "calibrated": {...}, "n": k}"""
    from sonomill.mixes import calibrate
    tags = _library_genres()
    genres_of = {r["id"]: (tags.get(r["id"]) or r.get("genres") or []) for r in rows}
    k = max(1, int(len(rows) * top_frac))
    out = {"n": k}
    for name, ordered in (("plain", rows), ("calibrated", calibrated_rows(rows))):
        top = [r["id"] for r in ordered[::-1][:k]]
        out[name] = calibrate.shares(top, genres_of)
    out["library"] = calibrate.shares(list(genres_of), genres_of)
    return out


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--mixes", action="store_true")
    ap.add_argument("--calibration-preview", action="store_true",
                    help="score the library and print the top 10%% genre mix with and without calibration; writes nothing")
    a = ap.parse_args()
    t = time.time()
    if a.calibration_preview:
        from sonomill.discovery import recommend
        recommend.analyse(t, 20, keep_all=True)
        p = preview(sorted(recommend.LAST_ROWS, key=lambda r: r["score"]))
        lib = p["library"]
        print("top %d songs: genre share, plain score order vs calibrated (library share)" % p["n"])
        for g in sorted(set(p["plain"]) | set(p["calibrated"]), key=lambda g: -p["plain"].get(g, 0))[:12]:
            print("  %-24s %5.1f%%  ->  %5.1f%%   (%4.1f%%)" % (g[:24], 100 * p["plain"].get(g, 0),
                                                            100 * p["calibrated"].get(g, 0), 100 * lib.get(g, 0)))
        return
    if a.build or not (a.show or a.mixes):
        try:
            p = build()
        except RuntimeError as e:
            if _users.current() == _users.OWNER_UID:
                from sonomill.discovery import recommend
                if _songs_before() or isinstance(e, recommend.NoHistoryYet):
                    raise
                raise recommend.NoHistoryYet(str(e)) from e          # never built yet: not ready, not broken
            print("brain [%s]: not built yet (%s)" % (_users.current(), e))   # a new listener: waits for plays and songs
            return
        print("brain: %d songs scored in %.0f s; weights %.2f to %.2f; saved %s" % (p["songs"], time.time() - t, LOW, LOW + SPAN, SCORES))
    if a.show:
        show()
    if a.mixes:
        mixes()


if __name__ == "__main__":
    try:
        main()
    except __import__("sonomill.discovery.recommend", fromlist=["NoHistoryYet"]).NoHistoryYet as e:      # 30 Nov 2026 (packaging): a new install, nothing to learn from yet
        print("nothing to do yet: %s" % e)
        sys.exit(3)          # "not ready": schedule.default.json lists 3 in this step's ok_exits; any other runner still sees it
