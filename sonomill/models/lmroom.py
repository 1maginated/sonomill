r"""lmroom.py (23 Nov 2026): free RAM held by this server's own LM Studio models for a short job, then put them back as they were.
Why: Discovery's sound check (embed-songs.py --clips) needs 5 GiB free, but LM Studio keeps qwen3.6-35b-a3b (17 GB, loaded with mlock)
in RAM, so free RAM sat near 1 GiB and the sound check skipped every time (docs/designs/discovery-v2.md "As built").

  make_room(need_gb, by)  if free RAM is below need_gb, unload the server's own (Local) LM Studio models that are idle, have nothing
                          queued and were last used LAST_USE_MIN or more minutes ago; record how each was loaded. -> short note or None
  restore()               load every recorded model again with its identifier, context length, TTL, parallel slots and GPU setting,
                          unless something already loaded it (LM Studio also loads it by itself on the next API call). -> note
  python -m sonomill.models.lmroom status | free [GiB] | restore

Never touches a model on the laptop (LM Link: deviceIdentifier set) or a busy one. Writes only digest\lm-room.json and appends to
digest\lm-room.log. Never prints LM Studio's command lines (they carry its local API key)."""
import sonomill.models  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import datetime, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
from sonomill.core.durable import replace_retry  # noqa: E402

STATE = Path(str(_sp.NAV / "digest/lm-room.json"))
LOG = Path(str(_sp.NAV / "digest/lm-room.log"))
LAST_USE_MIN = 10            # a model used in the last 10 minutes may be mid-batch (covers-new at 02:13 asks it up to 10 times)
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _lms_exe():
    return shutil.which("lms") or str(Path.home() / ".lmstudio" / "bin" / "lms.exe")


def _lms(*args, timeout=120):
    p = subprocess.run([_lms_exe(), *args], capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
                       creationflags=NO_WINDOW)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def free_gb():
    import ctypes

    class MS(ctypes.Structure):
        _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                    ("tpf", ctypes.c_ulonglong), ("apf", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong),
                    ("ex", ctypes.c_ulonglong)]
    if os.name != "nt":   # 30 Nov 2026 (packaging): Linux/Docker
        from sonomill.ops import sysstat
        mm = sysstat.mem()
        return mm[1] / 2 ** 30 if mm else 0.0
    m = MS(); m.l = ctypes.sizeof(MS); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ap / 2 ** 30


def _say(msg):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (datetime.datetime.now().isoformat(timespec="seconds"), msg))
    except OSError:
        pass


def loaded():
    """LM Studio's loaded models (`lms ps --json`), or None when LM Studio cannot be read."""
    try:
        code, out = _lms("ps", "--json", timeout=60)
        rows = json.loads(out[out.index("["):]) if "[" in out else None
        return rows if code == 0 and isinstance(rows, list) else None
    except Exception:
        return None


def why_busy(m, now_ms):
    if m.get("deviceIdentifier"):
        return "on another device (LM Link)"
    if (m.get("status") or "").lower() != "idle" or int(m.get("queued") or 0) > 0:
        return "status %s, %s queued" % (m.get("status"), m.get("queued"))
    last = m.get("lastUsedTime")
    if isinstance(last, (int, float)) and now_ms - last < LAST_USE_MIN * 60_000:
        return "used %d min ago" % ((now_ms - last) // 60_000)
    return ""


def _gpu_off(path):
    """True when the running llama-server for this model file was started with 0 GPU layers. Reads the command line in memory only."""
    if not path:
        return False
    try:
        import psutil
        for p in psutil.process_iter(["name", "cmdline"]):
            if (p.info.get("name") or "").lower() != "llama-server.exe":
                continue
            cmd = p.info.get("cmdline") or []
            if not any(a.replace("\\", "/").endswith(path) for a in cmd if isinstance(a, str)):
                continue
            if "--n-gpu-layers" in cmd:
                return cmd[cmd.index("--n-gpu-layers") + 1] == "0"
    except Exception:
        pass
    return False


def _read_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _write_state(rows):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        replace_retry(tmp, STATE)
    elif STATE.exists():
        STATE.unlink()


def make_room(need_gb, by="?", wait_s=30):
    """Unload idle Local LM Studio models until free RAM reaches need_gb (biggest first). -> note string, or None when nothing was needed."""
    if free_gb() >= need_gb:
        return None
    rows = loaded()
    if rows is None:
        return "LM Studio not readable; nothing unloaded"
    now_ms = time.time() * 1000
    rows = sorted(rows, key=lambda m: -(m.get("sizeBytes") or 0))
    state, done, kept = _read_state(), [], []
    for m in rows:
        if free_gb() >= need_gb:
            break
        why = why_busy(m, now_ms)
        if why:
            kept.append("%s (%s)" % (m.get("identifier"), why)); continue
        rec = {"modelKey": m.get("modelKey") or m.get("identifier"), "identifier": m.get("identifier"),
               "contextLength": m.get("contextLength"), "ttlS": int((m.get("ttlMs") or 0) / 1000) or None,
               "parallel": m.get("parallel"), "gpuOff": _gpu_off(m.get("path") or ""), "sizeBytes": m.get("sizeBytes"),
               "by": by, "at": datetime.datetime.now().isoformat(timespec="seconds")}
        code, out = _lms("unload", m["identifier"], timeout=120)
        if code != 0:
            kept.append("%s (unload failed: %s)" % (m.get("identifier"), out.strip()[-120:])); continue
        state = [s for s in state if s.get("identifier") != rec["identifier"]] + [rec]
        _write_state(state)
        done.append(rec["identifier"])
        t0 = time.time()
        while free_gb() < need_gb and time.time() - t0 < wait_s:
            time.sleep(1)
    note = "unloaded %s, free RAM now %.1f GiB" % (", ".join(done), free_gb()) if done else "nothing unloaded"
    if kept:
        note += "; kept " + ", ".join(kept)
    _say("make_room(%s GiB) for %s: %s" % (need_gb, by, note))
    return note


def restore(margin_gb=0.5):
    """Load the recorded models again as they were. A model already loaded again (by a job's API call) is just dropped from the record.
    Needs the model's size plus margin_gb free (the 17 GB model ran with about 1 GiB free before, so a bigger margin would never reload)."""
    state = _read_state()
    if not state:
        return None
    rows = loaded() or []
    have = {m.get("identifier") for m in rows}
    left, notes = [], []
    for s in state:
        ident = s.get("identifier")
        if ident in have:
            notes.append("%s already loaded" % ident); continue
        need = (s.get("sizeBytes") or 0) / 2 ** 30 + margin_gb
        if free_gb() < need:
            left.append(s); notes.append("%s not reloaded: free RAM %.1f GiB < %.1f" % (ident, free_gb(), need)); continue
        args = ["load", s["modelKey"], "--identifier", ident, "-y"]
        if s.get("contextLength"):
            args += ["--context-length", str(s["contextLength"])]
        if s.get("ttlS"):
            args += ["--ttl", str(s["ttlS"])]
        if s.get("parallel"):
            args += ["--parallel", str(s["parallel"])]
        if s.get("gpuOff"):
            args += ["--gpu", "off"]
        try:
            code, out = _lms(*args, timeout=600)
        except subprocess.TimeoutExpired:
            code, out = 1, "timed out after 600 s"
        after = {m.get("identifier"): m for m in (loaded() or [])}
        m = after.get(ident)
        if code == 0 and m and not m.get("deviceIdentifier"):
            notes.append("%s reloaded (context %s)" % (ident, m.get("contextLength")))
        else:
            left.append(s)
            notes.append("%s reload failed: %s" % (ident, (re.sub(r"\s+", " ", out).strip()[-160:] if code else "not on this PC after load")))
    _write_state(left)
    note = "; ".join(notes)
    _say("restore: " + note)
    return note


if __name__ == "__main__":
    a = sys.argv[1] if len(sys.argv) > 1 else "status"
    if a == "free":
        print(make_room(float(sys.argv[2]) if len(sys.argv) > 2 else 6.0, by="cli") or "enough free RAM already")
    elif a == "restore":
        print(restore() or "nothing to restore")
    else:
        rows = loaded()
        print(json.dumps({"free_gb": round(free_gb(), 1), "recorded": _read_state(),
                          "loaded": None if rows is None else [{k: m.get(k) for k in ("identifier", "status", "contextLength", "deviceIdentifier")}
                                                               for m in rows]}, indent=1))
