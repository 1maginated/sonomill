r"""Songs that sound like a given song (roadmap step 1): nearest neighbours in embedding space.

Usage (system Python is enough; only numpy is needed):
  python -m sonomill.discovery.similar <song id or part of its title> [-n 20] [--model auto|clap_general|mert95m|blend]
                                 [--weight 0.5] [--no-bpm] [--playlist "Radio - name"]

  --model auto   blend of general CLAP and MERT when both cover the library, else whichever covers more
  --model lyrics songs whose WORDS are about the same things (lyrics-embed.py vectors; roadmap 16)
  --weight W     share of general CLAP in a blend (default 0.5)
  --no-bpm       turn off the tempo filter (on by default; keeps only songs whose tempo matches (same, double or half, within 12%) when enough do)
  --playlist X   also write D:\Music\library\X.m3u8 (the query song first, then the neighbours): a "Radio" list
Vectors come from D:\navidrome-ai\embed-cache (embed-songs.py fills them in); cosine similarity on centred vectors.
Reads only; the playlist file is the one thing it writes, and only when --playlist is given.
"""
import sonomill.discovery  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse, json, sys
from pathlib import Path
import numpy as np

CACHE = Path(str(_sp.AI / r"embed-cache"))
LIBROOT = Path(str(_sp.LIB))
LIBDIR = Path(str(_sp.MAIN_DIR))
META = Path(str(_sp.NAV / r"genre-meta.jsonl"))
RESULTS = Path(str(_sp.NAV / r"genre-results.jsonl"))
AUDIO = Path(str(_sp.NAV / r"genre-audio.jsonl"))
MODELS = ("clap_general", "mert95m")


def read_jsonl(p):
    out = {}
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            o = json.loads(line)
            out[o["id"]] = o
        except Exception:
            continue
    return out


def load_vecs(model):
    """Raw vectors {id: vector}: the full-library file if there is one, else the 120-song sample file."""
    for f in (CACHE / ("full-%s.npz" % model), CACHE / ("%s.npz" % model)):
        if f.exists():
            z = np.load(f, allow_pickle=False)
            return dict(zip(z["ids"].tolist(), list(z["vecs"])))
    return {}


def centred(d, ids):
    if not ids:                            # 23 Dec 2026: a new install has no vectors, and numpy fails on an empty table
        return np.zeros((0, 1), dtype=np.float32)
    X = np.array([d[i] for i in ids], dtype=np.float32)
    X = X - X.mean(0)
    return X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-9)


def build(models):
    """-> (ids, {model: normalised matrix}) over the songs that every requested model has."""
    raw = {m: load_vecs(m) for m in models}
    ids = sorted(set.intersection(*[set(r) for r in raw.values()])) if raw else []
    return ids, {m: centred(raw[m], ids) for m in models}


def tempo_ok(bq, bc):
    if not bq or not bc:
        return True
    r = bc / bq
    return any(abs(r - t) / t <= 0.12 for t in (1.0, 2.0, 0.5))


def top(q, ids, mats, weights, bpm, n, use_tempo):
    """Nearest neighbours of song id q -> [(id, score)]."""
    k = ids.index(q)
    s = sum(w * (mats[m] @ mats[m][k]) for m, w in weights.items())
    order = [j for j in np.argsort(-s) if j != k]
    if use_tempo:
        ok = [j for j in order if tempo_ok(bpm.get(q), bpm.get(ids[j]))]
        if len(ok) >= n:
            order = ok
    return [(ids[j], float(s[j])) for j in order[:n]]


def pick_models(choice, weight):
    cov = {m: len(load_vecs(m)) for m in MODELS}
    from sonomill.core import songkey   # 48a: the same songs embed-songs.py works on, every format
    total = len(songkey.songs_for_vectors(LIBDIR))
    note = "vectors: " + ", ".join("%s %d/%d" % (m, c, total) for m, c in cov.items())
    if choice == "blend" or (choice == "auto" and all(c >= 0.95 * total for c in cov.values())):
        return {"clap_general": weight, "mert95m": 1 - weight}, note
    if choice in MODELS or choice == "lyrics":
        return {choice: 1.0}, note
    best = max(cov, key=cov.get)
    return {best: 1.0}, note + " -> using %s only" % best


def resolve(query, meta, ids):
    if query in ids:
        return query
    hits = [i for i in ids if query.lower() in (meta.get(i, {}).get("title") or "").lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        sys.exit("no song with a vector matches %r (vectors cover %d songs so far; embed-songs.py is still filling in the rest)" % (query, len(ids)))
    print("several songs match; pass an id:")
    for i in hits[:10]:
        print("  %s  %s" % (i, meta[i].get("title")))
    sys.exit(2)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # titles contain Japanese, Cyrillic, etc.
    except Exception:
        pass
    ap = argparse.ArgumentParser(epilog="Song ids that start with '-' go after a double dash, options first:  similar.py -n 10 -- -aEiUnKseIw")
    ap.add_argument("query")
    ap.add_argument("-n", type=int, default=20)
    ap.add_argument("--model", default="auto", choices=("auto", "blend", "lyrics") + MODELS)
    ap.add_argument("--weight", type=float, default=0.5)
    ap.add_argument("--bpm", dest="bpm_on", action="store_true", default=True, help="tempo filter (on by default)")
    ap.add_argument("--no-bpm", dest="bpm_on", action="store_false", help="turn the tempo filter off")
    ap.add_argument("--playlist", default="")
    a = ap.parse_args()
    weights, note = pick_models(a.model, a.weight)
    print(note)
    ids, mats = build(list(weights))
    if not ids:
        sys.exit("no vectors yet; embed-songs.py has not produced any")
    meta, res, aud = read_jsonl(META), read_jsonl(RESULTS), read_jsonl(AUDIO)
    bpm = {i: float(o["bpm"]) for i, o in aud.items() if o.get("bpm")}
    q = resolve(a.query, meta, ids)
    t = lambda i: (meta.get(i, {}).get("title") or i)
    g = lambda i: ", ".join(res.get(i, {}).get("genres") or [])
    print("model: %s%s   query: %s [%s] %s BPM" % ("+".join("%s %.2f" % (m, w) for m, w in weights.items()),
          " + tempo filter" if a.bpm_on else "", t(q), g(q), "%.0f" % bpm[q] if q in bpm else "?"))
    nb = top(q, ids, mats, weights, bpm, a.n, a.bpm_on)
    for r, (i, s) in enumerate(nb, 1):
        print("%2d  %.3f  %s  %s  [%s]  %s" % (r, s, i, t(i), g(i), "%.0f" % bpm[i] if i in bpm else "?"))
    if a.playlist:
        pl = ["#EXTM3U", "#PLAYLIST:" + a.playlist, _sp.MAIN_PREFIX + "%s.mp3" % q] + [_sp.MAIN_PREFIX + "%s.mp3" % i for i, _ in nb]
        out = LIBROOT / (a.playlist + ".m3u8")
        out.write_text("\n".join(pl) + "\n", encoding="utf-8")
        print("wrote", out)


if __name__ == "__main__":
    main()
