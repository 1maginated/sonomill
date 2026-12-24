r"""lmwake.py (13 Dec 2026, roadmap item 24): get the Ask box's model ready by itself, so nobody has to start LM Studio or load a
model by hand first (owner, 13 Dec: "shouldnt sonomill be able to the model be automatically loaded/be able to start lm studio
on its own??"). Design: docs/designs/review-2026-12.md section 3.

  check(base, model, ...)       which case we are in, without changing anything -> {"state", "message", ...}
  ensure(base, model, ...)      check, then start LM Studio (this machine only) and load the model when needed -> same shape
  wake_async(base, model, ...)  ensure() in the background, at most one at a time -> True when a wake was started
  prepare(base, model, ...)     for the Ask box: (ready, message); starts a wake in the background when one would help

States: off, ready, other_backend, unreachable, no_model, not_downloaded, room_busy, no_memory, not_installed, start_failed,
load_failed, cooldown, busy. Each comes with one plain sentence for the Ask box.

Rules:
  * LM Studio is started only on this machine (ai_host 127.0.0.1/localhost) and never from Docker: a container can't start a
    program on the host. A remote LM Studio can still be asked to load a model over its REST API.
  * A model is loaded only when one is named (assistant.model, then ai_model). Nothing is guessed, and another model is never
    unloaded to make room. While lmroom.py has freed RAM for Discovery, nothing is loaded.
  * A local load goes through `lms load <model> --ttl <s>` so it unloads itself after ttl idle seconds (default 30 minutes);
    `--estimate-only` first, compared with free RAM. A remote load uses POST /api/v1/models/load (no idle timeout there).
  * One wake at a time; after a failed start or load, nothing is tried again for COOLDOWN_S.
  * Ollama loads models on demand, so for it only "can't reach" applies.
Never prints LM Studio's command lines or its API key."""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

COOLDOWN_S = 600            # after a failed start or load
START_WAIT_S = 30           # how long LM Studio gets to answer after a start
TTL_S = 1800                # a model loaded for the Ask box unloads itself after 30 idle minutes
MARGIN_GB = 1.0             # free RAM kept back on top of LM Studio's own estimate
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")

MESSAGES = {
    "off": "AI is switched off in Settings, so here are the facts.",
    "unreachable": "The AI server isn't answering, so here are the facts.",
    "no_model": "No model is chosen for the Ask box yet. Pick one in Settings > AI and Worker; until then, here are the facts.",
    "not_downloaded": "The model %(model)s isn't downloaded in LM Studio, so here are the facts.",
    "room_busy": "Discovery is using the AI model's memory right now, so here are the facts. Ask again when it's done.",
    "no_memory": "There isn't enough free memory to load %(model)s right now, so here are the facts.",
    "not_installed": "LM Studio isn't installed on the server, so here are the facts.",
    "start_failed": "LM Studio didn't start. It may need its first-run setup on the server. Here are the facts.",
    "load_failed": "LM Studio couldn't load %(model)s, so here are the facts.",
    "cooldown": "The AI model didn't start a few minutes ago, so here are the facts. Sonomill tries again in a few minutes.",
    "busy": "Starting the AI model. Here are the facts for now; ask again in a minute for the model's answer.",
    "starting": "Starting the AI model. Here are the facts for now; ask again in a minute for the model's answer.",
    "not_loaded": "The model %(model)s isn't loaded in LM Studio, so here are the facts.",
}

_lock = threading.Lock()
_state = {"failed_at": 0.0, "last": None}


def _say(state, **kw):
    d = dict(kw, state=state)
    d["message"] = MESSAGES.get(state, "") % {"model": kw.get("model") or "the model"} if state in MESSAGES else ""
    return d


def _root(base):
    base = (base or "").rstrip("/")
    return base[:-3] if base.endswith("/v1") else base


def is_local(base):
    try:
        return (urlparse(base).hostname or "").lower() in LOCAL_HOSTS
    except ValueError:
        return False


def in_docker():
    return Path("/.dockerenv").exists() or bool(os.environ.get("SONO_IN_DOCKER"))


def _get_json(url, headers=None, timeout=3.0):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=timeout) as r:
        return json.load(r)


def models(base, headers=None):
    """LM Studio's downloaded models as {id: state} ("loaded" / "not-loaded"), LLMs only; None when it can't be reached."""
    try:
        rows = _get_json(_root(base) + "/api/v0/models", headers).get("data") or []
    except Exception:
        return None
    return {r.get("id"): r.get("state") for r in rows if isinstance(r, dict) and r.get("id") and r.get("type") in ("llm", "vlm", None)}


def _lms_exe():
    found = shutil.which("lms")
    if found:
        return found
    p = Path.home() / ".lmstudio" / "bin" / ("lms.exe" if os.name == "nt" else "lms")
    return str(p) if p.exists() else None


def _lms(*args, timeout=120):
    exe = _lms_exe()
    if not exe:
        raise FileNotFoundError("lms")
    p = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
                       creationflags=NO_WINDOW)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _free_gb():
    from sonomill.models import lmroom
    return lmroom.free_gb()


def _room_taken():
    """True while lmroom.py has unloaded models for Discovery and not put them back."""
    try:
        from sonomill.models import lmroom
        return bool(lmroom._read_state())
    except Exception:
        return False


def estimate_gb(model):
    """LM Studio's own estimate of the memory a load needs (`lms load --estimate-only`), or None when it can't tell."""
    try:
        code, out = _lms("load", model, "--estimate-only", timeout=60)
    except Exception:
        return None
    m = re.search(r"Estimated Total Memory:\s*([\d.]+)\s*(GB|GiB|MB|MiB)", out or "", re.I)
    if code != 0 or not m:
        return None
    n = float(m.group(1))
    return n / 1024 if m.group(2).lower().startswith("m") else n


def check(base, model, headers=None, backend="lmstudio"):
    """Which case we are in; changes nothing."""
    if not base:
        return _say("off")
    if backend != "lmstudio":
        try:
            _get_json(base.rstrip("/") + "/models", headers)
            return _say("other_backend", ok=True)
        except Exception:
            return _say("unreachable")
    have = models(base, headers)
    if have is None:
        return _say("unreachable", local=is_local(base))
    if not model:
        if any(v == "loaded" for v in have.values()):
            return _say("ready", ok=True)                    # nothing named: the caller uses what LM Studio has loaded
        return _say("no_model", downloaded=sorted(have))
    if any(v == "loaded" and (k == model or k.startswith(model + ":")) for k, v in have.items()):
        return _say("ready", ok=True, model=model)            # LM Studio names a second copy "model:2"
    if model not in have:
        return _say("not_downloaded", model=model)
    return _say("not_loaded", model=model)


def _start(base, headers, wait_s, sleep):
    """Start LM Studio's server on this machine and wait for it to answer. -> None when it answers, else a state."""
    if not _lms_exe():
        return "not_installed"
    for args in (("daemon", "up"), ("server", "start")):
        try:
            _lms(*args, timeout=90)
        except (OSError, subprocess.TimeoutExpired):
            continue
        deadline = time.time() + wait_s
        while time.time() < deadline:
            if models(base, headers) is not None:
                return None
            sleep(2)
    return "start_failed"


def _load(base, model, headers, ttl_s):
    """Load the model. Locally through lms (with an idle timeout), remotely through the REST API. -> True when loaded."""
    if is_local(base) and _lms_exe():
        try:
            code, _ = _lms("load", model, "--ttl", str(int(ttl_s)), timeout=600)
            return code == 0
        except (OSError, subprocess.TimeoutExpired):
            return False
    body = json.dumps({"model": model}).encode("utf-8")
    req = urllib.request.Request(_root(base) + "/api/v1/models/load", data=body,
                                 headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return (json.load(r) or {}).get("status") == "loaded"
    except Exception:
        return False


def ensure(base, model, headers=None, backend="lmstudio", ttl_s=TTL_S, wait_s=START_WAIT_S, sleep=time.sleep, now=time.time):
    """check(), then start LM Studio and load the model when that is what's missing. Blocks; use wake_async from a request."""
    st = check(base, model, headers, backend)
    if st["state"] not in ("unreachable", "not_loaded") or backend != "lmstudio":
        return st
    if now() - _state["failed_at"] < COOLDOWN_S:
        return _say("cooldown", model=model)
    if st["state"] == "unreachable":
        if not is_local(base) or in_docker():
            return st                                         # a remote or host LM Studio is started on that machine
        why = _start(base, headers, wait_s, sleep)
        if why:
            return _failed(_say(why, model=model), now)
        st = check(base, model, headers, backend)
        if st["state"] != "not_loaded":
            return st
    if _room_taken():
        return _say("room_busy", model=model)
    if is_local(base):
        need = estimate_gb(model)
        if need is not None:
            try:
                if _free_gb() < need + MARGIN_GB:
                    return _say("no_memory", model=model, need_gb=round(need, 1))
            except Exception:
                pass
    if not _load(base, model, headers, ttl_s):
        return _failed(_say("load_failed", model=model), now)
    return _say("ready", ok=True, model=model, loaded_now=True)


def _failed(res, now):
    _state.update(failed_at=now(), last=res)
    return res


def cooling(now=time.time):
    """The last failed start or load while its cool-down runs, else None."""
    if _state["last"] and now() - _state["failed_at"] < COOLDOWN_S:
        return _state["last"]
    return None


def busy():
    return _lock.locked()


def wake_async(base, model, headers=None, backend="lmstudio", ttl_s=TTL_S, on_done=None):
    """ensure() on a background thread, one at a time. -> True when this call started a wake."""
    if not _lock.acquire(blocking=False):
        return False

    def run():
        try:
            res = ensure(base, model, headers, backend, ttl_s)
        except Exception as e:                                # never let a wake take the dashboard down
            res = _say("load_failed", model=model, error=type(e).__name__)
        finally:
            _lock.release()
        if on_done:
            try:
                on_done(res)
            except Exception:
                pass

    threading.Thread(target=run, name="lmwake", daemon=True).start()
    return True


def prepare(base, model, headers=None, backend="lmstudio", wake=True, ttl_s=TTL_S, on_done=None):
    """For the Ask box, quick (one look at LM Studio): -> (ready, message). ready means ask the model now. Otherwise message
    says why not, and when starting LM Studio or loading the model would help, that has been started in the background, so
    the answer never waits for it."""
    if backend != "lmstudio":
        return True, ""
    st = check(base, model, headers, backend)
    if st["state"] == "ready":
        return True, ""
    if st["state"] not in ("unreachable", "not_loaded"):
        return False, st["message"]
    if st["state"] == "unreachable" and (not is_local(base) or in_docker()):
        return False, st["message"]
    if not wake:                                              # assistant.wake is off: say what's missing, start nothing
        return False, st["message"]
    if st["state"] == "unreachable" and not _lms_exe():
        return False, MESSAGES["not_installed"]
    failed = cooling()
    if failed:
        return False, failed["message"]
    wake_async(base, model, headers, backend, ttl_s, on_done)  # False when one is already running: the same message fits
    return False, MESSAGES["starting"]


if __name__ == "__main__":
    import sys
    import sonomill.models  # noqa: F401  (puts the app folder on the import path)
    import sonopaths
    from sonomill.core import sonokeys
    b = sonopaths.llm_base()
    hdr = sonokeys.llm_headers((b or "") + "/models") if b else {}
    m = sys.argv[2] if len(sys.argv) > 2 else sonopaths.LLM_MODEL
    fn = ensure if sys.argv[1:2] == ["up"] else check
    print(json.dumps(fn(b, m, hdr, sonopaths.AI_BACKEND), indent=1))
