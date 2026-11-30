import importlib.util
import re
import statistics
import time
import common as c

ID = "model_bench"
TITLE = "Model bench (every reachable model, one fixed suite)"
ORDER = 13
TTL = 10
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "workbench", "models", "main", "cpu"   # UI-01 (20 Nov 2026): a tool, not a permanent view

B = c.NAV / "model-bench"


def _fmt(x, nd=2):
    return "-" if x is None else ("%.*f" % (nd, x))


def _dur(sec):
    sec = max(0, int(sec))
    if sec < 90:
        return "%d s" % sec
    m = round(sec / 60)
    return "%d min" % m if m < 90 else "%d h %02d min" % (m // 60, m % 60)


_T = {"mt": None, "tasks": []}
_PROC = {"t": 0.0, "v": set()}
LANES = (("server", "Server (this PC)"), ("laptop", "Laptop (pizza)"), ("freellm", "FreeLLMAPI (cloud)"))


def _tasks():
    """(id, version, needs) of the current suite, read from model-bench\\tasks.py (cached by mtime)."""
    p = B / "tasks.py"
    try:
        mt = p.stat().st_mtime
        if _T["mt"] != mt:
            s = importlib.util.spec_from_file_location("bench_tasks_panel", str(p))
            m = importlib.util.module_from_spec(s)
            s.loader.exec_module(m)
            _T["tasks"] = [(t.id, t.ver, t.needs) for t in m.all_tasks()]
            _T["mt"] = mt
    except Exception:
        pass
    return _T["tasks"]


def _active_sources():
    """Sources (freellm, server, laptop) that a running 'bench.py run' process is working on. Checked at most every 30 s."""
    if time.time() - _PROC["t"] < 30:
        return _PROC["v"]
    out = c.ps(r"Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'bench\.py\s+run' } | ForEach-Object { $_.CommandLine }", 20)
    srcs = set()
    for line in out.splitlines():
        m = re.search(r"--source\s+([a-z,]+)", line)
        srcs |= set(m.group(1).split(",")) if m else {"freellm"}
    _PROC["t"], _PROC["v"] = time.time(), srcs
    return srcs


def _progress(rows):
    """-> (table_rows, overall_eta_seconds or None, any_running). Remaining work = tasks without a finished row; for local models an answer cut
    off by the token limit counts as unfinished (the current runs use --retry-truncated). ETA = pending calls x observed seconds per call."""
    tasks = _tasks()
    if not tasks:
        return [], None, False
    now = time.time()
    ver = {i: v for i, v, n in tasks}
    vis = {i for i, v, n in tasks if n == "vision"}
    latest, skip, seen = {}, {}, set()
    for r in rows:
        if r.get("task") == "_model":
            if r.get("status") == "skipped":
                skip[(r["source"], r["model"])] = r.get("note", "")
            seen.add((r["source"], r["model"]))
            continue
        seen.add((r["source"], r["model"]))
        if r.get("task") in ver and r.get("ver") == ver[r["task"]]:
            latest[(r["source"], r["model"], r["task"])] = r
    # start of the newest run per source (from "HH:MM:SS run start: ... sources a,b" lines): a local answer cut off by the token limit before that
    # start is waiting for a retry; one cut off during or after it has had its second chance
    start = {}
    for ln in (c.read_lines(B / "bench.log") or [])[-4000:]:
        mm = re.match(r"(\d\d):(\d\d):(\d\d) run start: .* sources (\S+)", ln)
        if mm:
            t = time.localtime(now)
            ep = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, int(mm.group(1)), int(mm.group(2)), int(mm.group(3)), 0, 0, -1))
            if ep > now + 60:
                ep -= 86400
            for s in mm.group(4).split(","):
                start[s] = ep
    pend, secs, lastrow = {}, {}, {}
    for src, mod in seen:
        note = skip.get((src, mod), "")
        if "over the laptop cap" in note or "same id also exists" in note:
            continue
        mine = {t: latest[(src, mod, t)] for t in ver if (src, mod, t) in latest}
        vdead = any(r.get("status") == "unsupported" for r in mine.values())
        # a local model that finished every text task and never got a vision row is a text-only model (the runner skips vision for those)
        if src != "freellm" and not any(t in mine for t in vis) and sum(1 for t in mine if t not in vis and mine[t].get("status") in ("ok", "unsupported")) >= len(ver) - len(vis):
            vdead = True
        if mine and len(mine) >= 3 and all(r.get("status") == "error" for r in mine.values()):
            continue  # never answered: not part of the queue
        todo = []
        for t, _, _ in tasks:
            r = mine.get(t)
            fin = r is not None and (r["status"] in ("ok", "unsupported") or (r["status"] == "truncated" and (src == "freellm" or r.get("ts", 0) >= start.get(src, 0))))
            if fin or (t in vis and vdead):
                continue
            todo.append(t)
        if todo:
            pend[(src, mod)] = todo
        ss = [r["secs"] for r in mine.values() if r.get("secs") and r.get("status") in ("ok", "truncated", "error")]
        if ss:
            secs[(src, mod)] = statistics.mean(ss)
    for r in rows:
        if r.get("task") != "_model" and r.get("ts"):
            if r["source"] not in lastrow or r["ts"] > lastrow[r["source"]]["ts"]:
                lastrow[r["source"]] = r
    active = _active_sources()
    out, etas = [], []
    for src, label in LANES:
        mine = {k: v for k, v in pend.items() if k[0] == src}
        n_calls = sum(len(v) for v in mine.values())
        run = src in active
        lr = lastrow.get(src)
        state = ("running" if run else ("done" if not n_calls else "stopped (%d calls waiting)" % n_calls))
        now_txt, task_txt, eta, pace = "-", "-", None, "-"
        if src == "freellm":
            recent = [r for r in rows if r.get("source") == "freellm" and r.get("task") != "_model" and now - r.get("ts", 0) <= 1200]
            act = {r["model"] for r in recent if now - r["ts"] <= 300}
            if run:
                now_txt = "%d models in flight" % len(act) if act else "waiting on rate limits"
                if act:
                    task_txt = ", ".join(sorted(act)[:3]) + (" ..." if len(act) > 3 else "")
            if len(recent) >= 5:
                rate = len(recent) / 20.0
                pace = "%.1f calls/min (20 min)" % rate
                eta = n_calls / rate * 60 if n_calls else 0
        else:
            cur = lr["model"] if lr and (src, lr["model"]) in mine else None
            if run:
                if cur:
                    now_txt = cur
                    task_txt = "%s (%d of %d left), in flight %s" % (mine[(src, cur)][0], len(mine[(src, cur)]), len(tasks), _dur(now - lr["ts"]))
                elif mine:
                    now_txt = "loading next: " + sorted(mine, key=lambda k: (secs.get(k, 1e9)))[0][1]
            lane_mean = statistics.mean([v for (s, m), v in secs.items() if s == src]) if any(s == src for s, m in secs) else 60.0
            eta = sum(len(v) * secs.get(k, lane_mean) for k, v in mine.items())
            pace = "%s per call (avg)" % _dur(lane_mean)
        if run and eta:
            etas.append(eta)
        out.append([label, {"v": state, "tone": "warn" if run else ("ok" if not n_calls else None)}, now_txt, task_txt,
                    "%d calls, %d models" % (n_calls, len(mine)), pace,
                    ("%s (about %s)" % (_dur(eta), time.strftime("%H:%M", time.localtime(now + eta)))) if (eta and run) else ("-" if not n_calls else "not running")])
    return out, (max(etas) if etas else None), bool(active)


def get():
    if not (B / "results.jsonl").exists():
        return {"status": "info", "summary": "No bench results yet. Run: python model-bench\\bench.py run --source freellm,server,laptop",
                "blocks": [{"type": "text", "text": "Tests every FreeLLMAPI, server and laptop model on 18 code-graded tasks (json, format, reasoning, code, long context, vision)."}]}
    now = time.time()
    st = c.read_json(B / "status.json", {}) or {}
    rows = c.read_jsonl(B / "results.jsonl") or []
    lb = c.read_json(B / "leaderboard.json", []) or []
    lanes = st.get("lanes") or {}
    upd = c.file_age(B / "bench.log")
    running = bool(lanes) and not all(l.get("finished") for l in lanes.values()) and upd is not None and upd < 900
    alerts = []
    if lanes and not all(l.get("finished") for l in lanes.values()) and not running:
        alerts.append({"level": "warn", "text": "Model bench: marked running but the log is silent for %s (the runner may have died)" % c.ago(upd or 0)})

    done = [r for r in rows if r.get("task") != "_model"]
    n_models = len({(r["source"], r["model"]) for r in done})
    by_src = {}
    for r in done:
        by_src.setdefault(r["source"], set()).add(r["model"])
    skipped = {}
    for r in rows:
        if r.get("task") == "_model" and r.get("status") == "skipped":
            skipped[(r["source"], r["model"])] = r.get("note", "")
    unfinished = [k for k in skipped if any(d["source"] == k[0] and d["model"] == k[1] and d.get("cov", 0) < 0.999 for d in lb)]

    items = [c.stat("State", "running" if running else "idle", c.ago(upd) + " since last log line" if upd is not None else None, "warn" if running else None),
             c.stat("Models with results", str(n_models), ", ".join("%s %d" % (k, len(v)) for k, v in sorted(by_src.items()))),
             c.stat("Result rows", str(len(done)), "%d ok" % sum(1 for r in done if r.get("status") == "ok")),
             c.stat("Waiting to resume", str(len(unfinished)), "rate limited, time budget or laptop gone" if unfinished else None, "warn" if unfinished else None)]
    for name, l in sorted(lanes.items()):
        if isinstance(l, dict) and l.get("total") is not None:
            items.append(c.stat(name + " lane", "%s of %s" % (l.get("done", 0), l["total"]), "finished" if l.get("finished") else (l.get("current") or "running")))
    blocks = [{"type": "stats", "items": items}]
    try:
        prog, eta_all, any_run = _progress(rows)
    except Exception as e:
        prog, eta_all, any_run = [], None, False
        alerts.append({"level": "warn", "text": "Model bench progress could not be computed: %s" % e})
    if prog:
        if any_run:
            items.insert(0, c.stat("All done in", _dur(eta_all) if eta_all else "unknown", "about %s (estimate)" % time.strftime("%H:%M", time.localtime(now + eta_all)) if eta_all else "still measuring pace", "warn"))
        blocks.append({"type": "table", "title": "Progress by machine (estimates from the speed so far; slow models and rate limits move them)",
                       "cols": ["Machine", "State", "Testing now", "Task / detail", "Left", "Pace", "Finishes in"], "rows": prog})

    ranked = [d for d in lb if d.get("scores", {}).get("overall") is not None and d.get("cov", 0) >= 0.75]
    if ranked:
        def best(p, pool=ranked):
            cand = [d for d in pool if p in d.get("scores", {})]
            return max(cand, key=lambda d: d["scores"][p], default=None)
        tiles = []
        for label, p, pool in (("Overall", "overall", ranked), ("Coding", "coding", ranked), ("Tagging", "tagging", ranked), ("Reasoning", "reasoning", ranked),
                               ("Vision", "vision", [d for d in lb if "vision" in d.get("scores", {})])):
            b = best(p, pool)
            if b:
                tiles.append({"label": label, "value": b["model"], "sub": "%s, %.2f" % (b["source"], b["scores"][p])})
        for src in ("server", "laptop"):
            b = best("overall", [d for d in ranked if d["source"] == src])
            if b:
                tiles.append({"label": "Best " + src, "value": b["model"], "sub": "%.2f, %s s/call" % (b["scores"]["overall"], _fmt(b.get("secs"), 1))})
        if tiles:
            blocks.append({"type": "tiles", "title": "Best for", "items": tiles})
        top = sorted(ranked, key=lambda d: -d["scores"]["overall"])[:15]
        cols = ["json", "format", "reasoning", "code", "longctx", "vision"]
        blocks.append({"type": "table", "title": "Overall ranking (top 15 of %d ranked; refreshed when a run ends)" % len(ranked),
                       "cols": ["#", "Model", "Source", "Overall"] + cols + ["s/call"],
                       "rows": [[i, d["model"], d["source"], {"v": _fmt(d["scores"]["overall"]), "tone": "ok" if d["scores"]["overall"] >= 0.9 else None}]
                                + [_fmt(d["cats"].get(k)) for k in cols] + [_fmt(d.get("secs"), 1)] for i, d in enumerate(top, 1)]})
        for src in ("server", "laptop"):
            pool = sorted([d for d in ranked if d["source"] == src], key=lambda d: -d["scores"]["overall"])
            if pool:
                blocks.append({"type": "table", "title": src.capitalize() + " models",
                               "cols": ["#", "Model", "Overall"] + cols + ["s/call"],
                               "rows": [[i, d["model"], _fmt(d["scores"]["overall"])] + [_fmt(d["cats"].get(k)) for k in cols] + [_fmt(d.get("secs"), 1)] for i, d in enumerate(pool, 1)]})
    else:
        blocks.append({"type": "text", "text": "No leaderboard yet: it is written when a run finishes (or run `python model-bench\\bench.py report`)."})

    log = c.read_lines(B / "bench.log") or []
    if log:
        blocks.append({"type": "list", "title": "Latest log", "items": [x[:200] for x in log[-8:]][::-1]})
    links = [dict(c.stat(lbl, "open", None), path=str(B / f)) for lbl, f in (("Leaderboard", "leaderboard.md"), ("Folder", ""), ("Log", "bench.log"), ("Raw answers", "raw"))]
    blocks.append({"type": "stats", "title": "Results (resume: python bench.py run --source freellm,server,laptop; laptop needs wall power)", "items": links})
    return {"status": "warn" if alerts else ("info" if running else "ok"),
            "summary": ("running, " if running else "") + "%d models scored" % n_models + ("; best %s %.2f" % (max(ranked, key=lambda d: d["scores"]["overall"])["model"], max(d["scores"]["overall"] for d in ranked)) if ranked else ""),
            "alerts": alerts, "blocks": blocks}


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import feedkit as fk
    out = {"alerts": [], "tasks": []}
    st = c.read_json(B / "status.json", {}) or {}
    lanes = {k: l for k, l in (st.get("lanes") or {}).items() if isinstance(l, dict)}
    upd = c.file_age(B / "bench.log")
    if lanes and not all(l.get("finished") for l in lanes.values()) and upd is not None:
        running = upd < 900
        counted = [l for l in lanes.values() if l.get("total") is not None]
        out["tasks"].append(fk.task("model-bench", "Model bench", "project", "running" if running else "stale",
                                    sum(l.get("done", 0) for l in counted) if counted else None, sum(l.get("total", 0) for l in counted) if counted else None,
                                    None, ", ".join("%s: %s" % (k, l.get("current") or "working") for k, l in sorted(lanes.items()) if not l.get("finished"))[:90],
                                    "#/workbench/models", upd))
        if not running:
            out["alerts"].append({"key": "model-bench-silent", "level": "warn", "link": "#/workbench/models",
                                  "text": "Model bench: marked running, but its log was last written %s (the runner may have died)" % c.ago(upd)})
    return out
