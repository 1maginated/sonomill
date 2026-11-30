import time
import common as c

ID = "design_lab"
TITLE = "Design lab (pins -> design language -> CSS candidates)"
ORDER = 12
TTL = 5
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "workbench", "design", "main", "flask-conical"   # UI-01 (20 Nov 2026): shelved 16 Nov, kept on the Workbench

LAB = c.NAV / "dashboard" / "_dev" / "design-lab"


def _dur(sec):
    sec = max(0, int(sec))
    if sec < 90:
        return "%d s" % sec
    m = round(sec / 60)
    return "%d min" % m if m < 90 else "%d h %02d min" % (m // 60, m % 60)


def get():
    st = c.read_json(LAB / "status.json", None)
    if not st:
        return {"status": "info", "summary": "No design run yet. Start one with: python dashboard\\_dev\\design_lab.py",
                "blocks": [{"type": "text", "text": "Pipeline: prepare pins and measure the palette, vision analysis of every image, synthesis into a design language, CSS candidates, screenshots, vision review, one revision. Nothing is applied to the live dashboard."}]}
    now = time.time()
    age = now - st.get("updated", now)
    state = st.get("state", "?")
    alerts = []
    stale = state == "running" and age > 900
    if stale:
        alerts.append({"level": "warn", "text": "Design lab: no update for %s while marked running (the runner may have died)" % _dur(age)})
    if state == "error":
        alerts.append({"level": "bad", "text": "Design lab stopped: %s" % st.get("error", "")})
    stages = st.get("stages", [])
    n_done = sum(1 for s in stages if s["state"] in ("done", "skipped"))
    cur = next((s for s in stages if s["state"] == "running"), None)
    el = (st.get("ended") or now) - st.get("started", now)
    tone = {"done": "ok", "error": "bad"}.get(state, "warn" if stale else None)
    cands = st.get("candidates") or []
    best = max((x for x in cands if x.get("score")), key=lambda x: x["score"], default=None)
    items = [c.stat("State", "stopped (no heartbeat)" if stale else state, c.ago(age) if state == "running" else None, tone),
             c.stat("Stage", (cur["title"] if cur else ("finished" if state == "done" else "-")), (cur or {}).get("detail") or None),
             c.stat("Elapsed", _dur(el), "run " + str(st.get("run", ""))),
             c.stat("Candidates", "%d passed / %d" % (sum(1 for x in cands if x.get("status") == "pass"), len(cands)) if cands else "-", None),
             c.stat("Best score", "%s (%s)" % (best["score"], best["name"]) if best else "-", "fidelity x legibility x polish, 0 to 10" if best else None)]
    blocks = [{"type": "stats", "items": items},
              {"type": "bars", "items": [{"label": "stages", "value": n_done, "max": max(1, len(stages)), "text": "%d of %d" % (n_done, len(stages))}]}]
    rows = []
    for s in stages:
        t = None
        if s.get("started"):
            t = _dur((s.get("ended") or now) - s["started"])
        sub = ""
        if s.get("total"):
            sub = " (%s/%s)" % (s.get("done", 0), s["total"])
        stt = s["state"] + (sub if s["state"] == "running" else "")
        rows.append([s["title"], {"v": stt, "tone": {"done": "ok", "failed": "bad", "running": "warn"}.get(s["state"])}, s.get("model") or "", (s.get("detail") or "")[:110], t or ""])
    blocks.append({"type": "table", "title": "Stages", "cols": ["Stage", "State", "Model", "Detail", "Time"], "rows": rows})
    if cands:
        blocks.append({"type": "table", "title": "Candidates", "cols": ["Name", "Validator", "Coder", "Score", "Fidelity", "Legibility", "Polish"],
                       "rows": [[x["name"], {"v": x["status"], "tone": "ok" if x["status"] == "pass" else "bad"}, x.get("model", ""), x.get("score", ""), x.get("fid", ""), x.get("leg", ""), x.get("pol", "")] for x in cands]})
    out = st.get("outputs") or {}
    links = []
    for label, key in (("Run folder", "folder"), ("Design language (md)", "spec_md"), ("Best candidate", "best"), ("Summary", "summary")):
        if out.get(key):
            links.append(dict(c.stat(label, "open", None), path=out[key]))
    if links:
        blocks.append({"type": "stats", "title": "Results (click to browse; nothing is applied to the live dashboard)", "items": links})
    ev = st.get("events") or []
    if ev:
        blocks.append({"type": "list", "title": "Latest events", "items": ["%s  %s" % (time.strftime("%H:%M:%S", time.localtime(e["t"])), e["msg"][:200]) for e in reversed(ev[-8:])]})
    summary = "%s: stage %d of %d" % (state, min(n_done + (1 if cur else 0), len(stages)), len(stages)) if state == "running" else \
        ("finished, best candidate %s" % (best["name"] if best else "?") if state == "done" else "stopped")
    return {"status": "bad" if state == "error" else ("warn" if stale else ("ok" if state == "done" else "info")), "summary": summary, "alerts": alerts, "blocks": blocks}


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import feedkit as fk
    res = fk.sync("design_lab.get", get, 5)
    out = {"alerts": fk.alerts_from(ID, res, "#/workbench/design", rename=[("stopped", "design-lab-error"), ("no update for", "design-lab-silent")]), "tasks": []}
    st = c.read_json(LAB / "status.json", None)
    if st:
        now = time.time()
        age = now - st.get("updated", now)
        stages = st.get("stages", [])
        n_done = sum(1 for s in stages if s["state"] in ("done", "skipped"))
        cur = next((s for s in stages if s["state"] == "running"), None)
        state = {"running": "stale" if age > 900 else "running"}.get(st.get("state"))
        if st.get("state") == "done" and st.get("ended") and now - st["ended"] < 86400:
            state = "done"
        if state:
            out["tasks"].append(fk.task("design-lab", "Design lab", "project", state, n_done, len(stages) or None,
                                        None, (cur or {}).get("title") or ("finished" if state == "done" else None), "#/workbench/design", age))
    return out
