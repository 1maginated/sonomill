r"""worker_settings.py (7 Dec 2026): the rules for the Sonomill Worker, the second machine (a laptop or an always-on desktop)
that takes heavy jobs such as the bigger local model. One "worker" block in dashboard\config.json; docs/WORKER.md explains it.

    python -m sonomill.worker.settings status               the settings now in force and whether the Worker is paused
    python -m sonomill.worker.settings pause [minutes]      stop sending jobs to the Worker (no minutes = until resume)
    python -m sonomill.worker.settings resume
    python -m sonomill.worker.settings set cpu_max_pct=60 fallback=server,cloud

Every limit is read in this order: the "worker" block, then the old covers-gate.json "laptop_llm" block, then the profile's
default. The laptop profile's defaults are the rules laptop_llm.py had hard-coded, so an install without a "worker" block
behaves as before. The dashboard laptop switch (laptop_switch.py) stays the master off switch. Standard library only.
"""
import json, os, re, sys, time
from datetime import datetime, timedelta
from pathlib import Path

import sonomill.worker  # noqa: F401,E402  (puts the app folder on the import path)
from sonomill.core.config_lock import lock_config  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

HERE = sonomill.worker.app_folder()
CONFIG = Path(os.environ.get("SONO_CONFIG") or HERE / "dashboard" / "config.json")
try:
    import sonopaths as _sp
    GATE_CFG = _sp.NAV / "covers-gate.json"
except Exception:                       # no config yet (fresh checkout): the old gate file is simply absent
    GATE_CFG = HERE / "covers-gate.json"
BLOCK = "worker"

PROFILES = {
    # a laptop you also use: only on mains power, and only when it is quiet (the old laptop_llm.py rules)
    "laptop": {"require_ac": True, "cpu_max_pct": 50, "gpu_util_max_pct": 30, "ram_free_min_gb": 12.0, "vram_free_min_gb": 3.0,
               "gpu_temp_max_c": 80, "running_ram_free_min_gb": 1.5, "running_gpu_temp_max_c": 86},
    # an always-on desktop: no battery rule, more room before it counts as busy
    "desktop": {"require_ac": False, "cpu_max_pct": 70, "gpu_util_max_pct": 50, "ram_free_min_gb": 8.0, "vram_free_min_gb": 3.0,
                "gpu_temp_max_c": 83, "running_ram_free_min_gb": 1.5, "running_gpu_temp_max_c": 88},
}
OTHER = {"profile": "laptop", "block_fullscreen": True, "blocked_programs": [], "active_hours": "",
         "fallback": ["server", "cloud"], "wait_sec": 0, "server_task": "private", "cloud_task": "quick", "paused_until": "",
         "unload_idle_min": 15}   # 14 Dec 2026: worker_free.py unloads Sonomill's models after this many unused minutes (0 = only on pause)
DEFAULTS = dict(OTHER, **PROFILES["laptop"])
EDITABLE = tuple(k for k in DEFAULTS if k != "paused_until")
TARGETS = ("server", "cloud")
LIMITS = {"cpu_max_pct": (1, 100), "gpu_util_max_pct": (1, 100), "ram_free_min_gb": (0, 512), "vram_free_min_gb": (0, 256),
          "gpu_temp_max_c": (40, 110), "running_ram_free_min_gb": (0, 512), "running_gpu_temp_max_c": (40, 110), "wait_sec": (0, 86400),
          "unload_idle_min": (0, 1440)}
_HOURS = re.compile(r"^\s*([01]\d|2[0-3]):([0-5]\d)\s*-\s*([01]\d|2[0-3]):([0-5]\d)\s*$")
_cache = {"t": 0.0, "mt": None, "v": None}


def _read(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _bool(v, d):
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return True if s in ("1", "true", "on", "yes") else False if s in ("0", "false", "off", "no") else d


def _num(v, d, lo, hi, kind):
    try:
        x = kind(float(v))
    except (TypeError, ValueError):
        return d
    return d if x < lo or x > hi else x


def _names(v):
    return [str(x).strip() for x in v if str(x).strip()][:50] if isinstance(v, list) else []


def _paused_ok(v):
    if v in ("", "forever"):
        return v
    try:
        datetime.fromisoformat(str(v))
        return str(v)
    except ValueError:
        return ""


def clean(blk, legacy=None):
    """Any dict -> a complete, valid settings dict. legacy: the old covers-gate.json {"laptop_llm": ..., "laptop": ...}.
    Order: blk, then legacy, then the chosen profile's default. Unknown keys are dropped, bad values replaced."""
    blk = blk if isinstance(blk, dict) else {}
    legacy = legacy if isinstance(legacy, dict) else {}
    old = legacy.get("laptop_llm") if isinstance(legacy.get("laptop_llm"), dict) else {}
    profile = blk.get("profile") if blk.get("profile") in PROFILES else DEFAULTS["profile"]
    base = dict(OTHER, **PROFILES[profile], profile=profile)
    out = {}
    for k, d in base.items():
        v = blk[k] if k in blk else old.get(k, d)
        if k == "profile":
            v = profile
        elif k == "require_ac" or k == "block_fullscreen":
            v = _bool(v, d)
        elif k in LIMITS:
            v = _num(v, d, *LIMITS[k], int if isinstance(d, int) else float)
        elif k == "blocked_programs":
            v = _names(v)
            lap = legacy.get("laptop") if isinstance(legacy.get("laptop"), dict) else {}
            v += [p for p in _names(lap.get("blocked_processes")) if p not in v]
        elif k == "active_hours":
            v = v if isinstance(v, str) and (v == "" or _HOURS.match(v)) else d
        elif k == "fallback":
            if isinstance(v, list):
                seen = []
                for t in v:
                    if t in TARGETS and t not in seen:
                        seen.append(t)
                v = seen
            else:
                v = list(d)
        elif k in ("server_task", "cloud_task"):
            v = v.strip()[:40] if isinstance(v, str) and v.strip() else d
        elif k == "paused_until":
            v = _paused_ok(v)
        out[k] = v
    return out


def load(refresh=False):
    """The settings in force, re-read when config.json or covers-gate.json changes (or at most every 10 s)."""
    mt = []
    for p in (CONFIG, GATE_CFG):
        try:
            mt.append(Path(p).stat().st_mtime)
        except OSError:
            mt.append(None)
    now = time.time()
    if refresh or _cache["v"] is None or mt != _cache["mt"] or now - _cache["t"] > 10:
        _cache.update(t=now, mt=mt, v=clean(_read(CONFIG).get(BLOCK), _read(GATE_CFG)))
    v = _cache["v"]
    return dict(v, blocked_programs=list(v["blocked_programs"]), fallback=list(v["fallback"]))


def _write(mutate):
    """Run mutate(worker_block) on the stored block under the config lock; back up and replace config.json atomically."""
    with lock_config(CONFIG):
        raw = _read(CONFIG)
        blk = dict(raw.get(BLOCK) or {}) if isinstance(raw.get(BLOCK), dict) else {}
        before = json.dumps(blk, sort_keys=True)
        mutate(blk)
        if json.dumps(blk, sort_keys=True) == before:
            return False
        raw[BLOCK] = blk
        if CONFIG.exists():
            CONFIG.with_name(CONFIG.name + ".bak-worker-" + time.strftime("%Y%m%d-%H%M%S")).write_bytes(CONFIG.read_bytes())
        tmp = CONFIG.with_name(CONFIG.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, CONFIG)
        _cache["v"] = None
        return True


def save(changes):
    """Merge admin changes into the worker block. Only keys that end up different from what is in force are stored.
    -> (settings now in force, changed keys)."""
    cur = load(refresh=True)
    legacy = _read(GATE_CFG)
    diff = []

    def mutate(blk):
        trial = dict(blk)
        for k, v in (changes or {}).items():
            if k in EDITABLE:
                trial[k] = v
        new = clean(trial, legacy)
        for k in EDITABLE:
            if k in (changes or {}) and new[k] != cur[k]:
                blk[k] = new[k] if k != "blocked_programs" else [p for p in new[k] if p in _names(trial.get(k))]
                diff.append(k)
    _write(mutate)
    return load(refresh=True), sorted(diff)


def pause(minutes=None):
    """Stop sending jobs to the Worker: for `minutes`, or until resume() when None. Checked on the server before any connection."""
    until = "forever" if not minutes else (datetime.now() + timedelta(minutes=float(minutes))).isoformat(timespec="seconds")
    _write(lambda blk: blk.__setitem__("paused_until", until))
    return load(refresh=True)


def resume():
    _write(lambda blk: blk.pop("paused_until", None))
    return load(refresh=True)


def paused(cfg, now):
    """Plain-words reason when the Worker is paused at `now`, else None."""
    p = cfg.get("paused_until") or ""
    if p == "forever":
        return "the Worker is paused (until you resume it)"
    if p:
        try:
            until = datetime.fromisoformat(p)
        except ValueError:
            return None
        if now < until:
            return "the Worker is paused until %s" % until.strftime("%H:%M")
    return None


def in_active_hours(spec, now):
    """True when `now` is inside "HH:MM-HH:MM" (start included, end excluded; a window may cross midnight). Empty = always."""
    m = _HOURS.match(spec or "")
    if not m:
        return True
    a, b = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
    t = now.hour * 60 + now.minute
    if a == b:
        return True
    return a <= t < b if a < b else (t >= a or t < b)


def _cli(argv):
    if not argv or argv[0] == "status":
        c = load(refresh=True)
        print(json.dumps(c, indent=2))
        print(paused(c, datetime.now()) or "not paused")
        return 0
    if argv[0] == "pause":
        c = pause(argv[1] if len(argv) > 1 else None)
        print(paused(c, datetime.now()))
        return 0
    if argv[0] == "resume":
        resume()
        print("resumed")
        return 0
    if argv[0] == "set" and len(argv) > 1:
        ch = {}
        for a in argv[1:]:
            k, _, v = a.partition("=")
            if k in ("fallback", "blocked_programs"):
                ch[k] = [x for x in v.split(",") if x]
            else:
                ch[k] = v
        _, diff = save(ch)
        print("changed: " + (", ".join(diff) or "nothing"))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
