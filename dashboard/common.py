"""Shared helpers for dashboard panels. Read-only: panels must never write to the project."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[1]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[1]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os, socket, subprocess, time
from pathlib import Path

def _load_config():
    """Optional dashboard\\config.json overrides the default locations, e.g.
    {"nav": "E:\\\\navidrome", "music": "E:\\\\Music", "covers": "E:\\\\Music\\\\covers", "library": "E:\\\\Music\\\\library"}
    Missing file, bad JSON or missing keys fall back to the defaults below."""
    d = {"nav": str(_sp.NAV), "music": str(_sp.MUSIC)}
    try:
        with open(Path(__file__).resolve().parent / "config.json", encoding="utf-8-sig") as f:
            u = json.load(f)
        for k in ("nav", "music", "covers", "library"):
            if isinstance(u.get(k), str) and u[k].strip():
                d[k] = u[k].strip()
    except Exception:
        pass
    d.setdefault("covers", os.path.join(d["music"], "covers"))
    d.setdefault("library", os.path.join(d["music"], "library"))
    return d


CFG = _load_config()
NAV = Path(CFG["nav"])
MUSIC = Path(CFG["music"])
COVERS = Path(CFG["covers"])
LIB = Path(CFG["library"])
DIGEST = NAV / "digest"

# 21 Nov 2026 (review item 3): network addresses come from the project-wide sonopaths.py (same config.json, env overrides).
import sys as _sys
if str(Path(__file__).resolve().parent.parent) not in _sys.path:
    _sys.path.append(str(Path(__file__).resolve().parent.parent))
try:
    import sonopaths as _sp
    LAPTOP_IP, TAILSCALE_IP = _sp.LAPTOP_IP, _sp.TAILSCALE_IP
except Exception:
    LAPTOP_IP, TAILSCALE_IP = "127.0.0.1", "127.0.0.1"

_cache = {}


def _assistant_block():
    try:
        with open(Path(__file__).resolve().parent / "config.json", encoding="utf-8-sig") as f:
            blk = json.load(f).get("assistant") or {}
        return blk if isinstance(blk, dict) else {}
    except Exception:
        return {}


def assistant_enabled():
    """7 Dec 2026: the Ask box (askbox.py: read-only questions about the dashboard's own data) is ON unless dashboard\\config.json
    says "assistant": {"enabled": false}. SONO_ASSISTANT=1/0 wins. Read fresh every call. Replaces the old prompt_box switch."""
    e = os.environ.get("SONO_ASSISTANT")
    if e is not None and e.strip():
        return _sp._as_bool(e, True)
    return _sp._as_bool(_assistant_block().get("enabled", True), True)


def camera_enabled():
    """13 Dec 2026 (owner: "the camera isnt relevant to sonomill, thats for me personally"): the security camera is OFF unless
    dashboard\\config.json says "camera": {"enabled": true}. SONO_CAMERA=1/0 wins. Off means no watcher, no /api/camera/* and
    no camera panel, for everyone. The code stays for the owner's own setup until it moves to an app of its own."""
    e = os.environ.get("SONO_CAMERA")
    if e is not None and e.strip():
        return _sp._as_bool(e, False)
    try:
        with open(Path(__file__).resolve().parent / "config.json", encoding="utf-8-sig") as f:
            blk = json.load(f).get("camera") or {}
    except Exception:
        blk = {}
    return _sp._as_bool(blk.get("enabled", False) if isinstance(blk, dict) else False, False)


def assistant_model():
    """The model the Ask box uses: config "assistant" "model", else "" (then ai_model, then whatever the backend has loaded)."""
    m = _assistant_block().get("model")
    return m.strip() if isinstance(m, str) else ""


def _stat(p):
    try:
        s = os.stat(p)
        return (s.st_mtime, s.st_size)
    except OSError:
        return None


def read_json(path, default=None):
    """Parse a JSON file; re-read only when its mtime/size changes."""
    path = str(path)
    st = _stat(path)
    if st is None:
        return default
    c = _cache.get(("j", path))
    if c and c[0] == st:
        return c[1]
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            data = json.load(f)
    except Exception:
        return default
    _cache[("j", path)] = (st, data)
    return data


def read_jsonl(path):
    """Parse a JSONL file into a list (bad lines skipped). Cached by mtime/size. Do not mutate the result."""
    path = str(path)
    st = _stat(path)
    if st is None:
        return []
    c = _cache.get(("l", path))
    if c and c[0] == st:
        return c[1]
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    except Exception:
        return []
    _cache[("l", path)] = (st, rows)
    return rows


def read_lines(path):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return [l.strip() for l in f if l.strip() and not l.strip().startswith("#")]
    except OSError:
        return []


def count_files(root, ext=".mp3", ttl=300):
    key = ("n", str(root), ext)
    c = _cache.get(key)
    if c and time.time() - c[0] < ttl:
        return c[1]
    n = 0
    try:
        for _, _, files in os.walk(root):
            n += sum(1 for f in files if f.lower().endswith(ext))
    except OSError:
        pass
    _cache[key] = (time.time(), n)
    return n


def ps(cmd, timeout=25):
    """Run a PowerShell snippet, return stdout text ('' on failure)."""
    try:
        full = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", full],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=(0x08000000 if os.name == "nt" else 0))
        return r.stdout
    except Exception:
        return ""


def port_open(host, port, timeout=1.0):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def ago(sec):
    sec = int(sec)
    if sec < 90:
        return f"{sec}s ago"
    if sec < 5400:
        return f"{sec // 60} min ago"
    if sec < 172800:
        return f"{sec // 3600} h ago"
    return f"{sec // 86400} d ago"


def file_age(path):
    st = _stat(path)
    return None if st is None else time.time() - st[0]


def stat(label, value, sub=None, tone=None):
    d = {"label": label, "value": value}
    if sub is not None:
        d["sub"] = sub
    if tone:
        d["tone"] = tone
    return d
