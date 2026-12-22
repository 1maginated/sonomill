r"""worker_free.py (14 Dec 2026): unload the models Sonomill loaded on the Worker as soon as the Worker is paused or busy,
and after it has sat unused for a while, so a game or app on that computer gets its memory back.

Owner report (14 Dec): ComfyUI models stayed loaded on the laptop after Sonomill's cover jobs and slowed the laptop down.
Before this module nothing ever unloaded them: ComfyUI keeps a checkpoint in memory until told otherwise, and a pause only
stopped new work.

What counts as "loaded by Sonomill" is written down when it happens (mark()), in <Sonomill folder>\worker-loaded.json:
    {"comfy": {url: {"at": t, "hold": t}}, "link": {model: t}, "lms": {lm studio root url: {model: t}}}
  comfy  a ComfyUI that cover_ai.py sent a cover to                     -> POST <url>/free {"unload_models", "free_memory"}
  link   a model lmgate.py loaded on the laptop through LM Link          -> lms unload <model> (only while it sits on the laptop)
  lms    a model asked for on the laptop's own LM Studio (it loads on    -> POST <root>/api/v1/models/unload {"instance_id"}
         demand), e.g. the playlist box's bigger model
Models you load yourself are never marked, so they are never unloaded.

When it unloads (free()):
  - the Worker is paused, outside its active hours, the laptop switch is OFF, or any rule that pauses a running job fails
    (fullscreen game, busy program, on battery, low RAM, hot GPU): laptop_llm.guard() and the dashboard watcher below;
  - nobody has used it for unload_idle_min minutes (worker settings, default 15; 0 = only on pause);
  - a cover run ends.
One exception: when the reason is your own ComfyUI queue, ComfyUI is left alone (your job may need what is loaded).
A Worker that doesn't answer is asked again every half minute, and the log says so once. After GIVE_UP_DAYS without an answer the
note is dropped (22 Dec 2026): a model that long unused is gone, or was never there.
Reloading is lazy: ComfyUI loads a checkpoint again on the next cover, lmgate.ensure() loads again, and LM Studio loads on
the next request. Freeing only frees the Worker, so like laptop_ctl.act(force=True) it is allowed with the switch OFF.

    python -m sonomill.worker.free status | free | watch-once
Standard library only. Never raises from free() or watch_once().
"""
import sonomill.worker  # noqa: F401,E402  (puts the app folder on the import path)
import sys as _sys
import json, threading, time, urllib.error, urllib.parse, urllib.request
from sonomill.core.durable import replace_retry  # noqa: E402

try:
    import sonopaths as _sp
    STATE = str(_sp.NAV / "worker-loaded.json")
except Exception:                       # fresh checkout with no config yet
    STATE = str(sonomill.worker.app_folder() / "worker-loaded.json")

KINDS = ("comfy", "link", "lms")
WATCH_SEC = 30
GIVE_UP_DAYS = 7
USER_COMFY = "your ComfyUI has"         # worker_rules.evaluate's reason for the owner's own ComfyUI queue
_lock = threading.RLock()
_watcher = [None]
_unanswered = [None]                    # the notes last logged for a Worker that didn't answer, so they aren't logged twice a minute


# ---- state -----------------------------------------------------------------------------------------------------------
def load():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if k in KINDS and isinstance(v, dict)} if isinstance(d, dict) else {}


def _save(d):
    d = {k: v for k, v in d.items() if v}
    tmp = STATE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        replace_retry(tmp, STATE)
    except OSError:
        pass


def _root(url):
    """http://host:port from any URL (the /v1 or path part dropped)."""
    p = urllib.parse.urlsplit(str(url or ""))
    return "%s://%s" % (p.scheme or "http", p.netloc) if p.netloc else str(url or "").rstrip("/")


def mark(kind, name=None, url=None, hold=0, now=None):
    """Note that Sonomill just used (and so may have loaded) something on the Worker. hold: seconds the idle unload must wait
    (a cover that takes up to 15 minutes holds ComfyUI that long). Never raises."""
    now = time.time() if now is None else now
    try:
        with _lock:
            d = load()
            if kind == "comfy" and url:
                d.setdefault("comfy", {})[_root(url)] = {"at": now, "hold": now + max(0, hold)}
            elif kind == "link" and name:
                d.setdefault("link", {})[str(name)] = now
            elif kind == "lms" and name and url:
                d.setdefault("lms", {}).setdefault(_root(url), {})[str(name)] = now
            else:
                return
            _save(d)
    except Exception:
        pass


def forget(kind, name=None, url=None):
    with _lock:
        d = load()
        if kind == "link":
            d.get("link", {}).pop(str(name), None)
        elif kind == "comfy":
            d.get("comfy", {}).pop(_root(url), None)
        elif kind == "lms":
            d.get("lms", {}).get(_root(url), {}).pop(str(name), None)
            if not d.get("lms", {}).get(_root(url)):
                d.get("lms", {}).pop(_root(url), None)
        _save(d)


def urls_marked(kind, url):
    """True when this ComfyUI (kind "comfy") or LM Studio (kind "lms") is marked as holding a Sonomill model."""
    return _root(url) in (load().get(kind) or {})


def last_used(d=None):
    """(newest use time, latest hold-until time) over everything marked, or (None, None) when nothing is."""
    d = load() if d is None else d
    used, hold = [], []
    for v in (d.get("comfy") or {}).values():
        used.append(v.get("at", 0))
        hold.append(v.get("hold", 0))
    used += list((d.get("link") or {}).values())
    for models in (d.get("lms") or {}).values():
        used += list(models.values())
    return (max(used), max(hold or [0])) if used else (None, None)


# ---- the three ways to unload ---------------------------------------------------------------------------------------
def _post(url, body, timeout=8):
    rq = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(rq, timeout=timeout) as r:
        return r.status


def comfy_free(url):
    """ComfyUI's own /free route: unload every model and empty its memory caches. -> (ok, note)."""
    try:
        _post(_root(url) + "/free", {"unload_models": True, "free_memory": True})
        return True, "ComfyUI at %s unloaded its models" % _root(url)
    except Exception as e:
        return False, "ComfyUI at %s did not answer (%s); will try again" % (_root(url), type(e).__name__)


def lms_unload(root, model):
    """LM Studio REST: POST /api/v1/models/unload {"instance_id"}. A 4xx answer means it is not loaded any more, which is fine."""
    try:
        _post(_root(root) + "/api/v1/models/unload", {"instance_id": model})
        return True, "%s unloaded from LM Studio at %s" % (model, _root(root))
    except urllib.error.HTTPError as e:
        if 400 <= e.code < 500:
            return True, "%s was no longer loaded at %s" % (model, _root(root))
        return False, "LM Studio at %s answered HTTP %d" % (_root(root), e.code)
    except Exception as e:
        return False, "LM Studio at %s did not answer (%s); will try again" % (_root(root), type(e).__name__)


def link_unload(model):
    """A model lmgate.py loaded on the laptop through LM Link: unload it only while it is really on the laptop."""
    try:
        from sonomill.models import lmgate
        state, _ = lmgate.placement(model)
        if state == "unknown":
            return False, "could not tell where %s is loaded; will try again" % model
        if state == "laptop":
            lmgate.release(model)
            return True, "%s unloaded from the laptop" % model
        return True, "%s is not loaded on the laptop any more" % model
    except Exception as e:
        return False, "could not unload %s (%s)" % (model, type(e).__name__)


def free(reasons=(), kinds=KINDS, urls=None, log=None):
    """Unload what Sonomill loaded. reasons: why (worker_rules wording). kinds/urls narrow it (a cover run frees only its own
    ComfyUI). Entries that could not be reached stay marked so the watcher tries again. -> list of plain-words notes."""
    reasons = [str(r) for r in (reasons or [])]
    notes = []
    want = {_root(u) for u in urls} if urls else None
    with _lock:
        d = load()
        if "comfy" in kinds:
            for url in list((d.get("comfy") or {})):
                if want is not None and url not in want:
                    continue
                if any(r.startswith(USER_COMFY) for r in reasons):
                    notes.append("ComfyUI left loaded: your own ComfyUI job is using it")
                    continue
                ok, note = comfy_free(url)
                notes.append(note)
                if ok:
                    d["comfy"].pop(url, None)
        if "link" in kinds:
            for model in list((d.get("link") or {})):
                ok, note = link_unload(model)
                notes.append(note)
                if ok:
                    d["link"].pop(model, None)
        if "lms" in kinds:
            for root in list((d.get("lms") or {})):
                if want is not None and root not in want:
                    continue
                for model in list(d["lms"][root]):
                    ok, note = lms_unload(root, model)
                    notes.append(note)
                    if ok:
                        d["lms"][root].pop(model, None)
                if not d["lms"][root]:
                    d["lms"].pop(root, None)
        _save(d)
    failed = notes if notes and all(n.endswith("will try again") for n in notes) else None
    again, _unanswered[0] = failed is not None and failed == _unanswered[0], failed if notes else _unanswered[0]
    if notes and log and not again:
        try:
            log("unloading the Worker's models (%s): %s" % ("; ".join(reasons) or "asked", "; ".join(notes)))
        except Exception:
            pass
    return notes


def free_async(reasons=(), log=None):
    """free() in the background (a dashboard click must not wait for the Worker to answer)."""
    threading.Thread(target=free, args=(reasons,), kwargs={"log": log}, daemon=True, name="worker-free").start()


# ---- the watcher ------------------------------------------------------------------------------------------------------
def idle_sec():
    try:
        from sonomill.worker import settings as WS
        return int(WS.load().get("unload_idle_min", 15)) * 60
    except Exception:
        return 15 * 60


def give_up(now, log=None):
    """Drop what was last used more than GIVE_UP_DAYS ago: every try since then failed, or it would be gone. -> what was dropped."""
    limit, dropped = now - GIVE_UP_DAYS * 86400, []

    def old(at):
        return not isinstance(at, (int, float)) or at < limit
    with _lock:
        d = load()
        for url, v in list((d.get("comfy") or {}).items()):
            if old(v.get("at") if isinstance(v, dict) else None):
                d["comfy"].pop(url)
                dropped.append("ComfyUI at %s" % url)
        for model, at in list((d.get("link") or {}).items()):
            if old(at):
                d["link"].pop(model)
                dropped.append(model)
        for root, models in list((d.get("lms") or {}).items()):
            for model, at in list(models.items() if isinstance(models, dict) else ()):
                if old(at):
                    models.pop(model)
                    dropped.append("%s at %s" % (model, root))
            if not models:
                d["lms"].pop(root)
        if dropped:
            _save(d)
    if dropped and log:
        try:
            log("no longer trying to unload %s: no answer in %d days" % (", ".join(dropped), GIVE_UP_DAYS))
        except Exception:
            pass
    return dropped


def _rules_apply(d):
    """The Worker's rules govern a mark when it is on the Worker computer (laptop_ip). A ComfyUI on another machine named in
    config "comfyui_url" only gets the idle unload."""
    try:
        from sonomill.worker import switch as LS
        if not LS.configured():
            return False
        if d.get("link") or d.get("lms"):
            return True
        return any(LS.is_laptop(u) for u in (d.get("comfy") or {}))
    except Exception:
        return False


def watch_once(now=None, log=None):
    """One look. Nothing marked: no connection at all. -> "nothing" | "in use" | "freed: <why>" | "error: <type>"."""
    try:
        now = time.time() if now is None else now
        give_up(now, log)
        d = load()
        used, hold = last_used(d)
        if used is None:
            return "nothing"
        if _rules_apply(d):
            from sonomill.worker import llm as LL
            ok, bad = LL.check("running", fresh=True, net=False)
            if not ok:
                free(bad, log=log)
                return "freed: " + "; ".join(bad)
        limit = idle_sec()
        if limit and now - used > limit and now > hold:
            why = "not used for %d minutes" % (limit // 60)
            free([why], log=log)
            return "freed: " + why
        return "in use"
    except Exception as e:
        return "error: " + type(e).__name__


def start(log=None, every=WATCH_SEC):
    """Start the watcher thread once (the dashboard calls this at start-up)."""
    if _watcher[0] and _watcher[0].is_alive():
        return _watcher[0]

    def loop():
        while True:
            time.sleep(every)
            watch_once(log=log)
    _watcher[0] = threading.Thread(target=loop, daemon=True, name="worker-free")
    _watcher[0].start()
    return _watcher[0]


if __name__ == "__main__":
    cmd = (_sys.argv[1:] or ["status"])[0]
    if cmd == "free":
        print("\n".join(free(["asked from the command line"])) or "nothing to unload")
    elif cmd == "watch-once":
        print(watch_once(log=print))
    else:
        print(json.dumps(load(), indent=2))
