r"""Step 1 of the AI roadmap: compare audio-embedding models on a sample of the library.

Picks a genre-spread sample of songs, computes an embedding per song with several models
(plus the existing librosa numbers as a baseline), then for a few query songs finds the
nearest neighbours under each model. Writes:
  <nav>/embed-compare/report.md        neighbours per model, timings, agreement between models
  <nav>/embed-compare/blind-key.tsv    answer key for the blind playlists
  <library>/Embed Check N.m3u8         one playlist per query song: the query first, then its
                                       neighbours from all models shuffled together (order hides
                                       which model chose which song)
Vectors are cached in <ai>/embed-cache so a re-run only computes what is missing; embed-songs.py and
embed-opening.py load this file for load_clip() and windows() and reuse its sample vectors.
Folders come from sonopaths (dashboard/config.json: nav, library, ai). Needs genre-tagger.py's
genre-results.jsonl, genre-meta.jsonl and genre-audio.jsonl, plus ffmpeg, torch and transformers
(the AI venv; CLAP and MERT download from Hugging Face the first time).
Never touches the MP3s, the verdicts or the scheduled jobs. Runs at below-normal priority.
Run with the AI venv:  <ai>/venv/Scripts/python.exe embed-compare.py   (Linux: <ai>/venv/bin/python)
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parent) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parent))
import sonopaths as _sp
import os
os.environ.setdefault("HF_HOME", str(_sp.AI / "hf"))
os.environ.setdefault("TEMP", str(_sp.AI / "tmp"))
os.environ.setdefault("TMP", str(_sp.AI / "tmp"))
import argparse, json, random, shutil, subprocess, sys, time, ctypes
from pathlib import Path
import numpy as np

LIB = _sp.LIB / "FULL PLAYLIST V2"       # the same song folder embed-songs.py reads, so cached vectors match
LIBROOT = _sp.LIB                        # playlists go here, so Navidrome picks them up
RESULTS = _sp.NAV / "genre-results.jsonl"
META = _sp.NAV / "genre-meta.jsonl"
AUDIO = _sp.NAV / "genre-audio.jsonl"
OUT = _sp.NAV / "embed-compare"
CACHE = _sp.AI / "embed-cache"
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"

MODELS = [
    ("librosa5", None),
    ("clap_general", "laion/clap-htsat-unfused"),
    ("clap_music", "laion/larger_clap_music"),
    ("mert95m", "m-a-p/MERT-v1-95M"),
]


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def lower_priority():
    if os.name != "nt":
        try:
            os.nice(10)
        except Exception:
            pass
        return
    try:
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def read_jsonl(p):
    out = {}
    if not Path(p).exists():
        return out
    for line in Path(p).read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            o = json.loads(line)
        except Exception:
            continue
        if isinstance(o, dict) and "id" in o:
            out[o["id"]] = o
    return out


def load_clip(path, sr, seg=45):
    """Middle `seg` seconds, mono float32 at `sr` (same window idea as genre-tagger.py)."""
    from mutagen.mp3 import MP3
    try:
        dur = float(MP3(str(path)).info.length)
    except Exception:
        dur = 120.0
    start = max(0.0, dur / 2 - seg / 2)
    cmd = [FFMPEG, "-v", "error", "-ss", "%.2f" % start, "-t", str(seg), "-i", str(path),
           "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, timeout=120).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def windows(y, sr, n, length_s):
    L = int(length_s * sr)
    if len(y) <= L:
        return [np.pad(y, (0, L - len(y)))]
    starts = np.linspace(0, len(y) - L, n).astype(int)
    return [y[s:s + L] for s in starts]


def pick_sample(n_songs, n_queries, seed):
    rng = random.Random(seed)
    res = read_jsonl(RESULTS)
    audio = read_jsonl(AUDIO)
    meta = read_jsonl(META)
    pool = {}
    for i, r in res.items():
        if not r.get("genres") or i not in meta or not (LIB / (i + ".mp3")).exists():
            continue
        if i in audio and not audio[i].get("ok", True):
            continue
        pool.setdefault(r["genres"][0], []).append(i)
    for g in pool:
        rng.shuffle(pool[g])
    genres = sorted(pool, key=lambda g: -len(pool[g]))
    picked, k = [], 0
    while len(picked) < n_songs and any(pool[g] for g in genres):
        g = genres[k % len(genres)]
        if pool[g]:
            picked.append(pool[g].pop())
        k += 1
    first_genre = {i: res[i]["genres"][0] for i in picked}
    queries, seen = [], set()
    for g in genres:
        for i in picked:
            if first_genre[i] == g and g not in seen:
                queries.append(i)
                seen.add(g)
                break
        if len(queries) >= n_queries:
            break
    return picked, queries, meta, res, audio


def title_of(meta, i):
    return (meta.get(i, {}).get("title") or i).replace("\t", " ")


def playlist_entry(i):
    """The song's path relative to the library root, with forward slashes (what the .m3u8 playlists hold)."""
    return Path(os.path.relpath(LIB / (i + ".mp3"), LIBROOT)).as_posix()


def embed_librosa(ids, audio):
    cols = ["rms_db", "centroid", "onset", "bass", "bpm"]
    X = np.array([[float(audio[i][c]) for c in cols] for i in ids], dtype=np.float64)
    X = (X - X.mean(0)) / (X.std(0) + 1e-9)
    return X


def embed_clap(ids, name, mid):
    import torch
    from transformers import ClapModel, ClapProcessor
    torch.set_num_threads(4)
    log("loading", mid)
    model = ClapModel.from_pretrained(mid).eval()
    proc = ClapProcessor.from_pretrained(mid)
    vecs, t0 = [], time.time()
    for n, i in enumerate(ids, 1):
        y = load_clip(LIB / (i + ".mp3"), 48000)
        ws = windows(y, 48000, 3, 10)
        try:
            inp = proc(audio=ws, sampling_rate=48000, return_tensors="pt")
        except TypeError:
            inp = proc(audios=ws, sampling_rate=48000, return_tensors="pt")
        with torch.no_grad():
            out = model.get_audio_features(**inp)
        if not torch.is_tensor(out):
            out = out.pooler_output
        vecs.append(out.mean(0).numpy())
        if n % 20 == 0:
            log(name, n, "/", len(ids), "%.2fs/song" % ((time.time() - t0) / n))
    return np.array(vecs), (time.time() - t0) / len(ids)


def embed_mert(ids, name, mid):
    import torch
    from transformers import AutoModel, Wav2Vec2FeatureExtractor
    torch.set_num_threads(4)
    log("loading", mid)
    model = AutoModel.from_pretrained(mid, trust_remote_code=True, output_hidden_states=True).eval()
    model.config.output_hidden_states = True
    proc = Wav2Vec2FeatureExtractor.from_pretrained(mid, trust_remote_code=True)
    hooked = []
    for layer in model.encoder.layers:
        layer.register_forward_hook(lambda m, a, o: hooked.append(o[0] if isinstance(o, tuple) else o))
    vecs, t0 = [], time.time()
    for n, i in enumerate(ids, 1):
        y = load_clip(LIB / (i + ".mp3"), 24000)
        ws = windows(y, 24000, 2, 15)
        per = []
        for w in ws:
            inp = proc(w, sampling_rate=24000, return_tensors="pt")
            with torch.no_grad():
                out = model(**inp, output_hidden_states=True, return_dict=True)
            if out.hidden_states is None:
                # transformers 5.x: the MERT remote code no longer returns hidden_states, so use the layer outputs captured by hooks
                hs_list = hooked[:]
                if not hs_list:
                    raise RuntimeError("MERT returned no hidden_states and no layer outputs were captured")
                hs = torch.stack([h.reshape(-1, h.shape[-1]) for h in hs_list])  # layers x time x 768
            else:
                hs = torch.stack(out.hidden_states).squeeze(1)  # layers x time x 768
            hooked.clear()
            per.append(hs.mean(dim=(0, 1)).numpy())
        vecs.append(np.mean(per, axis=0))
        if n % 20 == 0:
            log(name, n, "/", len(ids), "%.2fs/song" % ((time.time() - t0) / n))
    return np.array(vecs), (time.time() - t0) / len(ids)


def get_embeddings(name, mid, ids, audio):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (name + ".npz")
    if f.exists():
        d = np.load(f, allow_pickle=False)
        have = {i: v for i, v in zip(d["ids"].tolist(), d["vecs"])}
        if all(i in have for i in ids):
            log(name, "from cache")
            return np.array([have[i] for i in ids]), float(d["spp"])
    if name == "librosa5":
        X, spp = embed_librosa(ids, audio), 0.0
    elif name.startswith("clap"):
        X, spp = embed_clap(ids, name, mid)
    else:
        X, spp = embed_mert(ids, name, mid)
    np.savez(f, ids=np.array(ids), vecs=X, spp=spp)
    return X, spp


def norm(X):
    X = X - X.mean(0)  # centre so cosine reflects differences between songs, not the shared offset
    return X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-9)


def main():
    ap = argparse.ArgumentParser(description="Compare audio-embedding models on a sample of the library")
    ap.add_argument("--songs", type=int, default=120)
    ap.add_argument("--queries", type=int, default=8)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--only", default="", help="comma list of model names to run")
    ap.add_argument("--prefix", default="Embed Check", help="playlist name prefix")
    args = ap.parse_args()
    lower_priority()
    OUT.mkdir(parents=True, exist_ok=True)
    ids, queries, meta, res, audio = pick_sample(args.songs, args.queries, args.seed)
    # Freeze the sample: verdicts change between runs, so without this a re-run could pick other
    # songs and every cached vector would be recomputed. Delete sample.json to draw a new sample.
    CACHE.mkdir(parents=True, exist_ok=True)
    sj = CACHE / "sample.json"
    if sj.exists():
        d = json.loads(sj.read_text(encoding="utf-8"))
        ids, queries = d["ids"], d["queries"]
    else:
        sj.write_text(json.dumps({"ids": ids, "queries": queries}), encoding="utf-8")
    if not ids or not queries:
        sys.exit("no songs to compare: run genre-tagger.py first (it writes %s, %s and %s)" % (RESULTS.name, META.name, AUDIO.name))
    log("sample", len(ids), "songs,", len(queries), "queries")
    only = [s for s in args.only.split(",") if s]
    emb, spp, failed = {}, {}, {}
    for name, mid in MODELS:
        if only and name not in only:
            continue
        try:
            X, s = get_embeddings(name, mid, ids, audio)
            emb[name], spp[name] = norm(X), s
            log(name, "ok", X.shape, "%.2fs/song" % s)
        except Exception as e:
            failed[name] = "%s: %s" % (type(e).__name__, str(e)[:300])
            log(name, "FAILED", failed[name])
    if not emb:
        sys.exit("no model produced embeddings")
    idx = {i: k for k, i in enumerate(ids)}
    nbrs = {}  # (model, query) -> [(id, cos)]
    for name, E in emb.items():
        S = E @ E.T
        for q in queries:
            order = np.argsort(-S[idx[q]])
            nbrs[(name, q)] = [(ids[j], float(S[idx[q], j])) for j in order if ids[j] != q][:args.top]
    # report
    L = ["# Embedding model comparison", "",
         "Sample: %d songs spread across genres, %d query songs. Neighbours are the %d most similar songs in the sample." % (len(ids), len(queries), args.top), "",
         "| Model | Vector size | Seconds per song |", "| --- | --- | --- |"]
    for name, E in emb.items():
        L.append("| %s | %d | %.2f |" % (name, E.shape[1], spp[name]))
    for name, why in failed.items():
        L.append("| %s | failed | %s |" % (name, why.replace("|", "/")))
    L += ["", "## Agreement between models (average overlap of top-%d neighbours, 0 to 1)" % args.top, ""]
    names = list(emb)
    L += ["| | " + " | ".join(names) + " |", "| --- |" + " --- |" * len(names)]
    for a in names:
        row = []
        for b in names:
            ov = [len({x for x, _ in nbrs[(a, q)]} & {x for x, _ in nbrs[(b, q)]}) / args.top for q in queries]
            row.append("%.2f" % np.mean(ov))
        L.append("| %s | %s |" % (a, " | ".join(row)))
    L += ["", "## Neighbours per query", ""]
    for q in queries:
        L += ["### %s  [%s]" % (title_of(meta, q), ", ".join(res[q]["genres"])), ""]
        for name in names:
            L.append("**%s**" % name)
            for i, c in nbrs[(name, q)]:
                L.append("- %.2f  %s  [%s]" % (c, title_of(meta, i), ", ".join(res[i]["genres"])))
            L.append("")
    (OUT / "report.md").write_text("\n".join(L), encoding="utf-8")
    # blind playlists
    rng = random.Random(args.seed)
    key = ["playlist\tposition\tid\ttitle\tgenres\tchosen_by\tgood"]
    for n, q in enumerate(queries, 1):
        chosen = {}
        for name in names:
            for i, c in nbrs[(name, q)]:
                chosen.setdefault(i, []).append("%s:%.2f" % (name, c))
        order = list(chosen)
        rng.shuffle(order)
        pl = ["#EXTM3U", "#PLAYLIST:%s %d" % (args.prefix, n), playlist_entry(q)]
        key.append("%s %d\t1 (query)\t%s\t%s\t%s\t\t" % (args.prefix, n, q, title_of(meta, q), "/".join(res[q]["genres"])))
        for pos, i in enumerate(order, 2):
            pl.append(playlist_entry(i))
            key.append("%s %d\t%d\t%s\t%s\t%s\t%s\t" % (args.prefix, n, pos, i, title_of(meta, i), "/".join(res[i]["genres"]), " ".join(chosen[i])))
        (LIBROOT / ("%s %d.m3u8" % (args.prefix, n))).write_text("\n".join(pl) + "\n", encoding="utf-8")
    (OUT / "blind-key.tsv").write_text("\n".join(key) + "\n", encoding="utf-8")
    log("done. report:", OUT / "report.md")


if __name__ == "__main__":
    main()
