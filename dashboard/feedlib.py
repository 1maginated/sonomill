r"""feedlib.py (UI redesign, Phase 1): one merged view of what the whole app needs from the panels.
Standard library only. Read-only: it calls panels' feed() (cheap, optional) and, for panels without one,
harvests the alerts from their normal get() result. It never writes any file.

Idle rule: the worker only calls panels while a client asked for /api/feed in the last IDLE_S seconds.
A panel whose feed() raises or takes longer than FEED_TIMEOUT is skipped for that cycle and reported under "panels".
"""
import hashlib, os, threading, time, traceback

IDLE_S = int(os.environ.get("DASH_FEED_IDLE", "120"))     # stop calling panels this long after the last request (env override is for tests)
IDLE_PERIOD = int(os.environ.get("DASH_FEED_IDLE_PERIOD", "600"))   # 21 Nov 2026: while nobody watches, refresh this rarely so the next visit is never cold
PERIOD = int(os.environ.get("DASH_FEED_PERIOD", "15"))    # seconds between refreshes while someone is watching
CACHE_S = 5           # a snapshot younger than this is served as is
FEED_TIMEOUT = 2.0    # seconds a panel's feed() may take
LEVELS = {"info": 0, "ok": 0, "warn": 1, "bad": 2}
TASK_RANK = {"running": 0, "waiting": 1, "stale": 2, "done": 3}

# 21 Nov 2026 (dashboard redesign, review item 1): every alert gets a tier, so the screen ranks by consequence, not by source.
#   data      something that can lose music, plays or backups (hardware instability, backups, low disk)
#   down      a service or data feed is not answering
#   attention worth a look, nothing is down
#   tooling   the dashboard's own wiring and Lab experiments (shown apart, never in the headline count)
# A panel may set "tier" on an alert itself; otherwise these rules decide.
TIERS = ("data", "down", "attention", "tooling")
TIER_RANK = {t: i for i, t in enumerate(TIERS)}
DATA_KEYS = {"stability", "feed:nd-backup", "feed:cloud-backup", "feed:drive-upload"}
DATA_PREFIX = ("disk-low:",)
DOWN_KEYS = {"nav-down", "docker-unavailable", "feed:receiver", "feed:poller"}
DOWN_PREFIX = ("svc-down:", "container-down:", "container-unhealthy:", "task-missing:")
TOOLING_KEYS = {"feed:error", "feed:deps"}
TOOLING_PREFIX = ("panel-error:",)
LAB_PAGES = {"workbench", "lab"}

_cfg = {"load": None, "run": None, "log": lambda m: None, "pages": lambda: {}}
_lock = threading.Lock()
_state = {"snap": None, "t": 0.0, "last_req": 0.0, "worker": None, "idle_logged": False, "computes": 0, "busy": False}
_last_warn = {}


def configure(load_panels, run_panel, log, pages=None):
    _cfg.update(load=load_panels, run=run_panel, log=log)
    if pages:
        _cfg["pages"] = pages


def _tier(a, pages):
    t = a.get("tier")
    if t in TIER_RANK:
        return t
    k = a["key"]
    if k in TOOLING_KEYS or k.startswith(TOOLING_PREFIX) or pages.get(a["source"]) in LAB_PAGES:
        return "tooling"
    if k in DATA_KEYS or k.startswith(DATA_PREFIX):
        return "data"
    if k in DOWN_KEYS or k.startswith(DOWN_PREFIX):
        return "down"
    return "attention"


def _merge_panel_errors(alerts):
    """Two panels that fail with the same error are one problem: show it once and name both."""
    groups = {}
    for a in alerts:
        if a["key"].startswith("panel-error:"):
            groups.setdefault(a.get("error") or a["text"], []).append(a)
    out = [a for a in alerts if not a["key"].startswith("panel-error:")]
    for err, items in groups.items():
        if len(items) == 1:
            out.append(items[0])
            continue
        ids = sorted(i["source"] for i in items)
        out.append(dict(items[0], key="panel-error:" + "+".join(ids), source=ids[0], sources=ids,
                        text="%d dashboard panels failed to load (%s): %s" % (len(ids), ", ".join(ids), err)))
    return out


def _warn(key, msg):
    if time.time() - _last_warn.get(key, 0) > 60:      # at most one log line a minute per problem
        _last_warn[key] = time.time()
        _cfg["log"]("feed: " + msg)


def _call_feed(mod):
    box = {}

    def go():
        try:
            box["v"] = mod.feed() or {}
        except Exception:
            box["e"] = traceback.format_exc().strip().splitlines()[-1]

    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(FEED_TIMEOUT)
    if th.is_alive():
        return None, "feed() timed out after %.0f s" % FEED_TIMEOUT
    if "e" in box:
        return None, box["e"]
    return box["v"], None


def _alert(pid, a):
    if isinstance(a, str):
        a = {"level": "warn", "text": a}
    text = str(a.get("text", "")).strip()
    if not text:
        return None
    key = a.get("key") or "%s:%s" % (pid, hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:8])
    lvl = a.get("level") if a.get("level") in LEVELS else "warn"
    out = {"key": key, "level": lvl, "text": text, "source": pid, "link": a.get("link")}
    if a.get("tier") in TIER_RANK:
        out["tier"] = a["tier"]
    if a.get("error"):
        out["error"] = a["error"]
    if a.get("detail"):                          # the technical part of a short text (30 Dec 2026)
        out["detail"] = str(a["detail"])
    return out


def _safe_run(pid):
    try:
        return _cfg["run"](pid)
    except Exception:
        return None


def _compute():
    t0 = time.time()
    alerts, services, tasks, quick = {}, [], [], []
    metrics, conflicts, pinfo = {}, [], {}
    plist = _cfg["load"]()
    # Panels without feed() are run through their normal get() (cached per panel). Run those in parallel so a cold start is
    # as slow as the slowest panel, not the sum of all of them.
    legacy = [p["id"] for p in plist if not p["err"] and p["mod"] is not None and not callable(getattr(p["mod"], "feed", None))]
    if len(legacy) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=8) as ex:
            list(ex.map(lambda pid: _safe_run(pid), legacy))
    # 21 Nov 2026: call every panel's feed() at the same time; one after another they added up to about 13 s on a cold start
    feeders = [p for p in plist if not p["err"] and p["mod"] is not None and callable(getattr(p["mod"], "feed", None))]
    fed = {}
    if feeders:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(16, len(feeders))) as ex:
            futs = {p["id"]: ex.submit(_call_feed, p["mod"]) for p in feeders}
            for pid, fu in futs.items():
                fed[pid] = fu.result()
    for p in plist:
        pid, mod = p["id"], p["mod"]
        info = {"age": 0, "ms": 0, "error": None, "mode": "none"}
        pinfo[pid] = info
        t1 = time.time()
        got = []
        if p["err"]:
            info["error"] = str(p["err"]).strip().splitlines()[-1]
            got.append({"key": "panel-error:" + pid, "level": "bad", "error": info["error"],
                        "text": "Dashboard panel '%s' failed to load: %s" % (pid, info["error"])})
        elif mod is not None and callable(getattr(mod, "feed", None)):
            info["mode"] = "feed"
            f, err = fed.get(pid) or (None, "feed() was not called")
            if err:
                info["error"] = err
                _warn("feed:" + pid, "panel %s: %s" % (pid, err))
            else:
                got.extend(f.get("alerts") or [])
                services.extend(dict(s, source=pid) for s in (f.get("services") or []))
                tasks.extend(dict(t, source=t.get("source") or pid) for t in (f.get("tasks") or []))
                quick.extend(dict(q, panel=pid) for q in (f.get("quick") or []))
                for name, val in (f.get("metrics") or {}).items():
                    if name in metrics:
                        conflicts.append({"metric": name, "owners": [metrics[name]["owner"], pid]})
                        _warn("metric:" + name, "metric '%s' published by both %s and %s" % (name, metrics[name]["owner"], pid))
                    else:
                        metrics[name] = {"value": val, "owner": pid}
        else:
            info["mode"] = "get"
            try:
                res = _cfg["run"](pid) or {}
                got.extend(res.get("alerts") or [])
                info["age"] = int(max(0, time.time() - (res.get("updated") or time.time())))
            except Exception:
                info["error"] = traceback.format_exc().strip().splitlines()[-1]
        for a in got:
            n = _alert(pid, a)
            if n and (n["key"] not in alerts or LEVELS[n["level"]] > LEVELS[alerts[n["key"]]["level"]]):
                alerts[n["key"]] = n
        info["ms"] = int((time.time() - t1) * 1000)
    try:
        pages = _cfg["pages"]() or {}
    except Exception:
        pages = {}
    ev = _merge_panel_errors(list(alerts.values()))
    for a in ev:
        a["tier"] = _tier(a, pages)
    ev.sort(key=lambda a: (TIER_RANK[a["tier"]], -LEVELS[a["level"]], a["source"], a["text"]))
    real = [a for a in ev if a["tier"] != "tooling"]          # the headline, badges and dots never count the dashboard's own wiring
    bad = sum(1 for a in real if a["level"] == "bad")
    warn = sum(1 for a in real if a["level"] == "warn")
    tiers = {t: sum(1 for a in ev if a["tier"] == t) for t in TIERS}
    tasks.sort(key=lambda t: TASK_RANK.get(t.get("state"), 9))

    def worst(*sources):
        lv = [LEVELS[a["level"]] for a in real if a["source"] in sources]
        return "bad" if 2 in lv else "warn" if 1 in lv else "ok"

    down = [s["name"] for s in services if s.get("state") == "down" and s.get("tone") != "muted"]
    if down:
        sentence = "%s is down." % down[0] if len(down) == 1 else "%d services are down." % len(down)
    elif bad + warn:
        sentence = "1 thing needs attention." if bad + warn == 1 else "%d things need attention." % (bad + warn)
    else:
        sentence = "Everything is running."
    return {"t": time.time(), "age": 0, "ms": int((time.time() - t0) * 1000),
            "health": {"state": "bad" if bad else "warn" if warn else "ok", "bad": bad, "warn": warn, "sentence": sentence,
                       "tiers": tiers, "tooling": tiers["tooling"]},
            "badges": {"tasks": sum(1 for t in tasks if t.get("state") in ("running", "waiting")),
                       "stuck": sum(1 for t in tasks if t.get("state") == "stale"),
                       "events": bad + warn, "navidrome": worst("navidrome"),
                       "server": worst("serverhealth", "laptop", "server_power")},
            "services": services, "tasks": tasks, "events": ev, "metrics": metrics,
            "metric_conflicts": conflicts, "quick": quick, "panels": pinfo}


def _refresh():
    with _lock:
        _state["busy"] = True
        try:
            snap = _compute()
            _state.update(snap=snap, t=time.time())
            _state["computes"] += 1
            return snap
        finally:
            _state["busy"] = False


def _kick():
    """Refresh in the background unless a refresh is already running."""
    if _state["busy"] or _lock.locked():
        return
    def go():
        try:
            _refresh()
        except Exception:
            _cfg["log"]("feed refresh error: " + traceback.format_exc().splitlines()[-1])
    threading.Thread(target=go, daemon=True).start()


def _start_worker():
    if _state["worker"] is None:
        _state["worker"] = threading.Thread(target=_worker, daemon=True)
        _state["worker"].start()


def prewarm():
    """Called once at server start: compute the first view in the background so nobody waits for it."""
    _start_worker()
    _kick()


def _worker():
    while True:
        time.sleep(5)
        try:
            watching = time.time() - _state["last_req"] < IDLE_S
            if watching:
                _state["idle_logged"] = False
                if time.time() - _state["t"] >= PERIOD:
                    _refresh()
            else:
                if not _state["idle_logged"] and _state["last_req"]:
                    _state["idle_logged"] = True
                    _cfg["log"]("feed worker idle: no /api/feed request for %d s, refreshing every %d s until someone looks" % (IDLE_S, IDLE_PERIOD))
                if time.time() - _state["t"] >= IDLE_PERIOD:
                    _refresh()
        except Exception:
            _cfg["log"]("feed worker error: " + traceback.format_exc().splitlines()[-1])


def snapshot():
    """Called by GET /api/feed. Marks the app as watched, starts the worker once, returns the cached view."""
    _state["last_req"] = time.time()
    _start_worker()
    if _state["snap"] is None:
        _refresh()                     # nothing computed yet (prewarm normally covers this): wait once
    elif time.time() - _state["t"] > max(PERIOD * 2, CACHE_S):
        _kick()                        # 21 Nov 2026: serve the last view now and refresh behind it; the page shows its age
    snap = dict(_state["snap"])
    snap["age"] = int(time.time() - _state["t"])
    snap["refreshing"] = bool(_state["busy"])
    try:                                           # Phase 6: the journal's open time is the Live 'since', and the last 20 rows ride along
        import events_journal as EJ
        op = EJ.open_times()
        snap["events"] = [dict(e, t=op.get(e["key"], e.get("t"))) for e in snap.get("events", [])]
        snap["journal"] = EJ.recent(20)
    except Exception:
        snap.setdefault("journal", [])
    return snap


def status():
    return {"computes": _state["computes"], "last_req_age": int(time.time() - _state["last_req"]) if _state["last_req"] else None,
            "watching": time.time() - _state["last_req"] < IDLE_S}
