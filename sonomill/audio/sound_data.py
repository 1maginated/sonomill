r"""sonomill/audio/sound_data.py (24 Dec 2026, roadmap 85): sound data for every install, with no graphics card and no PyTorch.

A sound vector for each song is what "songs that sound alike" needs: the Radio mix, the brain's lists, "New in your rotation",
Sonomill's picks in Instant Mix, activity tags that find more songs, Discovery's sound check. Until now only
embed_songs.py made them, in a Python of its own with torch and transformers (5.9 GB on Linux).

This does the same work with the audio half of the same model, general CLAP (laion/clap-htsat-unfused, Apache-2.0), as an ONNX
file (118 MB, downloaded once) that onnxruntime runs in Sonomill's own Python. The clip, the windows and the averaging are
embed_songs.py's, so the vectors belong together: they go into the same file (<ai>\embed-cache\full-clap_general.npz), and an
install that has both programs can use either. The second model embed_songs.py knows, MERT, is left out: it may not be used
commercially and has no ONNX file. discovery/similar.py uses whatever there is.

Off until "Sound data" is switched on in Settings > AI models (config.json "extras": {"sound_data": true}). The scheduler then
runs it every hour for a while, at low priority, until every song has a vector; after that only new songs are left. It only
reads music files.

    python -m sonomill.audio.sound_data                 one round (--budget seconds, --limit songs)
    python -m sonomill.audio.sound_data status
    python -m sonomill.audio.sound_data compare [N]     make N songs that already have a vector again and compare (writes nothing)
"""
import sonomill.audio  # noqa: F401,E402  (puts the app folder, where sonopaths.py lives, on the import path)
import argparse, hashlib, json, os, sys, time, urllib.request
from pathlib import Path

import numpy as np

from sonomill.audio import embed_songs as es
from sonomill.core.durable import replace_retry

EXTRA = "sound_data"
MODEL = "clap_general"
FILE = "clap-htsat-unfused-audio.onnx"
SIZE = 117528416
SHA256 = "a1c2b43c44f71e0fa841a4b86700886c199bf87699ea45632c4d831bc6c88957"
_REPO = "https://huggingface.co/Xenova/clap-htsat-unfused/resolve/%s/onnx/audio_model.onnx"
URLS = (_REPO % "ece9ad58c2579cd04b78409dbf3a2d2e75f1fb37", _REPO % "main")     # the checksum decides, not the address
ENV_MODEL = "SONOMILL_CLAP_MODEL"       # a copy of the file, for a computer without internet
RATE, HOP, FFT, MELS, FMIN, FMAX = 48000, 480, 1024, 64, 50, 14000
MIN_FREE_GB = 1.5                       # a song needs about 0.7 GB while it is being worked on


class NotReady(Exception):
    """Something is missing (the model, onnxruntime, ffmpeg); the text says what, in plain words."""


# ------------------------------------------------------------------------------------------------ the model file
def model_path():
    return Path(es._sp.AI) / "models" / FILE


def _checksum(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def get_model(log=print):
    """The model file, downloaded and checked once. A file with the right size was checked when it was saved."""
    own = os.environ.get(ENV_MODEL)
    if own:
        if not Path(own).is_file():
            raise NotReady("%s names a file that isn't there" % ENV_MODEL)
        return Path(own)
    target = model_path()
    if target.is_file() and target.stat().st_size == SIZE:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    part, why = target.with_suffix(".part"), ""
    for url in URLS:
        try:
            log("downloading the sound model (118 MB)")
            rq = urllib.request.Request(url, headers={"User-Agent": "Sonomill"})
            with urllib.request.urlopen(rq, timeout=60) as r, open(part, "wb") as f:
                for block in iter(lambda: r.read(1 << 20), b""):
                    f.write(block)
                    if f.tell() > SIZE:
                        break
            if _checksum(part) == SHA256:
                replace_retry(part, target)
                return target
            why = "the file that came isn't the one expected"
        except OSError as e:
            why = "%s: %s" % (type(e).__name__, str(e)[:120])
    part.unlink(missing_ok=True)
    raise NotReady("the sound model could not be downloaded (%s)" % why)


# ------------------------------------------------------------------------------------------------ sound -> model input
def _mel_filters():
    """64 triangles between 50 and 14,000 Hz on the Slaney mel scale, each with the same area (what the model was trained on)."""
    step, knee = 200.0 / 3, 1000.0
    to_mel = lambda f: np.where(f < knee, f / step, knee / step + np.log(np.maximum(f, 1e-9) / knee) * 27.0 / np.log(6.4))
    to_hz = lambda m: np.where(m < knee / step, m * step, knee * np.exp((m - knee / step) * np.log(6.4) / 27.0))
    edges = to_hz(np.linspace(to_mel(np.float64(FMIN)), to_mel(np.float64(FMAX)), MELS + 2))
    bins = np.linspace(0, RATE / 2, FFT // 2 + 1)
    up = (bins[:, None] - edges[:-2]) / (edges[1:-1] - edges[:-2])
    down = (edges[2:] - bins[:, None]) / (edges[2:] - edges[1:-1])
    return np.maximum(0, np.minimum(up, down)) * (2.0 / (edges[2:] - edges[:-2]))


_FILTERS = None


def features(y):
    """10 s of mono sound at 48 kHz -> the (1001, 64) picture of it the model reads: mel bands in decibels."""
    global _FILTERS
    if _FILTERS is None:
        _FILTERS = _mel_filters()
    y = np.pad(np.asarray(y, dtype=np.float64), FFT // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(y, FFT)[::HOP]
    window = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(FFT) / FFT)
    power = np.abs(np.fft.rfft(frames * window, axis=1)) ** 2
    return (10.0 * np.log10(np.maximum(1e-10, power @ _FILTERS))).astype(np.float32)


# ------------------------------------------------------------------------------------------------ one song
def threads():
    """Half the processor's cores, so the server stays quick for everybody else."""
    return max(1, (os.cpu_count() or 2) // 2)


def make(path=None, n_threads=None):
    """-> one(song path): its raw vector, exactly the way embed_songs.make_clap() works it out."""
    try:
        import onnxruntime as ort
    except Exception as e:                      # not installed, or on Windows without Microsoft's Visual C++ runtime
        raise NotReady("onnxruntime doesn't start here (%s). Run: pip install -r requirements.txt; on Windows also install "
                       "Microsoft's Visual C++ Redistributable" % str(e)[:120])
    ec = es.load_compare()
    opt = ort.SessionOptions()
    opt.intra_op_num_threads, opt.inter_op_num_threads = n_threads or threads(), 1
    try:
        net = ort.InferenceSession(str(path or get_model()), opt, providers=["CPUExecutionProvider"])
    except NotReady:
        raise
    except Exception as e:
        raise NotReady("the sound model doesn't open (%s)" % str(e)[:160])
    name = net.get_inputs()[0].name

    def one(song):
        y = ec.load_clip(song, RATE)
        if len(y) < RATE:
            raise ValueError("clip too short (ffmpeg failed?)")
        got = [net.run(None, {name: features(w)[None, None]})[0] for w in ec.windows(y, RATE, 3, 10)]
        v = np.concatenate(got).astype(np.float32)                                      # one by one keeps memory low
        return (v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)).mean(0)
    return one


# ------------------------------------------------------------------------------------------------ the job
def _songs():
    from sonomill.core import songkey
    return songkey.songs_for_vectors(es.LIB)


def run(budget=900, limit=0, log=es.log, maker=make, force=False):
    """One round. -> {"state", "total", "have", "made", "failed"}; the same words go to embed-status.json for the page."""
    t0 = time.time()
    es.CACHE.mkdir(parents=True, exist_ok=True)

    def done(state, **kw):
        out = dict({"state": state, "total": len(where), "have": sum(k in have for k in where), "made": made,
                    "failed": sum(k in bad for k in where)}, **kw)
        es.write_status(sound_data=out)
        return out
    where, have, fails = _songs(), es.load_cache(MODEL), es.load_fails()
    bad, made = fails.setdefault(MODEL, {}), 0
    todo = [k for k in where if k not in have and k not in bad]
    if not todo:
        return done("complete")
    if es.lock_is_live():
        return done("another program is making sound data now")
    if not force:
        free, _ = es.mem_gib()
        if es.pipeline_busy():
            return done("waiting: another heavy job is running")
        if free < MIN_FREE_GB:
            return done("waiting: only %.1f GB of memory is free" % free)
    es.LOCK.write_text(str(os.getpid()))
    try:
        done("getting ready")
        try:
            one = maker()
        except NotReady as e:
            log("sound data:", e)
            return done("not possible yet: %s" % e, problem=True)
        done("working")
        state = "complete"
        for n, k in enumerate(todo, 1):
            try:
                have[k] = np.asarray(one(where[k]), dtype=np.float32)
                made += 1
            except Exception as e:
                bad[k] = "%s: %s" % (type(e).__name__, str(e)[:200])
                log("FAILED", MODEL, k, bad[k])
            last = n == len(todo)
            if not last and (time.time() - t0 > budget or (limit and n >= limit)):
                state = "more next time"
            elif not last and not force and n % 10 == 0 and es.pipeline_busy():
                state = "waiting: another heavy job is running"
            elif not last:
                if n % 25 == 0:
                    es.save_cache(MODEL, have)
                    done("working")
                continue
            break
        es.save_cache(MODEL, have)
        es.FAILS.write_text(json.dumps(fails), encoding="utf-8")
        log("sound data: %d songs in %.0f s, %d of %d have it" % (made, time.time() - t0, len(have), len(where)))
        return done(state, per_song=round((time.time() - t0) / max(1, made), 2))
    finally:
        es.LOCK.unlink(missing_ok=True)


def status():
    """{"on", "model", "songs", ...} for Settings > AI models. Reads small files only, no music folder."""
    from sonomill.ops import scheduler
    try:
        last = json.loads(es.STATUS.read_text(encoding="utf-8")).get("sound_data") or {}
    except (OSError, ValueError, AttributeError):
        last = {}
    have = 0
    try:
        with np.load(es.cache_file(MODEL), allow_pickle=False) as z:
            have = len(z["ids"])
    except (OSError, ValueError, KeyError):
        pass
    return {"on": scheduler.extra_on(EXTRA), "model": model_path().is_file(), "have": have, "last": last}


def switch(on):
    """Settings > AI models: on or off. Kept in config.json "extras", with a copy of the old file. Nothing made is deleted."""
    from sonomill.core.config_lock import lock_config, read_text_retry
    from sonomill.ops import scheduler
    p = Path(es._sp.CONFIG_FILE)
    with lock_config(p):
        raw = json.loads(read_text_retry(p)) if p.exists() else {}
        raw["extras"] = dict(raw["extras"] if isinstance(raw.get("extras"), dict) else {}, **{EXTRA: bool(on)})
        if p.exists():
            p.with_name(p.name + ".bak-sounddata-" + time.strftime("%Y%m%d-%H%M%S")).write_bytes(p.read_bytes())
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, p)
    if on:
        scheduler.request_run("sound-data")


def clips(listf, out, maker=make):
    """Vectors of Discovery's short previews (the same as embed_songs.py --clips): {ids, clap_general}, NaN for one that failed."""
    paths = [Path(p) for p in json.loads(Path(listf).read_text(encoding="utf-8"))]
    one, vecs = maker(), []
    for p in paths:
        try:
            vecs.append(np.asarray(one(p), dtype=np.float32))
        except Exception as e:
            vecs.append(None)
            print("clip failed %s (%s: %s)" % (p.name, type(e).__name__, str(e)[:120]))
    dim = next((len(v) for v in vecs if v is not None), 1)
    tmp = Path(str(out) + ".tmp.npz")
    np.savez(tmp, ids=np.array([p.stem for p in paths]),
             **{MODEL: np.array([v if v is not None else np.full(dim, np.nan, np.float32) for v in vecs], dtype=np.float32)})
    replace_retry(tmp, out)
    print("CLIPS_OK %d clips" % len(paths))


def compare(n=20, maker=make, log=print):
    """Make the vectors of n songs that already have one again, and say how alike the two are. Writes nothing."""
    where, have = _songs(), es.load_cache(MODEL)
    ids = [k for k in where if k in have]
    ids = ids[::max(1, len(ids) // n)][:n]
    if not ids:
        log("no song has a vector yet, so there is nothing to compare with")
        return None
    one, sims, t0 = maker(), [], time.time()
    for k in ids:
        a, b = np.asarray(one(where[k])), np.asarray(have[k])
        sims.append(float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12)))
        log("%.4f  %s" % (sims[-1], k))
    log("%d songs, %.1f s each: alike %.4f on average, %.4f at worst (1 = the same)" % (
        len(ids), (time.time() - t0) / len(ids), float(np.mean(sims)), min(sims)))
    return sims


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", nargs="?", choices=("run", "status", "compare", "clips"), default="run")
    ap.add_argument("n", nargs="?", type=int, default=20)
    ap.add_argument("--budget", type=int, default=900, help="seconds")
    ap.add_argument("--limit", type=int, default=0, help="most songs")
    ap.add_argument("--force", action="store_true", help="don't wait for other jobs or free memory")
    ap.add_argument("--clips", help="clips: a JSON list of sound files (Discovery's previews)")
    ap.add_argument("--out", help="clips: the npz to write")
    a = ap.parse_args(argv)
    if a.cmd == "clips" and not (a.clips and a.out):
        ap.error("clips needs --clips and --out")
    if a.cmd == "status":
        print(json.dumps(status(), indent=1))
        return 0
    es.lower_priority()
    try:
        if a.cmd == "compare":
            compare(a.n)
        elif a.cmd == "clips":
            clips(a.clips, a.out)
        else:
            print(json.dumps(run(a.budget, a.limit, force=a.force)))
    except NotReady as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
