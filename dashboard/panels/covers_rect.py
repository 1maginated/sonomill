import importlib.util, os
from datetime import datetime
import common as c

ID = "covers_rect"
TITLE = "Rect outpaints (reviewed boxes; results in gemini\\rect-out, nothing applied)"
ORDER = 11
TTL = 10
PAGE, TAB, SLOT, ICON = "workbench", "covers", "main", "image"   # UI-01 (20 Nov 2026): trial panels live on the Workbench
SEGMENT = "rect outpaint"

RUN_FROM = "2026-11-18T00:25:00"   # this run's first log event; run-log.jsonl is shared with every runner
G = c.COVERS / "gemini"
OUT = G / "rect-out"


def _ids():
    try:
        raw = open(G / "rect-outpaint-ids.txt", encoding="utf-8").read()
    except OSError:
        return []
    return [x.strip() for x in raw.replace(",", "\n").splitlines() if x.strip()]


def _dur(sec):
    sec = max(0, int(round(sec)))
    if sec < 90:
        return f"{sec} s"
    m = round(sec / 60)
    return f"{m} min" if m < 90 else f"{m // 60} h {m % 60:02d} min"


def _covers_panel():
    spec = importlib.util.spec_from_file_location("panel_covers_for_rect", os.path.join(os.path.dirname(__file__), "covers.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def _shape(b):
    w, h = b[2] - b[0], b[3] - b[1]
    return ("wide" if w > h else "tall"), f"{w}x{h}", w / h


def get():
    ids = _ids(); total = len(ids)
    if not total:
        return {"status": "ok", "summary": "no rect outpaint list", "blocks": [{"type": "text", "text": "No list found (gemini\\rect-outpaint-ids.txt)."}], "alerts": []}
    wl = (c.read_json(G / "rect-work-list.json", {}) or {}).get("outpaint") or {}
    blocks, alerts, status = [], [], "ok"
    metas = {}
    for i in ids:
        m = c.read_json(OUT / (i + ".json"), None)
        if m and (OUT / (i + ".png")).exists():
            metas[i] = m
    n = len(metas)
    st = c.read_json(c.COVERS / "run-status.json", {}) or {}
    log = c.read_jsonl(c.COVERS / "run-log.jsonl")
    mine = bool(st) and st.get("total") == total
    age = None; live = False
    if st:
        try:
            age = (datetime.now() - datetime.fromisoformat(st["ts"])).total_seconds()
        except Exception:
            pass
        live = mine and not st.get("final") and age is not None and age <= 300
    done = (st.get("done") or {}) if mine else {}
    est = None
    if live:
        try:
            est = _covers_panel()._estimate(st, log, st.get("gate") or {}, st.get("now") or {}, st.get("waiting") or 0)
        except Exception as e:
            alerts.append({"level": "warn", "text": f"rect outpaint time estimate failed: {type(e).__name__}: {e}"})
    state = "no run found" if not mine else ("runner live" if live else ("finished" if st.get("final") else "no heartbeat (runner not running?)"))
    left = ("~" + _dur((est["finish"] - datetime.now()).total_seconds()) + " to go") if (est and est.get("finish")) else None
    blocks.append({"type": "stats", "title": f"Rect outpaints ({total} covers, laptop from the front, server from the back)", "items": [
        dict(c.stat("Generated", f"{n} / {total}", left), path=str(OUT)),
        c.stat("This run (laptop / server)", f"{done.get('laptop', 0)} / {done.get('server', 0)}", None),
        c.stat("Waiting in queue", st.get("waiting", "-") if mine else "-", None),
        c.stat("Failed", len(st.get("failed") or []) if mine else 0, None, "bad" if (mine and st.get("failed")) else None),
        dict(c.stat("Status", state, c.ago(age) if age is not None else None), path=str(c.COVERS / "run-log.jsonl"))]})
    blocks.append({"type": "bars", "items": [{"label": "rect outpaints", "value": n, "max": total, "text": f"{n} of {total}", "path": str(OUT)}]})
    if mine and st.get("failed"):
        status = "bad"; alerts.append({"level": "bad", "text": f"rect outpaints: {len(st['failed'])} failed: " + ", ".join(map(str, st["failed"][:6]))})
    # what each machine is doing right now
    now = (st.get("now") or {}) if mine else {}
    since = (st.get("since") or {}) if mine else {}
    rows = []
    for w in ("laptop", "server"):
        i = now.get(w)
        g = ((st.get("gate") or {}).get(w) or {}) if mine else {}
        gate = "open" if g.get("open") else ("closed: " + ("; ".join(g.get("why_not") or []) or "closed") if g else "-")
        if g.get("open") and g.get("why_not"):
            gate = "open (note: " + "; ".join(g["why_not"]) + ")"
        if i and i in wl:
            o, dim, a = _shape(wl[i]["box"])
            el = _dur((datetime.now() - datetime.fromisoformat(since[w])).total_seconds()) if since.get(w) else "-"
            rows.append([w, i, f"{o} {dim} (ratio {a:.2f})", wl[i].get("source", "-"), el, gate])
        else:
            rows.append([w, i or "idle", "-", "-", "-", gate])
    blocks.append({"type": "table", "title": "Right now", "cols": ["Machine", "Cover", "Reviewed box", "Pick from", "Running for", "Gate"], "rows": rows})
    if est and est.get("rows"):
        blocks.append({"type": "table", "title": "Timing (from this machine's usual speed)", "cols": ["Machine", "Cover", "Started", "Elapsed", "Usual time", "Left", "Done about"], "rows": est["rows"]})
    if (c.COVERS / "STOP").exists():
        blocks.append({"type": "text", "text": "STOP file present: the runner finishes the cover in flight and then exits."})
    if (c.COVERS / "SERVER_HOLD").exists():
        blocks.append({"type": "text", "text": "SERVER_HOLD present: the server lane is paused by another job."})
    # live event feed
    ev = [e for e in log if str(e.get("ts", "")) >= RUN_FROM][-14:][::-1]
    if ev:
        er = []
        for e in ev:
            extra = ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("ts", "who", "event", "why") and v not in ("", None, {}, []))
            er.append([str(e.get("ts", ""))[11:19], e.get("who", "-"), e.get("event", "-"), " ".join(x for x in (str(e.get("why") or ""), extra) if x)[:140]])
        blocks.append({"type": "table", "title": "Latest events (newest first)", "cols": ["Time", "Machine", "Event", "Detail"], "rows": er})
    # finished covers, with a check that the reviewed box was the one used
    fin = []; mism = 0
    for i in ids:
        m = metas.get(i)
        if not m:
            continue
        rb = wl.get(i, {}).get("box")
        tb = m.get("trim_box")
        ok = "yes" if (rb and tb and [int(v) for v in tb] == [int(v) for v in rb]) else "NO"
        if ok == "NO":
            mism += 1
        o = _shape(rb)[0] if rb else "-"
        fin.append([i, o, m.get("backend", "-"), f"{m.get('total_secs', 0):.0f} s", m.get("rule", "-"), m.get("edge_lum", "-"),
                    "yes" if m.get("caption") else "no", len(m.get("overlays") or []), ok])
    if mism:
        status = "bad" if status == "ok" else status
        alerts.append({"level": "bad", "text": f"rect outpaints: {mism} finished cover(s) did NOT use the reviewed box"})
    if fin:
        blocks.append({"type": "table", "title": "Finished (newest last)", "cols": ["Cover", "Shape", "Machine", "Time", "Rule", "Edge lum", "Caption", "Overlays", "Used reviewed box"], "rows": fin[-40:]})
    blocks.append({"type": "text", "text": "Results go to gemini\\rect-out and gemini\\rect-raw only. The live covers\\out folder and every music file are untouched; nothing here is applied."})
    return {"status": status, "summary": f"rect outpaints {n}/{total}", "blocks": blocks, "alerts": alerts}


def feed():
    import feedkit as fk
    res = fk.sync("covers_rect.get", get, 10)
    out = {"alerts": fk.alerts_from(ID, res, "#/workbench/covers"), "tasks": []}
    ids = _ids()
    st = c.read_json(c.COVERS / "run-status.json", {}) or {}
    if not ids or not st or st.get("total") != len(ids):
        return out
    try:
        age = (datetime.now() - datetime.fromisoformat(st["ts"])).total_seconds()
    except Exception:
        age = None
    nowrun, gates = st.get("now") or {}, st.get("gate") or {}
    working = any(nowrun.values()) or any((g or {}).get("open") for g in gates.values())
    state = fk.run_state(bool(st.get("final")), age, working, st.get("waiting") or 0)
    if not state:
        return out
    gen = len([i for i in ids if (OUT / (i + ".png")).exists()])
    out["tasks"].append(fk.task("covers-rect", "Rect outpaints", "navidrome", state, gen, len(ids), None,
                                "finished" if state == "done" else "laptop: %s, server: %s" % ("working" if nowrun.get("laptop") else "idle", "working" if nowrun.get("server") else "idle"),
                                "#/workbench/covers", age))
    return out
