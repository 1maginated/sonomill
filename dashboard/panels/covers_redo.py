import importlib.util, os, time
from datetime import datetime, timedelta
import common as c

ID = "covers_redo"
TITLE = "Covers redo (vision prompts + feathered paste; v5 = sharp prompt)"
ORDER = 11
TTL = 15
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "workbench", "covers", "main", "image"   # UI-01 (20 Nov 2026): trial panels live on the Workbench
SEGMENT = "Redo v5"

REDO = c.COVERS / "redo"
PROMPTS = REDO / "prompts"
OUT4 = c.COVERS / "out-v4"
OUT5 = c.COVERS / "out-v5"


def _ids():
    leave = {l.split("#")[0].strip() for l in c.read_lines(c.NAV / "covers-leave-as-is.txt")}
    try:
        held = [x for x in open(c.COVERS / "pick10" / "held-back.txt").read().split(",") if x]
    except OSError:
        held = []
    return [x for x in held if x and x not in leave]


def _files(folder, ext):
    try:
        return {f[:-len(ext)]: os.path.getmtime(os.path.join(folder, f)) for f in os.listdir(folder) if f.endswith(ext)}
    except OSError:
        return {}


def _dur(sec):
    sec = max(0, int(round(sec)))
    if sec < 90:
        return f"{sec} s"
    m = round(sec / 60)
    return f"{m} min" if m < 90 else f"{m // 60} h {m % 60:02d} min"


def _covers_panel():
    spec = importlib.util.spec_from_file_location("panel_covers_for_redo", os.path.join(os.path.dirname(__file__), "covers.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def _gen_step(tag, title, outdir, ids, gen, blocks, alerts):
    """One generation run (v4 or v5): stats, bar, in-progress table, gate notes. Returns 'ok' or 'bad'."""
    total = len(ids); status = "ok"
    st = c.read_json(c.COVERS / f"run-status-{tag}.json", {}) or {}
    log = c.read_jsonl(c.COVERS / f"run-log-{tag}.jsonl")
    if not st:
        blocks.append({"type": "text", "text": f"{title}: not started."})
        return status
    age = None
    try:
        age = (datetime.now() - datetime.fromisoformat(st["ts"])).total_seconds()
    except Exception:
        pass
    live = not st.get("final") and age is not None and age <= 300
    done = st.get("done") or {}
    est = None
    if live:
        try:
            est = _covers_panel()._estimate(st, log, st.get("gate") or {}, st.get("now") or {}, st.get("waiting") or 0)
        except Exception as e:
            alerts.append({"level": "warn", "text": f"Redo time estimate failed: {type(e).__name__}: {e}"})
    state = "runner live" if live else ("stopped / finished" if st.get("final") else "no heartbeat (runner not running?)")
    left = ("~" + _dur((est["finish"] - datetime.now()).total_seconds()) + " to go") if (est and est.get("finish")) else None
    blocks.append({"type": "stats", "title": title, "items": [
        dict(c.stat("Generated", f"{len(gen)} / {total}", left), path=str(outdir)),
        c.stat("This run (laptop / server)", f"{done.get('laptop', 0)} / {done.get('server', 0)}", None),
        c.stat("Failed", len(st.get("failed") or []), None, "bad" if st.get("failed") else None),
        dict(c.stat("Status", state, c.ago(age) if age is not None else None), path=str(c.COVERS / f"run-log-{tag}.jsonl"))]})
    blocks.append({"type": "bars", "items": [{"label": tag, "value": len(gen), "max": total, "text": f"{len(gen)} of {total}", "path": str(outdir)}]})
    if est and est.get("rows"):
        blocks.append({"type": "table", "title": f"In progress ({tag})", "cols": ["Machine", "Cover", "Started", "Elapsed", "Usual time", "Left", "Done about"], "rows": est["rows"]})
    if st.get("failed"):
        status = "bad"; alerts.append({"level": "bad", "text": f"Covers redo {tag}: {len(st['failed'])} failed"})
    if live:
        for w in ("laptop", "server"):
            g = (st.get("gate") or {}).get(w) or {}
            if g and not g.get("open"):
                blocks.append({"type": "text", "text": f"{w.capitalize()} gate closed: " + ("; ".join(g.get("why_not") or []) or "closed")})
    elif not st.get("final") and age is not None and age > 300:
        alerts.append({"level": "warn", "text": f"Covers redo {tag}: status file is {c.ago(age)} old and not final (runner may have died)"})
    return status


def get():
    ids = set(_ids()); total = len(ids)
    pr = {k: v for k, v in _files(PROMPTS, ".json").items() if k in ids}
    gen4 = {k: v for k, v in _files(OUT4, ".json").items() if k in ids}
    gen5 = {k: v for k, v in _files(OUT5, ".json").items() if k in ids}
    blocks, alerts, status = [], [], "ok"
    if not total:
        return {"status": "ok", "summary": "no redo list", "blocks": [{"type": "text", "text": "No held-back list found (pick10\\held-back.txt)."}], "alerts": []}
    now = time.time()
    best5 = len(gen5); v4only = len([k for k in gen4 if k not in gen5]); none = total - best5 - v4only
    blocks.append({"type": "stats", "title": "Best version per cover (nothing is applied to music files yet)", "items": [
        dict(c.stat("v5 (sharp prompt)", f"{best5} / {total}", "use these"), path=str(OUT5)),
        dict(c.stat("v4 only", v4only, "still to regen"), path=str(OUT4)),
        c.stat("Not generated", none, None),
        dict(c.stat("Last v5 cover", c.ago(now - max(gen5.values())) if gen5 else "-", None), path=str(c.COVERS / "run-log-v5.jsonl"))]})
    stop = (c.COVERS / "STOP").exists()
    if stop:
        blocks.append({"type": "text", "text": "STOP file present: runners finish the cover in flight and then exit."})
    s5 = _gen_step("v5", "Step 3: v5 regen (sharp prompt where the real edge is sharp)", OUT5, ids, gen5, blocks, alerts)
    s4 = _gen_step("v4", "Step 2: v4 generation (first pass, stopped at 65 of 121)", OUT4, ids, gen4, blocks, alerts)
    if "bad" in (s4, s5):
        status = "bad"
    recent = [t for t in pr.values() if now - t < 900]
    left_p = total - len(pr)
    blocks.append({"type": "stats", "title": "Step 1: vision-model prompts (finished)" if not left_p else "Step 1: vision-model prompts", "items": [
        dict(c.stat("Prompts written", f"{len(pr)} / {total}", None), path=str(PROMPTS)),
        dict(c.stat("Last prompt", c.ago(now - max(pr.values())) if pr else "-", None), path=str(REDO / "prompts.log"))]})
    failed = sum(1 for k in pr if "fail" in (c.read_json(PROMPTS / (k + ".json"), {}) or {}))
    if failed:
        blocks.append({"type": "text", "text": f"{failed} prompt(s) failed three times and use the generic prompt."})
    if left_p and recent:
        blocks.append({"type": "text", "text": f"Prompts still running: {left_p} left."})
    summary = f"v5 {best5}/{total}, v4 only {v4only}"
    return {"status": status, "summary": summary, "blocks": blocks, "alerts": alerts}


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import feedkit as fk
    res = fk.sync("covers_redo.get", get, 10)
    out = {"alerts": fk.alerts_from(ID, res, "#/workbench/covers"), "tasks": []}
    ids = set(_ids())
    for tag, outdir, title, prefix in (("v5", OUT5, "Covers redo v5 (sharp prompt)", "Step 3"), ("v4", OUT4, "Covers redo v4 (first pass)", "Step 2")):
        st = c.read_json(c.COVERS / ("run-status-%s.json" % tag), {}) or {}
        if not st or not ids:
            continue
        try:
            age = (datetime.now() - datetime.fromisoformat(st["ts"])).total_seconds()
        except Exception:
            age = None
        nowrun, gates = st.get("now") or {}, st.get("gate") or {}
        working = any(nowrun.values()) or any((g or {}).get("open") for g in gates.values())
        state = fk.run_state(bool(st.get("final")), age, working, st.get("waiting") or 0)
        if not state:
            continue
        gen = len([k for k in _files(outdir, ".json") if k in ids])
        left = None
        for b in (res or {}).get("blocks") or []:
            if b.get("type") == "stats" and str(b.get("title", "")).startswith(prefix):
                for i in b.get("items") or []:
                    if i.get("label") == "Generated" and i.get("sub"):
                        left = str(i["sub"]).replace(" to go", "")
        out["tasks"].append(fk.task("covers-redo-" + tag, title, "navidrome", state, gen, len(ids), left,
                                    "finished" if state == "done" else "laptop: %s, server: %s" % ("working" if nowrun.get("laptop") else "idle", "working" if nowrun.get("server") else "idle"),
                                    "#/workbench/covers", age))
    return out
