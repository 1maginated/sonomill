#!/usr/bin/env python3
r"""brain.py - the library brain's say in the Daily mixes (31 Oct 2026).

What it does
  Every night (run-digest.ps1, about 3:31 AM, before the 4 AM mix flip) `python brain.py --build` scores EVERY song in the library with
  the same evidence recommend.py uses (sound similarity to what you played lately via the CLAP+MERT vectors, long-term and recent
  taste by cluster and genre, time-of-day context, skips, stars, freshness, anime and trip context) and saves a weight per song in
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

Run:  python C:\navidrome\brain.py --build     (rebuild the weights; about a minute)
      python C:\navidrome\brain.py --show      (distribution, top and bottom songs)
      python C:\navidrome\brain.py --mixes     (how the CURRENT daily mix lists score, from D:\Music\daily-mixes-state.json)
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
import users as _users   # multi-user slice 3: per-user state; the owner's paths are unchanged (users.state_dir)
OUT = _users.state_dir()
SCORES = OUT / "brain-scores.json"
MIX_STATE = _users.state_path("daily-mixes-state.json", legacy=str(_sp.MUSIC / r"daily-mixes-state.json"))

ENABLED = os.environ.get("MIX_BRAIN", "1") != "0"
MAX_AGE_HOURS = 72.0
LOW, SPAN = 0.45, 1.30              # weight = LOW + SPAN * rank percentile (0..1)
DEFAULT_STRENGTH = 1.0
STRENGTH = {"Daily - Wild Card": 0.5, "Daily - Radio": 0.5, "Daily - Hype": 0.8, "Daily - Steady": 0.8, "Daily - Calm": 0.8}

_cache = {"mtime": None, "weights": {}}


def _stem(song):
    """'FULL PLAYLIST V2/abc.mp3' or 'abc.mp3' or 'abc' -> 'abc' (same rule as freshness.py)."""
    s = str(song).replace("\\", "/").rsplit("/", 1)[-1]
    return s[:-4] if s.lower().endswith(".mp3") else s


def _load():
    try:
        st = SCORES.stat()
    except OSError:
        return {}
    if _cache["mtime"] == st.st_mtime:
        return _cache["weights"]
    try:
        data = json.loads(SCORES.read_text(encoding="utf-8"))
        age_h = (time.time() - float(data.get("generated", 0))) / 3600.0
        weights = data.get("weights", {}) if age_h <= MAX_AGE_HOURS else {}
    except Exception:
        weights = {}
    _cache["mtime"], _cache["weights"] = st.st_mtime, weights
    return weights


def weight(song, mix=None):
    """Brain weight of a song id, file name or library path in the given mix (1.0 = no opinion)."""
    if not ENABLED:
        return 1.0
    w = _load().get(_stem(song))
    if w is None:
        return 1.0
    return float(w) ** STRENGTH.get(mix, DEFAULT_STRENGTH)


def build(now=None):
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import recommend
    now = float(now or time.time())
    recommend.analyse(now, 20, keep_all=True)
    rows = sorted(recommend.LAST_ROWS, key=lambda r: r["score"])
    n = len(rows)
    # 21 Nov 2026 (listener isolation): a listener's own library is small (80 songs for u2), so 200 would never be reached;
    # the owner keeps the 200 guard against a broken scoring run.
    floor = 200 if _users.current() == _users.OWNER_UID else 20
    if n < floor:
        raise RuntimeError("only %d songs scored; the old weights were kept" % n)
    weights = {r["id"]: round(LOW + SPAN * i / (n - 1), 3) for i, r in enumerate(rows)}

    def brief(r):
        return {"id": r["id"], "title": r["title"], "artist": r["artist"], "score": r["score"], "plays": r["plays"],
                "skip_penalty": r["skip_penalty"], "reasons": r["reasons"][:3]}

    payload = {"generated": int(now), "built_at": datetime.fromtimestamp(now).isoformat(timespec="seconds"), "songs": n,
               "low": LOW, "span": SPAN, "strength": STRENGTH, "weights": weights,
               "top": [brief(r) for r in rows[::-1][:25]], "bottom": [brief(r) for r in rows[:25]]}
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = SCORES.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, SCORES)
    return payload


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
    a = ap.parse_args()
    t = time.time()
    if a.build or not (a.show or a.mixes):
        try:
            p = build()
        except RuntimeError as e:
            if _users.current() == _users.OWNER_UID:
                raise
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
    except __import__("recommend").NoHistoryYet as e:      # 30 Nov 2026 (packaging): a new install, nothing to learn from yet
        print("nothing to do yet: %s" % e)
        sys.exit(3)          # "not ready": schedule.default.json lists 3 in this step's ok_exits; any other runner still sees it
