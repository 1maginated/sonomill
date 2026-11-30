import importlib.util, os, time
from datetime import datetime
import common as c

ID = "covers_v7"
TITLE = "Covers v7 pilot (Qwen-Image-Edit; results in v7pilot\\out, nothing applied)"
ORDER = 12
TTL = 15
PAGE, TAB, SLOT, ICON = "workbench", "covers", "main", "image"   # UI-01 (20 Nov 2026): trial panels live on the Workbench
SEGMENT = "v7 pilot"

PILOT = c.COVERS / "v7pilot"
OUT = PILOT / "out"


def _ids():
    try:
        raw = open(PILOT / "ids.txt", encoding="utf-8").read()
    except OSError:
        return []
    return [x.strip() for x in raw.replace(",", "\n").splitlines() if x.strip()]


def _groups():
    g = {}
    try:
        for i, l in enumerate(open(PILOT / "groups.tsv", encoding="utf-8")):
            p = l.rstrip("\n").split("\t")
            if i and len(p) > 1:
                g[p[0]] = p[1]
    except OSError:
        pass
    return g


def _dur(sec):
    sec = max(0, int(round(sec)))
    if sec < 90:
        return f"{sec} s"
    m = round(sec / 60)
    return f"{m} min" if m < 90 else f"{m // 60} h {m % 60:02d} min"


def _covers_panel():
    spec = importlib.util.spec_from_file_location("panel_covers_for_v7", os.path.join(os.path.dirname(__file__), "covers.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def get():
    ids = _ids(); total = len(ids)
    if not total:
        return {"status": "ok", "summary": "no v7 pilot", "blocks": [{"type": "text", "text": "No pilot list found (v7pilot\\ids.txt)."}], "alerts": []}
    groups = _groups(); blocks, alerts, status = [], [], "ok"
    metas = {}
    for i in ids:
        m = c.read_json(OUT / (i + ".json"), None)
        if m and (OUT / (i + ".png")).exists():
            metas[i] = m
    n = len(metas)
    st = c.read_json(c.COVERS / "run-status.json", {}) or {}
    log = c.read_jsonl(c.COVERS / "run-log.jsonl")
    # the runner's status file is shared with every runner; only trust it as the pilot's when it covers the pilot's size
    mine = bool(st) and st.get("total") == total
    age = None; live = False
    if mine:
        try:
            age = (datetime.now() - datetime.fromisoformat(st["ts"])).total_seconds()
        except Exception:
            pass
        live = not st.get("final") and age is not None and age <= 300
    done = (st.get("done") or {}) if mine else {}
    est = None
    if live:
        try:
            est = _covers_panel()._estimate(st, log, st.get("gate") or {}, st.get("now") or {}, st.get("waiting") or 0)
        except Exception as e:
            alerts.append({"level": "warn", "text": f"v7 pilot time estimate failed: {type(e).__name__}: {e}"})
    state = "no run found" if not mine else ("runner live" if live else ("finished" if st.get("final") else "no heartbeat (runner not running?)"))
    left = ("~" + _dur((est["finish"] - datetime.now()).total_seconds()) + " to go") if (est and est.get("finish")) else None
    blocks.append({"type": "stats", "title": "v7 pilot (20 covers; before/after sheet comes when they are done)", "items": [
        dict(c.stat("Generated", f"{n} / {total}", left), path=str(OUT)),
        c.stat("This run (laptop / server)", f"{done.get('laptop', 0)} / {done.get('server', 0)}", None),
        c.stat("Failed", len(st.get("failed") or []) if mine else 0, None, "bad" if (mine and st.get("failed")) else None),
        dict(c.stat("Status", state, c.ago(age) if age is not None else None), path=str(c.COVERS / "run-log.jsonl"))]})
    blocks.append({"type": "bars", "items": [{"label": "v7 pilot", "value": n, "max": total, "text": f"{n} of {total}", "path": str(OUT)}]})
    if mine and st.get("failed"):
        status = "bad"; alerts.append({"level": "bad", "text": f"v7 pilot: {len(st['failed'])} failed"})
    if est and est.get("rows"):
        blocks.append({"type": "table", "title": "In progress", "cols": ["Machine", "Cover", "Started", "Elapsed", "Usual time", "Left", "Done about"], "rows": est["rows"]})
    if live:
        for w in ("laptop", "server"):
            g = (st.get("gate") or {}).get(w) or {}
            if g and not g.get("open"):
                blocks.append({"type": "text", "text": f"{w.capitalize()} gate closed: " + ("; ".join(g.get("why_not") or []) or "closed")})
    elif mine and not st.get("final") and age is not None and age > 300:
        alerts.append({"level": "warn", "text": f"v7 pilot: status file is {c.ago(age)} old and not final (runner may have died)"})
    if (c.COVERS / "STOP").exists():
        blocks.append({"type": "text", "text": "STOP file present: the runner finishes the cover in flight and then exits."})
    rows = []
    for i in ids:
        m = metas.get(i)
        if not m:
            continue
        rows.append([i, groups.get(i, "-"), m.get("backend", "-"), f"{m.get('total_secs', 0):.0f} s", m.get("rule", "-"), m.get("edge_lum", "-"),
                     "yes" if m.get("caption") else "no", len(m.get("overlays") or []), m.get("bars", "-")])
    if rows:
        blocks.append({"type": "table", "title": "Finished pilot covers", "cols": ["Cover", "Group", "Machine", "Time", "Rule", "Edge lum", "Caption", "Overlays", "Bars"], "rows": rows})
    blocks.append({"type": "text", "text": "Pilot covers are not in the review page and are never applied to music files. Judge them on the before/after sheet in v7pilot\\sheet."})
    return {"status": status, "summary": f"v7 pilot {n}/{total}", "blocks": blocks, "alerts": alerts}


def feed():
    import feedkit as fk
    res = fk.sync("covers_v7.get", get, 10)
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
    out["tasks"].append(fk.task("covers-v7", "Covers v7 pilot", "navidrome", state, gen, len(ids), None,
                                "finished" if state == "done" else "laptop: %s, server: %s" % ("working" if nowrun.get("laptop") else "idle", "working" if nowrun.get("server") else "idle"),
                                "#/workbench/covers", age))
    return out
