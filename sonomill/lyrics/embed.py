r"""sonomill/lyrics/embed.py, was lyrics-embed.py - a "what the words are about" vector for every song with lyrics (extra "lyrics_similarity", off by default).

Roadmap 16 (9 Dec 2026). Lyrics from any source (LRCLIB, lyrics.ovh, a person, or lyrics-transcribe.py) are stripped of
timestamps, tags and our "transcribed by AI" note, then embedded with Qwen3-Embedding-0.6B (Apache-2.0, multilingual):
through LM Studio's /v1/embeddings when the model is loaded there, else with sentence-transformers on the CPU (the model
downloads on the first run with the switch on).

Saved as <ai>/embed-cache/full-lyrics.npz (ids, vecs, hashes): the same layout as the CLAP and MERT vectors, so similar.py
(--model lyrics) and recommend.py read it the same way. Only songs whose words changed are embedded again; songs that lost
their lyrics are dropped. Reads only; writes nothing but the cache file.

  python -m sonomill.lyrics.embed            update the cache (a few minutes the first time, seconds after)
  python -m sonomill.lyrics.embed --force    run even when the switch is off (for a test)
  python -m sonomill.lyrics.embed --budget 600   stop starting new songs after 10 minutes (default 780 s; 0 = no limit)
Exit 0 = fine (including "switched off" and "no embedding model reachable").
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import sonomill.lyrics  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths  # noqa: E402
from sonomill.lyrics import marks as lyrics_marks  # noqa: E402
from sonomill.lyrics import settings as lyrics_settings  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

CACHE = Path(sonopaths.AI) / "embed-cache" / "full-lyrics.npz"
AUDIO_EXTS = (".mp3", ".m4a", ".flac", ".opus", ".ogg", ".wav")
MIN_WORDS = 20
MAX_CHARS = 4000          # the first ~4000 characters say what a song is about; keeps requests small
HF_MODEL = "Qwen/Qwen3-Embedding-0.6B"
BATCH = 32
BUDGET = 780              # seconds a night by default: inside the digest's 900 s limit for this step, with time to load the model
SAVE_EVERY = 120          # seconds between saves while it works, so a stopped run keeps what it finished


def collect(music):
    """{song id (file stem): its lyrics as plain lines} for every song with at least MIN_WORDS words."""
    out = {}
    for dp, _d, fs in os.walk(music):
        for name in fs:
            f = Path(dp) / name
            if f.suffix.lower() not in AUDIO_EXTS:
                continue
            for side in lyrics_marks.sidecars(f):
                try:
                    lines = lyrics_marks.words_only(side.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    continue
                text = "\n".join(lines)
                if len(text.split()) >= MIN_WORDS:
                    out[f.stem] = text[:MAX_CHARS]
                    break
    return out


def _hash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def _save(cache, model, keep):
    ids = sorted(keep)
    Path(cache).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(cache) + ".tmp.npz")
    np.savez(tmp, model=np.array(model), ids=np.array(ids), hashes=np.array([keep[i][0] for i in ids]),
             vecs=np.array([keep[i][1] for i in ids], dtype=np.float32) if ids else np.zeros((0, 0), dtype=np.float32))
    replace_retry(tmp, cache)
    return len(ids)


def update(music, cache, embed, model="", budget=0, save_every=SAVE_EVERY, clock=time.monotonic):
    """Bring the cache in line with the lyrics on disk. -> (songs with vectors, newly embedded, songs left for the next run).
    model names what made the vectors; when it differs from the cache's, every song is embedded again, because
    vectors from two models cannot be compared.
    budget (seconds, 0 = none): no new batch starts after it, and what is done is saved; the rest waits for the next run.
    17 Dec 2026: the nightly digest stopped this step at its 900 s limit on 16 Dec, and since the cache was written
    only at the very end, every song embedded that night was lost. Progress is now saved every save_every seconds too."""
    t0 = clock()
    texts = collect(music)
    old = {}
    try:
        with np.load(cache, allow_pickle=False) as z:      # closed before the replace below (Windows locks open files)
            same = str(z["model"]) == model if "model" in z.files else not model
            if "hashes" in z.files and same:
                old = {i: (h, v) for i, h, v in zip(z["ids"].tolist(), z["hashes"].tolist(), list(z["vecs"]))}
    except (OSError, ValueError):
        pass
    keep, todo = {}, []
    for sid, text in texts.items():
        h = _hash(text)
        if sid in old and old[sid][0] == h:
            keep[sid] = (h, old[sid][1])
        else:
            todo.append((sid, h, text))
            if sid in old:
                keep[sid] = old[sid]            # the old vector stays until the new one is made; its old hash marks it as due
    done = 0
    last_save = clock()
    for k in range(0, len(todo), BATCH):
        if budget and clock() - t0 > budget:
            break
        chunk = todo[k:k + BATCH]
        vecs = np.asarray(embed([t for _s, _h, t in chunk]), dtype=np.float32)
        for (sid, h, _t), v in zip(chunk, vecs):
            keep[sid] = (h, v)
        done += len(chunk)
        if save_every and clock() - last_save > save_every:
            _save(cache, model, keep)
            last_save = clock()
    n = _save(cache, model, keep)
    return n, done, len(todo) - done


# ------------------------------------------------------------------------------------------------ embedding backends
def lmstudio_embedder(model, base=None):
    """A function [texts] -> array through an OpenAI-style /v1/embeddings, or None when that model is not served there."""
    base = base or sonopaths.LLM_BASE
    if not base:
        return None

    def call(texts):
        req = urllib.request.Request(base + "/embeddings", data=json.dumps({"model": model, "input": list(texts)}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read().decode("utf-8"))["data"]
        return np.array([d["embedding"] for d in sorted(data, key=lambda d: d.get("index", 0))], dtype=np.float32)
    try:
        call(["test"])
        return call
    except Exception:
        return None


def local_embedder():
    """sentence-transformers on the CPU, or None when it is not installed."""
    try:
        os.environ.setdefault("HF_HOME", str(Path(sonopaths.AI) / "hf"))
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return None
    model = SentenceTransformer(HF_MODEL, device="cpu")
    return lambda texts: model.encode(list(texts), normalize_embeddings=True, batch_size=8)


def main(argv=None, embed=None, settings=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--music-dir", default=str(sonopaths.LIB))
    p.add_argument("--cache", default=str(CACHE))
    p.add_argument("--force", action="store_true")
    p.add_argument("--budget", type=int, default=BUDGET,
                   help="start no new batch after this many seconds; the rest waits for the next run (0 = no limit)")
    a = p.parse_args(argv)
    settings = settings or lyrics_settings.load()
    if not (a.force or settings.get("similarity_on")):
        print("lyrics similarity is switched off (Admin > Settings > Lyrics); nothing to do")
        return 0
    name = settings.get("embed_model") or lyrics_settings.DEFAULTS["embed_model"]
    model = ""
    if embed is None:
        embed, model = lmstudio_embedder(name), "lmstudio:" + name
        if embed is None:
            embed, model = local_embedder(), "local:" + HF_MODEL
        if embed is None:
            print("no embedding model: load %s in LM Studio or pip install sentence-transformers; nothing to do"
                  % (settings.get("embed_model") or lyrics_settings.DEFAULTS["embed_model"]))
            return 0
    n, new, left = update(Path(a.music_dir), Path(a.cache), embed, model, budget=max(0, a.budget))
    print("lyrics vectors: %d songs (%d embedded this run) -> %s" % (n, new, a.cache))
    if left:
        print("time budget reached; %d song(s) wait for the next run" % left)
    return 0


if __name__ == "__main__":
    sys.exit(main())
