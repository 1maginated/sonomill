r"""The Sonomill server's client for the optional Windows laptop helper (LM Studio and ComfyUI over a private network).
Everything is gated by the laptop on/off switch (laptop_switch.py): when it is OFF this module opens no connection to the laptop.
The per-install token is stored in the Sonomill home folder's worker/worker.token (older installs: laptop-helper/laptop-agent.token,
still read) and is copied privately to the Worker. Standard library only.
  status()                -> agent /svc dict, or None if the agent does not answer / switch is off
  act(name, action)       -> (ok, note)       name: lmstudio | comfy, action: start | stop
  ensure(name, wait=120)  -> (ok, note)       starts it if needed and waits until it is running
  release(name)           -> (ok, note)       stops it (only call when no job is using it)
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os, sys, time, urllib.request, urllib.error
TOKEN_NEW, TOKEN_OLD = "worker/worker.token", "laptop-helper/laptop-agent.token"   # 7 Dec 2026: Sonomill Worker rename (W2)


def token_file():
    """The token's path: worker/worker.token, or the pre-rename laptop-helper/laptop-agent.token while only that one exists."""
    new, old = _sp.NAV / TOKEN_NEW, _sp.NAV / TOKEN_OLD
    return old if old.is_file() and not new.is_file() else new
HOST = os.environ.get("LAPTOP_AGENT_HOST", __import__("sonopaths").LAPTOP_IP)


def _configured_port(name):
    try:
        port = int(os.environ.get(name, "8189"))
    except (TypeError, ValueError):
        return 8189
    return port if 1024 <= port <= 65535 else 8189


PORT = _configured_port("LAPTOP_AGENT_PORT")
# 9 Dec 2026: the old v2 agent is retired (the Sonomill Worker does its jobs). Its port is asked only when
# LAPTOP_GIT_AGENT_PORT is set on purpose; otherwise it is the Worker's port, so nothing waits on a dead port.
LEGACY_PORT = _configured_port("LAPTOP_GIT_AGENT_PORT") if os.environ.get("LAPTOP_GIT_AGENT_PORT") else PORT


def _enabled():
    try:
        if str(_sp.NAV) not in sys.path:
            sys.path.append(str(_sp.NAV))
        import laptop_switch as LS
        return LS.enabled()
    except Exception:
        return True


def _token():
    try:
        with open(token_file(), encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _headers():
    token = _token()
    return {"X-Agent-Token": token} if token else {}


def _req(method, path, timeout=8, port=None):
    hdr = _headers()
    rq = urllib.request.Request("http://%s:%d%s" % (HOST, PORT if port is None else int(port), path),
                                data=b"" if method == "POST" else None, headers=hdr, method=method)
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {"error": "HTTP %d" % e.code}
    except Exception as e:
        return None, {"error": type(e).__name__}


def status():
    if not _enabled():
        return None
    code, d = _req("GET", "/svc")
    return d if code == 200 else None


def act(name, action, force=False):
    """force=True lets ONE thing through while the switch is OFF: stopping an LM Studio that laptop_llm.py started (it only frees the laptop)."""
    if name not in ("lmstudio", "comfy") or action not in ("start", "stop"):
        return False, "unknown service or action"
    if not _enabled() and not (force and name == "lmstudio" and action == "stop"):
        return False, "the laptop switch is OFF"
    code, d = _req("POST", "/svc/%s/%s" % (name, action), timeout=25)
    if code is None:
        return False, "laptop agent did not answer (laptop asleep, off the tailnet, or agent not running)"
    if code == 401:
        return False, "laptop agent refused the token (copy laptop-agent.token to the laptop)"
    if code == 429:
        return False, "laptop agent is locked after wrong tokens; wait 5 minutes"
    return bool(d.get("ok")), d.get("note") or d.get("error") or "HTTP %s" % code


def ensure(name, wait=120):
    s = status()
    if s and s.get(name, {}).get("running"):
        return True, "already running"
    ok, note = act(name, "start")
    if not ok:
        return False, note
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(3)
        s = status()
        if s and s.get(name, {}).get("running"):
            return True, "started in %d s" % (time.time() - t0)
    return False, "asked to start but not running after %d s" % wait


def release(name):
    return act(name, "stop")
