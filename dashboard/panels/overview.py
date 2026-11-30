"""Project at a glance: a visual map of every area, project activity per day and a timeline built from the report. Read-only."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import importlib, os, sys


def _player_label():
    """30 Nov 2026 (section C): the "player_label" player switch; AmpSonic when the dashboard still runs an older sonopaths."""
    try:
        return _sp.player_switch("player_label")
    except Exception:
        return "AmpSonic"
sys.path.insert(0, str(_sp.NAV))
import project_state as ps

_mt = [0]


def _fresh():
    """Reload project_state.py when it changes, so edits take effect without restarting the dashboard."""
    try:
        m = os.stat(ps.__file__).st_mtime
    except OSError:
        return
    if _mt[0] and m != _mt[0]:
        importlib.reload(ps)
    _mt[0] = m

ID = "overview"
TITLE = "Project at a glance"
ORDER = 1
TTL = 60
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "project", "map", "main", "layout-dashboard"


def pct(a, b):
    return round(100 * a / b) if b else None


def tone_for(p, ok=90, warn=50):
    if p is None:
        return ""
    return "ok" if p >= ok else ("warn" if p >= warn else "bad")


def task_tone(t):
    if not t:
        return "bad"
    if t.get("state") == "Disabled":
        return "warn"
    return "ok" if t.get("result") in (0, 267009, 267011, None) else "bad"


def get():
    _fresh()
    f = ps.facts()
    lib, g, a, ins = f["lib"], f["genres"], f["artists"], f["inset"]
    tasks = f["sched"]["tasks"]
    lp = pct(lib["lyrics"], lib["mp3"])
    gp = pct(g["current"], lib["mp3"])
    ap = pct(a["verified"] + a["likely"], a["total"])
    ip = pct(ins["done"], ins["total"])
    ok_tasks = sum(1 for n in ps.TASKS if task_tone(tasks.get(n)) == "ok")
    drive = tasks.get("Drive Parity")
    gn, gm = f.get("git_nav"), f.get("git_music")
    git_txt = "clean" if (gn == [] and gm == []) else f"{(len(gn) if gn else 0)} + {(len(gm) if gm else 0)} uncommitted"
    lap = f["laptop"]
    dk = f["disks"]
    c_free = dk.get("C", {}).get("free_gb")
    tiles = [
        {"label": "Library", "value": f"{lib['mp3']:,} songs", "sub": "Navidrome + %s" % _player_label(), "tone": "ok"},
        {"label": "Lyrics", "value": f"{lp}%" if lp is not None else "?", "sub": f"{lib['lyrics']:,} of {lib['mp3']:,}", "pct": lp, "tone": tone_for(lp, 90, 50)},
        {"label": "Genres and Gym", "value": f"{gp}%" if gp is not None else "?", "sub": f"{g['current']:,} at current verdict, {g['gym']:,} Gym", "pct": gp, "tone": tone_for(gp, 95, 60)},
        {"label": "Artist tags", "value": f"{ap}%" if ap is not None else "?", "sub": f"{a['verified']:,} verified, {a['likely']:,} likely", "pct": ap, "tone": tone_for(ap, 80, 50)},
        {"label": "Covers written", "value": f"{f['covers_written']:,}", "sub": f"redo inset pass {ins['done']}/{ins['total']}", "pct": ip, "tone": "ok" if ip == 100 else "info"},
        {"label": "Automation", "value": f"{ok_tasks}/{len(ps.TASKS)} tasks ok", "sub": "scheduled tasks, last result", "pct": pct(ok_tasks, len(ps.TASKS)), "tone": tone_for(pct(ok_tasks, len(ps.TASKS)), 100, 80)},
        {"label": "Backups", "value": "Drive Parity " + ("running" if drive and drive.get("state") == "Running" else ("ok" if drive and drive.get("result") == 0 else f"result {drive.get('result') if drive else '?'}")),
         "sub": f"git: {git_txt}", "tone": "info" if drive and drive.get("state") == "Running" else ("ok" if drive and drive.get("result") == 0 and git_txt == "clean" else "warn")},
        {"label": "Laptop GPU", "value": "switched off" if lap.get("disabled") else ("online" if lap.get("comfy") or lap.get("agent") else "offline"),
         "sub": "not called by the server (switch on the Server panel)" if lap.get("disabled") else f"ComfyUI {'up' if lap.get('comfy') else 'down'}, agent {'up' if lap.get('agent') else 'down'}",
         "tone": "info" if lap.get("disabled") else ("ok" if lap.get("agent") else "warn")},
        {"label": "Disk free", "value": f"C: {c_free} GB" if c_free is not None else "?", "sub": f"D: {dk.get('D', {}).get('free_gb', '?')} GB", "tone": "ok" if (c_free or 0) > 50 else "warn"},
        {"label": "Documentation", "value": f"{f['report_lines']:,} lines", "sub": f"{f.get('report_kb', 0)} KB, updated " + ps.ago(f["report_age"]), "tone": "warn" if f.get("report_kb", 0) > 350 else "ok"},
    ]
    blocks = [{"type": "tiles", "title": "Every area, live", "items": tiles}]
    act = ps.touched_per_day(21)
    blocks.append({"type": "spark", "title": "Scripts and docs touched per day (project activity, 21 days)", "labels": act["labels"], "values": act["values"]})

    ups = ps.report_info()["updates"][:8]
    if ups:
        blocks.append({"type": "timeline", "title": "Latest report updates",
                       "items": [{"when": u["when"], "text": (u["text"][:170] + ("..." if len(u["text"]) > 170 else "")) or "(no headline)"} for u in ups]})
    notes = ps.read_json(ps.NOTES_FILE, {}) or {}
    files = notes.get("files") or {}
    analysed = sum(1 for v in files.values() if v.get("purpose"))
    undocumented = sum(1 for v in files.values() if v.get("purpose") and not v.get("in_report"))
    blocks.append({"type": "kv", "title": "Self-documentation", "items": [
        ["Files understood by the watcher", f"{analysed} of {len(files)} tracked"],
        ["Understood but not in the report", str(undocumented)],
        ["Generated status doc", "digest\\PROJECT_AUTO.md", str(ps.AUTO_DOC)]]})
    return {"status": "info", "summary": f"{lib['mp3']:,} songs, lyrics {lp}%, {f['covers_written']} covers written, {ok_tasks}/{len(ps.TASKS)} tasks ok",
            "blocks": blocks, "alerts": []}
