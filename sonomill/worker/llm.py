r"""laptop_llm.py (27 Oct 2026): lets the dashboard prompt box use the LAPTOP's models (through LM Link) only while the laptop is free.
Nothing here ever talks to the laptop unless EVERY hard rule below passes; any failure means: no connection is used, nothing is started.
Rules (all hard, checked at job start and again before every model call, result cached 20 s):
  - the laptop switch on the dashboard is ON (laptop_switch.py); OFF = no connection at all (the only exception: a STOP request for an LM Studio this module started)
  - agent answers and the laptop is on AC power (battery = never, so uni days on battery are safe)
  - no fullscreen app or game, no blocked program (list shared with covers-gate.json), your own ComfyUI has no job queued or running
  - link is fast enough: the same Mbit/s and latency limits as the cover gate (slow wifi = no)
  - before we start anything ("idle" phase) also: (no inactivity rule since 29 Oct 2026; min_idle_sec 0), CPU/GPU quiet, RAM and VRAM free enough, GPU cool
Limits come from the "worker" block in dashboard\config.json (worker_settings.py, docs/WORKER.md; 7 Dec 2026), then the old
covers-gate.json "laptop_llm" block, then the profile defaults; pause and active hours are checked before any connection. LM Studio is started on demand and stopped again when the
last laptop job ends, but only if this module started it (an LM Studio you opened yourself is never closed). Standard library only."""
import sonomill.worker  # noqa: F401,E402  (puts the app folder on the import path)
from pathlib import Path as _P
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os, subprocess, sys, threading, time, urllib.parse, urllib.request
if str(_sp.NAV) not in sys.path:
    sys.path.append(str(_sp.NAV))
from sonomill.worker import switch as LS
from sonomill.worker import client as LC
from sonomill.worker import settings as WS
from sonomill.worker import rules as WR
from datetime import datetime

GATE_CFG = str(_sp.NAV / r"covers-gate.json")
PRESETS = str(_sp.NAV / "dashboard/agent-presets.json")
STATE = str(_sp.NAV / r"laptop-llm-state.json")
LMS = os.path.expanduser(r"~\.lmstudio\bin\lms.exe")
DEFAULT_LLM = {"min_idle_sec": 0,    # 0 = no inactivity rule (owner decision 29 Oct 2026: document work is light; the CPU/GPU/RAM/VRAM limits below still decide)
                "cpu_max_pct": 50, "gpu_util_max_pct": 30, "ram_free_min_gb": 12.0, "vram_free_min_gb": 3.0,
               "gpu_temp_max_c": 80, "running_ram_free_min_gb": 1.5, "running_gpu_temp_max_c": 86, "cache_sec": 20, "link_wait_sec": 90, "pause_max_sec": 600}
_lock = threading.RLock()
_active = [0]
_started = [False]
_cache = {}                        # phase -> (time, ok, [failed rules])
from sonopaths import LAPTOP_LMS; BASE = LAPTOP_LMS + "/v1"   # the laptop's own LM Studio server (same address covers_vlm.py uses); LM Link is not needed
from sonomill.core.durable import replace_retry  # noqa: E402
HARD_PREFIX = WR.HARD_PREFIX   # these end a running job at once (switch OFF, battery, agent gone, paused, outside active hours); everything else only pauses it


def _cfg():
    with open(GATE_CFG, encoding="utf-8") as f:
        c = json.load(f)
    llm = dict(DEFAULT_LLM)
    llm.update(c.get("laptop_llm", {}))
    if os.environ.get("LAPTOP_LLM_NO_RAM_FLOOR") == "1":    # per-process, owner-approved (29 Oct 2026 8:35 PM) for one benchmark run; unset everywhere else, so nothing else changes
        llm["ram_free_min_gb"] = 0.0
        llm["running_ram_free_min_gb"] = 0.0
    return c["laptop"], llm


def _port(value, default):
    try:
        port = int(value)
    except (TypeError, ValueError):
        return default
    return port if 1024 <= port <= 65535 else default


def _worker_urls(lap):
    """-> (agent base URL, ComfyUI base URL). 16 Dec 2026: a paired Worker is checked where pairing said it listens.
    Pairing (worker_pairing.py) writes config.json laptop_ip + laptop_agent_port, the address laptop_ctl already
    drives; covers-gate.json's agent_url is the hand-set address from before pairing and only counts while nothing
    was paired. config.json is read again on every check, so a new pairing counts without a restart. The environment
    variables laptop_ctl honours (LAPTOP_AGENT_HOST, LAPTOP_AGENT_PORT) win, as they do there. ComfyUI keeps its port."""
    try:
        raw = json.loads(_P(WS.CONFIG).read_text(encoding="utf-8"))
        raw = raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        raw = {}
    env_host, env_port = os.environ.get("LAPTOP_AGENT_HOST"), os.environ.get("LAPTOP_AGENT_PORT")
    host = env_host or os.environ.get("SONO_LAPTOP_IP") or raw.get("laptop_ip")
    if host and (raw.get("laptop_agent_port") or env_host or env_port) or not lap.get("agent_url"):
        host = str(host or LC.HOST)
        name = "[%s]" % host if ":" in host else host
        try:
            comfy_port = _port(urllib.parse.urlsplit(lap.get("comfy_url") or "").port, 8188)
        except ValueError:
            comfy_port = 8188
        return ("http://%s:%d" % (name, _port(env_port or raw.get("laptop_agent_port"), 8189)),
                "http://%s:%d" % (name, comfy_port))
    return lap["agent_url"].rstrip("/"), (lap.get("comfy_url") or "").rstrip("/")


def _get(url, timeout, headers=None):
    t = time.time()
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as r:
        return r.read(), time.time() - t


def _comfy_busy(url):
    """Number of jobs running or queued in YOUR ComfyUI, or None when it is not running. Read-only: nothing is freed or interrupted."""
    try:
        q = json.loads(_get(url + "/queue", 4)[0])
        return len(q.get("queue_running", [])) + len(q.get("queue_pending", []))
    except Exception:
        return None


def evaluate(phase, net=True):
    """Return a list of failed rules as strings (empty list = the laptop is free). The limits are worker_settings.load().
    net=False skips the link speed test (worker_free.py's watcher: a slow link is no reason to unload a model)."""
    lap, llm = _cfg()
    rules = WS.load()
    if os.environ.get("LAPTOP_LLM_NO_RAM_FLOOR") == "1":    # the one-off benchmark switch above applies to the worker limits too
        rules.update(ram_free_min_gb=0.0, running_ram_free_min_gb=0.0)
    watch = ",".join(rules["blocked_programs"])
    agent, comfy = _worker_urls(lap)
    try:
        st = json.loads(_get(agent + "/status?watch=" + urllib.request.quote(watch), 10,
                             headers=LC._headers())[0])
        try:
            from sonomill.worker import version as worker_version                 # 15 Dec 2026 (roadmap 37b): what the Worker says it runs
            worker_version.record(st)
        except Exception:
            pass
    except Exception as e:
        return ["laptop agent not reachable (%s): laptop off or asleep, or the Worker stopped (it restarts itself within 5 min, or use the Restart Sonomill Worker shortcut on the laptop)" % type(e).__name__]
    bad = WR.evaluate(st, rules, phase, comfy_jobs=_comfy_busy(comfy))
    if phase == "idle" and (st.get("idle_sec") or 0) < llm["min_idle_sec"]:
        bad.append("laptop in use (last input %d s ago, need %d s)" % (st.get("idle_sec") or 0, llm["min_idle_sec"]))
    if not net:
        return bad
    net = lap.get("net", {"min_mbps": 8, "max_rtt_ms": 250, "probe_kb": 1024})   # slow wifi: same limits as the cover gate
    try:
        _, rtt = _get(agent + "/blob?kb=1", 5, headers=LC._headers())
        b, dt = _get(agent + "/blob?kb=%d" % net["probe_kb"], 15, headers=LC._headers())
        mbps = len(b) * 8 / 1e6 / dt
        if mbps < net["min_mbps"]:
            bad.append("link too slow (%.1f Mbit/s, need %s)" % (mbps, net["min_mbps"]))
        if rtt * 1000 > net["max_rtt_ms"]:
            bad.append("link latency too high (%d ms, need <= %s)" % (rtt * 1000, net["max_rtt_ms"]))
    except Exception as e:
        bad.append("link test failed (%s)" % type(e).__name__)
    return bad




# ---- state (survives a dashboard restart, so an LM Studio that WE started is still stopped later) ----------------
def _load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_state(**kw):
    with _lock:
        d = _load_state()
        d.update(kw)
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        replace_retry(tmp, STATE)


def _is_hard(reasons):
    return any(str(r).startswith(HARD_PREFIX) for r in reasons)


def check(phase="idle", fresh=False, net=True):
    """(ok, [failed rules]). The switch is checked first and is never cached: OFF means no connection to the laptop is made.
    net=False (no link speed test) is never cached, so a job's own check always includes the link."""
    if not LS.enabled():
        return False, ["the laptop switch on the dashboard is OFF"]
    try:
        held = WR.schedule_block(WS.load(), datetime.now())     # pause and active hours: decided here, no connection made
    except Exception as e:
        held = "worker settings unreadable (%s)" % type(e).__name__
    if held:
        return False, [held]
    now = time.time()
    try:
        ttl = _cfg()[1]["cache_sec"]
    except Exception:
        ttl = 20
    with _lock:
        c = _cache.get(phase)
        if c and not fresh and net and now - c[0] < ttl:
            return c[1], list(c[2])
    try:
        bad = evaluate(phase) if net else evaluate(phase, net=False)
    except Exception as e:
        bad = ["gate check failed (%s)" % type(e).__name__]
    if net:
        with _lock:
            _cache[phase] = (time.time(), not bad, list(bad))
    return (not bad), bad


def wait_free(rules=None, phase="idle", poll=20, cancelled=lambda: False):
    """Worker setting "fallback": [] with "wait_sec" > 0 means a background job waits for the laptop instead of going elsewhere.
    -> (ok, [failed rules]) after at most wait_sec. With a fallback set, or a hard reason (switch OFF, paused...), it checks once."""
    rules = rules or WS.load()
    ok, bad = check(phase)
    if ok or rules["fallback"] or not rules["wait_sec"]:
        return ok, bad
    t0 = time.time()
    while not ok and not _is_hard(bad) and time.time() - t0 < rules["wait_sec"] and not cancelled():
        time.sleep(poll)
        ok, bad = check(phase, fresh=True)
    return ok, bad


def server_loaded():
    """Model ids loaded on THIS server's LM Studio (no deviceIdentifier in `lms ps --json`). A laptop call by one of these names may be answered by the server's copy."""
    try:
        p = subprocess.run([LMS, "ps", "--json"], capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace")
        return {x for r in json.loads(p.stdout) if not r.get("deviceIdentifier") for x in (r.get("identifier"), r.get("modelKey")) if x}
    except Exception:
        return set()


def models(live=True):
    """Chat model ids in the laptop's own LM Studio. live=False returns the last list seen and opens no connection."""
    if live and LS.enabled():
        try:
            with urllib.request.urlopen(BASE + "/models", timeout=4) as r:
                ids = [m["id"] for m in json.load(r)["data"] if m.get("available", True)]
            if ids:
                _save_state(known_models=ids, known_at=time.time())
            return ids
        except Exception:
            return []
    return list(_load_state().get("known_models", []))


# ---- one laptop job: acquire at the start, guard before every model call, release at the end -----------------
def acquire(cancelled=lambda: False, phase="idle"):
    """Start of a laptop job. Returns (ok, why). On ok the caller MUST call release() when the job ends, whatever happens.
    phase "running" (30 Oct 2026) is for a job whose model is already resident on the laptop: the 12 GB RAM and 3 GB VRAM start rules
    cannot pass while that model fills them. The default stays "idle", so every other caller is unchanged."""
    ok, bad = check(phase)
    if not ok:
        return False, "the laptop is not free: " + "; ".join(bad)
    with _lock:
        _active[0] += 1
    try:
        s = LC.status()
        if s is None:
            raise RuntimeError("the laptop agent did not answer")
        if not s.get("lmstudio", {}).get("running"):
            ok, note = LC.ensure("lmstudio", wait=120)
            if not ok:
                raise RuntimeError(note)
            _started[0] = True
            _save_state(started_by_us=True, started_at=time.time())
        t0, wait = time.time(), _cfg()[1]["link_wait_sec"]
        while time.time() - t0 < wait:
            if cancelled():
                raise RuntimeError("cancelled")
            if not LS.enabled():
                raise RuntimeError("the laptop switch was turned OFF")
            m = models(live=True)
            if m:
                for _ in range(4):      # right after a start LM Studio lists its models a few at a time (27 Oct: 5 of 8 at first); wait until the list stops growing
                    time.sleep(3)
                    m2 = models(live=True)
                    if len(m2) <= len(m):
                        break
                    m = m2
                return True, "laptop LM Studio ready (%d models)" % len(m)
            time.sleep(3)
        raise RuntimeError("LM Studio on the laptop did not answer on port 1234 within %d s" % wait)
    except Exception as e:
        release()
        return False, str(e)


def _free(reasons, note):
    """14 Dec 2026 (owner: models stayed loaded while paused): unload what Sonomill loaded on the Worker. Never raises."""
    try:
        from sonomill.worker import free as worker_free
        return worker_free.free(reasons, log=note)
    except Exception:
        return []


def guard(cancelled=lambda: False, note=lambda s: None, reload=None):
    """Call before EVERY model call of a laptop job. None = go ahead; a string = the reason the job must stop.
    Switch OFF, battery or agent gone stop it at once; a busy laptop (game, ComfyUI job, slow link, low RAM) pauses it up to pause_max_sec.
    14 Dec 2026: every pause and every stop first unloads the models Sonomill loaded there (worker_free.py), so a game gets the memory.
    reload: optional callable run when a pause ends, to load the model again (lmgate.ensure); it returns (ok, why) or None.
    Without it the next call loads lazily (ComfyUI and LM Studio both load on demand)."""
    t0, told = time.time(), False
    while True:
        ok, bad = check("running")
        if ok:
            if told and reload is not None:
                try:
                    r = reload()
                except Exception as e:
                    r = (False, type(e).__name__)
                if isinstance(r, tuple) and not r[0]:
                    return "could not load the model again after the pause: %s" % (r[1] if len(r) > 1 else "")
            return None
        if _is_hard(bad):
            _free(bad, note)
            return "; ".join(bad)
        try:
            limit, poll = _cfg()[1]["pause_max_sec"], _cfg()[1].get("pause_poll_sec", 20)
        except Exception:
            limit, poll = 600, 20
        if time.time() - t0 > limit:
            _free(bad, note)
            return "the laptop was still not free after %d s: %s" % (limit, "; ".join(bad))
        if not told:
            note("paused, the laptop is busy: " + "; ".join(bad))
            _free(bad, note)
            told = True
        t1 = time.time()
        while time.time() - t1 < poll:
            if cancelled():
                return "cancelled"
            time.sleep(1)


def _stop_if_ours():
    """Stop the laptop's LM Studio, but only when this module started it and no laptop job is running. Allowed even with the
    switch OFF (it only frees the laptop); it is the one connection the switch does not block."""
    with _lock:
        if _active[0] > 0:
            return False, "a laptop job is still running"
    if not (_started[0] or _load_state().get("started_by_us")):
        return False, "not started by the dashboard: left alone"
    ok, note = LC.act("lmstudio", "stop", force=True)
    if ok:
        _started[0] = False
        _save_state(started_by_us=False, stopped_at=time.time())
    return ok, note


def release():
    with _lock:
        _active[0] = max(0, _active[0] - 1)
        last = _active[0] == 0
    if last:
        try:
            _stop_if_ours()
        except Exception:
            pass          # the reaper below tries again


def _reaper():
    """Every 2 minutes: if no laptop job runs but an LM Studio that we started is still up (job crashed, dashboard restarted), stop it."""
    time.sleep(45)
    while True:
        try:
            if _active[0] == 0 and (_started[0] or _load_state().get("started_by_us")):
                _stop_if_ours()
        except Exception:
            pass
        time.sleep(120)


threading.Thread(target=_reaper, daemon=True, name="laptop-llm-reaper").start()


def view(refresh=False):
    """For the dashboard. Never makes a connection unless refresh=True (then one full check, about 2 s, with the same rules as a job)."""
    d = {"switch": LS.enabled(), "active": _active[0], "started_by_us": bool(_started[0] or _load_state().get("started_by_us")),
         "known_models": models(live=False), "free": None, "reasons": [], "age": None}
    if not d["switch"]:
        d.update(free=False, reasons=["the laptop switch on the dashboard is OFF"])
        return d
    if refresh:
        ok, bad = check("idle", fresh=True)
        d.update(free=ok, reasons=bad, age=0)
    else:
        with _lock:
            c = _cache.get("idle")
        if c:
            d.update(free=c[1], reasons=list(c[2]), age=int(time.time() - c[0]))
    return d
