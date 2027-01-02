r"""Roadmap step 1, full-library pass: a "sounds like" vector for every song.

Computes general CLAP (laion/clap-htsat-unfused) and then MERT-95M for every MP3 in the library, with exactly
the clip and window settings embed-compare.py used on the 120-song sample, so those vectors are reused.
Vectors are cached in D:\navidrome-ai\embed-cache\full-<model>.npz (ids + raw vectors); a re-run only
computes songs that are missing, so new songs get a vector on the next pass.

Built to stay out of the way of the 8-minute pipeline (Qwen needs ~20 GB and Windows' commit limit is tight):
  * before loading anything it checks, cheaply, that no pipeline run is active, that there is enough free
    RAM and commit headroom, and that there is work to do; otherwise it exits quietly and the next
    scheduled start tries again;
  * while running it checks every few seconds and, if a pipeline run starts or memory gets tight, saves and
    EXITS (it does not just pause) so it holds no memory while the model loads;
  * runs at below-normal priority, never touches the MP3s, verdicts or the scheduled pipeline.
One instance at a time (embed-songs.lock holds the PID; a lock only counts while that process is alive).
Status: D:\navidrome-ai\embed-status.json, log: D:\navidrome-ai\embed-songs.log.
Run:  D:\navidrome-ai\venv\Scripts\python.exe -m sonomill.audio.embed_songs [--force] [--limit N] [--models clap_general,mert95m]
"""
import sonomill.audio  # noqa: F401,E402  (puts the app folder, where sonopaths.py lives, on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import os
os.environ.setdefault("HF_HOME", str(_sp.AI / r"hf"))
os.environ.setdefault("TEMP", str(_sp.AI / r"tmp"))
os.environ.setdefault("TMP", str(_sp.AI / r"tmp"))
import argparse, ctypes, json, shutil, sys, time
from pathlib import Path
import numpy as np
from sonomill.audio import kept
from sonomill.core.durable import replace_retry  # noqa: E402

LIB = Path(str(_sp.MAIN_DIR))
CACHE = Path(str(_sp.AI / r"embed-cache"))
LOG = Path(str(_sp.AI / r"embed-songs.log"))
LOCK = Path(str(_sp.AI / r"embed-songs.lock"))
STATUS = Path(str(_sp.AI / r"embed-status.json"))
FAILS = CACHE / "full-failures.json"
MODELS = {"clap_general": "laion/clap-htsat-unfused", "mert95m": "m-a-p/MERT-v1-95M"}
GIB = 1024 ** 3
FFMPEG_FALLBACK = (os.environ.get("LOCALAPPDATA", "") + r"\Microsoft\WinGet\Packages\yt-dlp.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
                   r"\ffmpeg-N-126374-g089a48eb36-win64-gpl\bin\ffmpeg.exe")


def log(*a):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    if sys.stdout:
        print(line, flush=True)


def lower_priority():
    if os.name != "nt":   # 30 Nov 2026 (packaging): nice on Linux/Docker
        try:
            os.nice(10)
        except Exception:
            pass
        return
    try:
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


class _MS(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]


def mem_gib():
    """(free physical RAM, free commit headroom) in GiB."""
    if os.name != "nt":   # 30 Nov 2026 (packaging): no page-file figure on Linux, so free RAM stands in for both
        from sonomill.ops import sysstat
        mm = sysstat.mem()
        free = mm[1] / GIB if mm else 0.0
        return free, free
    m = _MS()
    m.dwLength = ctypes.sizeof(_MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys / GIB, m.ullAvailPageFile / GIB


HEAVY = ("task-wrapper.ps1", "genre-tagger.py", "model-compare.py", "embed-compare.py",
         "sonomill.tags.genre_tagger", "sonomill.models.compare", "sonomill.audio.embed_compare")


def pipeline_busy():
    """True while the scheduled pipeline (or a manual genre/model/embedding job) is running."""
    import psutil
    me = os.getpid()
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        if p.info["pid"] == me:
            continue
        if (p.info.get("name") or "").lower() not in ("powershell.exe", "pwsh.exe", "python.exe", "pythonw.exe"):
            continue
        for a in (p.info.get("cmdline") or []):
            if a and any(h in a for h in HEAVY):
                return True
    return False


def lock_is_live():
    import psutil
    if not LOCK.exists():
        return False
    try:
        owner = int(LOCK.read_text().strip())
        if not psutil.pid_exists(owner):
            return False
        started = psutil.Process(owner).create_time()
        return started <= LOCK.stat().st_mtime + 5
    except Exception:
        return time.time() - LOCK.stat().st_mtime < 3600


def write_status(**kw):
    try:
        old = json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
    except Exception:
        old = {}
    old.update(kw)
    old["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        STATUS.write_text(json.dumps(old, indent=1), encoding="utf-8")
    except Exception:
        pass


def cache_file(m):
    return CACHE / ("full-%s.npz" % m)


def load_cache(m):
    f = cache_file(m)
    src = f if f.exists() else CACHE / ("%s.npz" % m)  # first time: seed from the 120-song sample (same processing)
    if not src.exists():
        return {}
    z = np.load(src, allow_pickle=False)
    return dict(zip(z["ids"].tolist(), list(z["vecs"])))


def save_cache(m, d):
    ids = sorted(d)
    tmp = CACHE / ("full-%s.tmp.npz" % m)
    np.savez(tmp, ids=np.array(ids), vecs=np.array([d[i] for i in ids]))
    replace_retry(tmp, cache_file(m))


def load_fails():
    try:
        return json.loads(FAILS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_compare():
    from sonomill.audio import embed_compare as ec
    ec.FFMPEG = shutil.which("ffmpeg") or FFMPEG_FALLBACK
    return ec


def make_clap(ec, mid, threads):
    import torch
    from transformers import ClapModel, ClapProcessor
    torch.set_num_threads(threads)
    model = kept.load(ClapModel, mid).eval()
    proc = kept.load(ClapProcessor, mid)

    def one(path):
        y = ec.load_clip(path, 48000)
        if len(y) < 48000:
            raise ValueError("clip too short (ffmpeg failed?)")
        ws = ec.windows(y, 48000, 3, 10)
        try:
            inp = proc(audio=ws, sampling_rate=48000, return_tensors="pt")
        except TypeError:
            inp = proc(audios=ws, sampling_rate=48000, return_tensors="pt")
        with torch.no_grad():
            out = model.get_audio_features(**inp)
        if not torch.is_tensor(out):
            out = out.pooler_output
        return out.mean(0).numpy()
    return one


def make_mert(ec, mid, threads):
    import torch
    from transformers import AutoModel, Wav2Vec2FeatureExtractor
    torch.set_num_threads(threads)
    model = kept.load(AutoModel, mid, trust_remote_code=True, output_hidden_states=True).eval()
    model.config.output_hidden_states = True
    proc = kept.load(Wav2Vec2FeatureExtractor, mid, trust_remote_code=True)
    hooked = []
    for layer in model.encoder.layers:
        layer.register_forward_hook(lambda m, a, o: hooked.append(o[0] if isinstance(o, tuple) else o))

    def one(path):
        y = ec.load_clip(path, 24000)
        if len(y) < 24000:
            raise ValueError("clip too short (ffmpeg failed?)")
        per = []
        for w in ec.windows(y, 24000, 2, 15):
            inp = proc(w, sampling_rate=24000, return_tensors="pt")
            with torch.no_grad():
                out = model(**inp, output_hidden_states=True, return_dict=True)
            if out.hidden_states is None:  # transformers 5.x: use the layer outputs captured by the hooks
                if not hooked:
                    raise RuntimeError("MERT returned no hidden_states and no layer outputs were captured")
                hs = torch.stack([h.reshape(-1, h.shape[-1]) for h in hooked[:]])
            else:
                hs = torch.stack(out.hidden_states).squeeze(1)
            hooked.clear()
            per.append(hs.mean(dim=(0, 1)).numpy())
        return np.mean(per, axis=0)
    return one


def clips_main(args):
    """23 Nov 2026 (Discovery v2 Step 2, docs/designs/discovery-v2.md): fingerprint short preview clips with the same models and
    clip/window settings as library songs, for discovery.py's sound check. Reads a JSON list of audio files (--clips) and writes
    one npz (--out): ids (file stems) plus one array per model, NaN rows for clips that failed. Touches no cache, lock, status
    file or library file. Exit 3 when the pipeline is busy or memory is short: discovery.py then keeps its Mix ranking."""
    if not args.force:
        free, commit = mem_gib()
        if pipeline_busy():
            print("CLIPS_SKIP pipeline run active")
            return 3
        if free < args.min_free_gb or commit < args.min_commit_gb:
            print("CLIPS_SKIP memory short: free RAM %.1f GiB, commit headroom %.1f GiB" % (free, commit))
            return 3
    paths = [Path(p) for p in json.loads(Path(args.clips).read_text(encoding="utf-8"))]
    ec = load_compare()
    out = {"ids": np.array([p.stem for p in paths])}
    for m in args.models.split(","):
        one = make_clap(ec, MODELS[m], args.threads) if m.startswith("clap") else make_mert(ec, MODELS[m], args.threads)
        vecs = []
        for p in paths:
            try:
                vecs.append(np.asarray(one(p), dtype=np.float32))
            except Exception as e:
                vecs.append(None)
                log("clip failed", m, p.name, "%s: %s" % (type(e).__name__, str(e)[:120]))
        dim = next((v.shape[0] for v in vecs if v is not None), 1)
        out[m] = np.array([v if v is not None else np.full(dim, np.nan, np.float32) for v in vecs], dtype=np.float32)
        del one
        import gc
        gc.collect()
    tmp = Path(str(args.out) + ".tmp.npz")
    np.savez(tmp, **out)
    replace_retry(tmp, args.out)
    print("CLIPS_OK %d clips, models %s" % (len(paths), args.models))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", help="JSON list of audio files to fingerprint (Discovery previews); writes --out and exits")
    ap.add_argument("--out", help="npz written by --clips")
    ap.add_argument("--models", default="clap_general,mert95m")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many new songs (testing)")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--force", action="store_true", help="ignore the pipeline-busy and memory checks (testing only)")
    ap.add_argument("--min-free-gb", type=float, default=5.0, help="free RAM needed to start")
    ap.add_argument("--min-commit-gb", type=float, default=6.0, help="free commit headroom needed to start")
    ap.add_argument("--retry-failed", action="store_true")
    args = ap.parse_args()
    lower_priority()
    if args.clips:
        if not args.out:
            ap.error("--clips needs --out")
        return clips_main(args)
    if LOG.exists() and LOG.stat().st_size > 1_000_000:
        os.replace(LOG, str(LOG) + ".old")
    CACHE.mkdir(parents=True, exist_ok=True)

    # 21 Nov 2026 (multi-user): songs only other listeners hold live in library\_store; vectors are song-level and shared.
    # While _store does not exist this is exactly the old FULL PLAYLIST V2 list.
    # 18 Dec 2026 (roadmap 48a): every audio format, Sonomill's own songs first (main playlist, _store, Sources), then
    # the rest of the library, so mixes and similar songs reach a collection someone brought along. Vectors are read
    # from the audio only; no music file is written. MP3s keep the key they had (songkey.py).
    from sonomill.core import songkey
    where = songkey.songs_for_vectors(LIB)
    ids = list(where)   # in songkey.songs_for_vectors order: Sonomill's own songs are done first
    fails = {} if args.retry_failed else load_fails()
    caches = {m: load_cache(m) for m in args.models.split(",")}
    todo = {m: [i for i in ids if i not in caches[m] and i not in fails.get(m, {})] for m in caches}
    left = sum(len(v) for v in todo.values())
    if not left:
        write_status(state="complete", total=len(ids), remaining=0, **{m: len(caches[m]) for m in caches})
        return 0
    if lock_is_live():
        return 0
    if not args.force:
        free, commit = mem_gib()
        reason = None
        if pipeline_busy():
            reason = "pipeline run active"
        elif free < args.min_free_gb:
            reason = "free RAM %.1f GiB < %.1f" % (free, args.min_free_gb)
        elif commit < args.min_commit_gb:
            reason = "commit headroom %.1f GiB < %.1f" % (commit, args.min_commit_gb)
        if reason:
            write_status(state="waiting: " + reason, total=len(ids), remaining=left)
            return 0

    LOCK.write_text(str(os.getpid()))
    try:
        ec = load_compare()
        started = 0
        last_check = 0.0
        for m, mid in MODELS.items():
            if m not in todo or not todo[m]:
                continue
            log("start", m, "-", len(todo[m]), "songs to do,", len(caches[m]), "cached")
            write_status(state="running " + m, total=len(ids), remaining=left)
            one = make_clap(ec, mid, args.threads) if m.startswith("clap") else make_mert(ec, mid, args.threads)
            d, new_fails, t0, n = caches[m], fails.setdefault(m, {}), time.time(), 0
            stop = None
            for i in todo[m]:
                now = time.time()
                if not args.force and now - last_check >= 2.5:
                    last_check = now
                    free, commit = mem_gib()
                    if pipeline_busy():
                        stop = "pipeline run started"
                    elif free < 1.0 or commit < 1.0:
                        stop = "memory tight (free %.1f, commit %.1f GiB)" % (free, commit)
                if stop:
                    break
                try:
                    d[i] = one(where.get(i, LIB / (i + ".mp3")))
                except Exception as e:
                    new_fails[i] = "%s: %s" % (type(e).__name__, str(e)[:200])
                    log("FAILED", m, i, new_fails[i])
                n += 1
                started += 1
                if n % 25 == 0:
                    save_cache(m, d)
                    FAILS.write_text(json.dumps(fails), encoding="utf-8")
                    write_status(state="running " + m, **{m: len(d)}, total=len(ids))
                if n % 100 == 0:
                    rate = (time.time() - t0) / n
                    log(m, len(d), "/", len(ids), "%.2fs/song, about %.0f min left" % (rate, (len(todo[m]) - n) * rate / 60))
                if args.limit and started >= args.limit:
                    stop = "limit reached"
                    break
            save_cache(m, d)
            FAILS.write_text(json.dumps(fails), encoding="utf-8")
            write_status(**{m: len(d)}, total=len(ids))
            if stop:
                log("stopped:", stop, "-", m, len(d), "/", len(ids), "cached")
                write_status(state="stopped: " + stop)
                return 0
            log("finished", m, len(d), "/", len(ids))
        write_status(state="complete", total=len(ids))
        log("all models complete")
    finally:
        try:
            LOCK.unlink()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
