r"""Flow-aware ordering (roadmap step 4): put the songs of a mix in an order that plays smoothly.

It never adds or drops songs; it only reorders the list it is given. Deterministic: the same songs
always come out in the same order, so a mix keeps its order all day.

Transition cost between two songs = sound difference (blend of general CLAP + MERT, same as
similar.py) + tempo mismatch (same, double or half counts as a match) + energy jump + loudness jump
+ same artist back to back. The best open path is searched with several greedy starts followed by
2-opt and move-one-song improvement. Optional arc="build" adds a gentle warm-up -> peak -> ease-off
energy shape (used for Gym and Hype).

Usage:
  python C:\navidrome\flow.py                      # compare today's stored mixes: current order vs flow order
  python C:\navidrome\flow.py --mix "Daily - Gym"  # just one mix
Library use:  import flow;  flow.order(tracks, arc=None) -> reordered list (falls back to the input on any problem)
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse, json, sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(_sp.NAV))
from sonomill.discovery import similar

STATE = Path(str(_sp.MUSIC / r"daily-mixes-state.json"))
W_SIM, W_TEMPO, W_ENERGY, W_LOUD, W_ARTIST, W_ARC = 1.0, 0.25, 0.8, 0.03, 0.4, 1.5
NEUTRAL_SIM = 0.3          # similarity assumed when a song has no vectors yet
_cache = {}


def _load():
    """Library-wide data, loaded once per process."""
    if "d" in _cache:
        return _cache["d"]
    weights, _ = similar.pick_models("auto", 0.5)
    ids, mats = similar.build(list(weights))
    index = {i: k for k, i in enumerate(ids)}
    aud = similar.read_jsonl(similar.AUDIO)
    meta = similar.read_jsonl(similar.META)
    feats = {}
    for key in ("rms_db", "centroid", "onset", "bass"):
        vals = sorted((o[key], i) for i, o in aud.items() if isinstance(o.get(key), (int, float)))
        n = len(vals)
        for r, (_, i) in enumerate(vals):
            feats.setdefault(i, {})[key] = r / (n - 1) if n > 1 else 0.5
    energy = {i: float(np.mean(list(f.values()))) for i, f in feats.items() if len(f) >= 3}
    d = dict(weights=weights, mats=mats, index=index, aud=aud, meta=meta, energy=energy)
    _cache["d"] = d
    return d


def _sid(track):
    return Path(track).stem


def _tempo_d(b1, b2):
    """Octave distance between two tempi with double/half time counted as a match: 0 .. 0.5."""
    if not b1 or not b2:
        return 0.0
    r = float(np.log2(b2 / b1))
    return min(abs(r - t) for t in (-1.0, 0.0, 1.0))


def _artist(meta, i):
    m = meta.get(i) or {}
    return (m.get("artist") or m.get("channel") or "").strip().lower()


def cost_matrix(ids):
    """n x n transition costs (symmetric) plus the per-song energy vector (0..1, 0.5 if unknown)."""
    d = _load()
    n = len(ids)
    S = np.full((n, n), NEUTRAL_SIM, dtype=np.float64)
    have = [k for k, i in enumerate(ids) if i in d["index"]]
    if len(have) > 1:
        rows = [d["index"][ids[k]] for k in have]
        sub = sum(w * (d["mats"][m][rows] @ d["mats"][m][rows].T) for m, w in d["weights"].items())
        S[np.ix_(have, have)] = np.clip(sub, -1, 1)
    bpm = [float(d["aud"].get(i, {}).get("bpm") or 0) for i in ids]
    rms = [d["aud"].get(i, {}).get("rms_db") for i in ids]
    en = np.array([d["energy"].get(i, 0.5) for i in ids], dtype=np.float64)
    art = [_artist(d["meta"], i) for i in ids]
    C = W_SIM * (1 - S)
    for a in range(n):
        for b in range(n):
            if a == b:
                continue
            c = min(_tempo_d(bpm[a], bpm[b]) / 0.17, 3.0) * W_TEMPO
            c += W_ENERGY * abs(en[a] - en[b])
            if isinstance(rms[a], (int, float)) and isinstance(rms[b], (int, float)):
                c += min(W_LOUD * abs(rms[a] - rms[b]), 0.3)
            if art[a] and art[a] == art[b]:
                c += W_ARTIST
            C[a, b] += c
    C = (C + C.T) / 2
    np.fill_diagonal(C, 0)
    return C, en


def _arc_target(n, en, arc="build"):
    """Wanted energy at each position: warm up, peak around 70 percent in, ease off a little."""
    lo, hi = float(np.quantile(en, 0.2)), float(np.quantile(en, 0.9))
    t = np.linspace(0, 1, n)
    if arc == "down":
        shape = 1 - 0.85 * t                       # start lively, wind down to the calm end (late-night lists)
    else:
        shape = np.where(t <= 0.7, t / 0.7, 1 - 0.3 * (t - 0.7) / 0.3)
    return lo + (hi - lo) * shape


def _objective(p, C, en, target):
    p = np.asarray(p)
    v = C[p[:-1], p[1:]].sum()
    if target is not None:
        v += W_ARC * ((en[p] - target) ** 2).sum()
    return v


def _greedy(start, C):
    n = len(C)
    path, left = [start], set(range(n)) - {start}
    while left:
        cur = path[-1]
        nxt = min(left, key=lambda j: (C[cur, j], j))
        path.append(nxt)
        left.remove(nxt)
    return path


def _improve(path, C, en, target):
    n = len(path)
    best = _objective(path, C, en, target)
    improved = True
    while improved:
        improved = False
        for i in range(n - 1):                      # 2-opt: reverse path[i..j]
            for j in range(i + 1, n):
                cand = path[:i] + path[i:j + 1][::-1] + path[j + 1:]
                v = _objective(cand, C, en, target)
                if v < best - 1e-9:
                    path, best, improved = cand, v, True
        for i in range(n):                          # move one song somewhere else
            for j in range(n):
                if i == j:
                    continue
                cand = path[:i] + path[i + 1:]
                cand.insert(j, path[i])
                v = _objective(cand, C, en, target)
                if v < best - 1e-9:
                    path, best, improved = cand, v, True
    return path, best


def order(tracks, arc=None, starts=8):
    """Reorder `tracks` (paths like 'FULL PLAYLIST V2/<id>.mp3') for smooth transitions. Falls back to the input."""
    tracks = list(tracks)
    try:
        if len(tracks) < 4:
            return tracks
        ids = [_sid(t) for t in tracks]
        C, en = cost_matrix(ids)
        n = len(tracks)
        target = _arc_target(n, en, arc) if arc in ("build", "down") else None
        by_energy = sorted(range(n), key=lambda k: (en[k], k))
        seeds = sorted({by_energy[round(q * (n - 1))] for q in np.linspace(0, 1, starts)})
        best, best_v = None, None
        for s in seeds:
            p, v = _improve(_greedy(s, C), C, en, target)
            if best_v is None or v < best_v - 1e-9:
                best, best_v = p, v
        if target is None and en[best[0]] > en[best[-1]]:
            best = best[::-1]                       # flat mixes: start on the calmer end
        out = [tracks[k] for k in best]
        if sorted(out) != sorted(tracks):
            return tracks
        return out
    except Exception as e:
        print("flow.order failed (%r); keeping the original order" % (e,), file=sys.stderr)
        return tracks


# 23 Nov 2026 (Discovery v2 placement, docs/designs/discovery-v2.md): Discovery trial songs have no library vector (embed-songs.py
# covers the library and _store only), but discovery.py keeps the vectors of their 45 s previews in discovery-<model>.npz, apart
# from the library's so Radio never suggests a trial path. place_trials() puts the closest-sounding trial songs right after their
# nearest song in a mix that is already in flow order.
def _trial_space():
    """{video id: {model: unit vector}} of trial songs, centred on the same library mean as similar.build()."""
    if "t" in _cache:
        return _cache["t"]
    d = _load()
    ids = list(d["index"])
    tv = {}
    for m in d["weights"]:
        f = similar.CACHE / ("discovery-%s.npz" % m)
        if not f.exists() or not ids:
            continue
        raw = similar.load_vecs(m)
        mu = np.array([raw[i] for i in ids], dtype=np.float32).mean(0)
        z = np.load(f, allow_pickle=False)
        for i, v in zip(z["ids"].tolist(), z["vecs"]):
            v = np.asarray(v, dtype=np.float32) - mu
            tv.setdefault(str(i), {})[m] = v / (np.linalg.norm(v) + 1e-9)
    _cache["t"] = {i: v for i, v in tv.items() if all(m in v for m in d["weights"])}
    return _cache["t"]


def place_trials(tracks, trials, k, avoid=()):
    """Insert up to k of `trials` (paths like 'Discovery Trial/<id>.mp3') into `tracks`, each right after the song in `tracks`
    it sounds most like; trial songs not in `avoid` (already used today) come first, then the closest. -> (new list, chosen
    paths). (tracks, []) when no trial song has a vector or no mix song has one, so the caller can fall back."""
    tracks = list(tracks)
    if k <= 0:
        return tracks, []
    d = _load()
    tv = _trial_space()
    have = [(pos, d["index"][_sid(t)]) for pos, t in enumerate(tracks) if _sid(t) in d["index"]]
    cands = [t for t in trials if _sid(t) in tv and t not in tracks]
    if not have or not cands:
        return tracks, []
    rows = [r for _, r in have]
    ranked = []
    for t in cands:
        v = tv[_sid(t)]
        sim = sum(w * (d["mats"][m][rows] @ v[m]) for m, w in d["weights"].items())
        ranked.append((t in avoid, -float(sim.max()), t, sim))
    ranked.sort(key=lambda c: c[:3])
    # Each trial song gets its own anchor, at least 2 songs from another trial's anchor, so two trial songs never sit
    # back to back (found 23 Nov 2026 on the real Anime and Pop mixes, when two trials shared a nearest song).
    taken, placed = [], []
    for _used, _s, t, sim in ranked[:k]:
        order = [int(j) for j in np.argsort(-sim)]
        j = next((j for j in order if all(abs(have[j][0] - p) >= 2 for p in taken)),
                 next((j for j in order if have[j][0] not in taken), None))
        if j is None:
            continue
        taken.append(have[j][0])
        placed.append((have[j][0], t))
    for pos, t in sorted(placed, key=lambda c: -c[0]):                 # from the back, so earlier positions stay valid
        tracks.insert(pos + 1, t)
    return tracks, [t for _, t in placed]


def quality(tracks):
    """Average transition numbers for a list: similarity, tempo-compatible share, energy jump, same-artist pairs."""
    d = _load()
    ids = [_sid(t) for t in tracks]
    C, en = cost_matrix(ids)
    sims, tempo_ok, jumps, same = [], 0, [], 0
    for a, b in zip(range(len(ids) - 1), range(1, len(ids))):
        ia, ib = d["index"].get(ids[a]), d["index"].get(ids[b])
        if ia is not None and ib is not None:
            sims.append(sum(w * float(d["mats"][m][ia] @ d["mats"][m][ib]) for m, w in d["weights"].items()))
        tempo_ok += _tempo_d(d["aud"].get(ids[a], {}).get("bpm"), d["aud"].get(ids[b], {}).get("bpm")) <= 0.17
        jumps.append(abs(en[a] - en[b]))
        same += bool(_artist(d["meta"], ids[a]) and _artist(d["meta"], ids[a]) == _artist(d["meta"], ids[b]))
    n = max(1, len(ids) - 1)
    return dict(sim=float(np.mean(sims)) if sims else float("nan"), tempo=tempo_ok / n,
                jump=float(np.mean(jumps)), same_artist=same,
                cost=float(C[np.arange(len(ids) - 1), np.arange(1, len(ids))].sum() / n))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--mix", help="only this mix name")
    a = ap.parse_args()
    st = json.loads(STATE.read_text(encoding="utf-8"))
    print("%-28s %5s | %-30s | %-30s" % ("mix", "songs", "current order", "flow order"))
    print("%-28s %5s | %-30s | %-30s" % ("", "", "sim tempo jump same cost", "sim tempo jump same cost"))
    tot = {"cur": [], "new": []}
    for name, m in sorted(st.get("mixes", {}).items()):
        if a.mix and a.mix != name:
            continue
        tr = m.get("tracks") or []
        if len(tr) < 4:
            continue
        arc = "build" if name in ("Daily - Gym", "Daily - Hype") else None
        q0, q1 = quality(tr), quality(order(tr, arc))
        tot["cur"].append(q0["cost"]); tot["new"].append(q1["cost"])
        f = lambda q: "%.2f %3.0f%%  %.2f %2d  %.2f" % (q["sim"], q["tempo"] * 100, q["jump"], q["same_artist"], q["cost"])
        print("%-28s %5d | %-30s | %-30s" % (name, len(tr), f(q0), f(q1)))
    if tot["cur"]:
        print("average transition cost: %.2f -> %.2f" % (np.mean(tot["cur"]), np.mean(tot["new"])))


if __name__ == "__main__":
    main()
