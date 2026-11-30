"""What's next: the backlog (project-todo.json) judged against live facts, so it updates itself. Read-only."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import importlib, os, sys, time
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

ID = "next"
TITLE = "What's next"
ORDER = 0
TTL = 30
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "project", "next", "main", "list-checks"

SHOW = 12


def _short(text, limit=170):
    """First sentence of a next action, for the one-line view; the full text stays in 'action'."""
    import re
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    you = re.search(r"\bYou:\s*(.+)$", t)          # an action that names the owner's part leads with that part
    if you:
        t = you.group(1)
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    first = m.group(1) if m else t
    return first if len(first) <= limit else first[:limit - 1].rstrip() + "\u2026"


def _item(i):
    """One backlog item for the To do page (redesign, 21 Nov 2026). The code (HW-01, OPS-04) is split from the title."""
    import re
    title = str(i.get("title") or "")
    m = re.match(r"^(?:Question:\s*)?([A-Z]{2,5}-\d{2,3})\b[:\s]*(.*)$", title)
    code, rest = (m.group(1), m.group(2) or title) if m else ("", title)
    action = str(i.get("next_action") or "")
    if action.strip().lower() in ("waiting-you", "waiting-time", "ready", "blocked", "backlog"):
        action = ""
    action = re.sub(r"^(waiting-you|waiting-time|ready|blocked|backlog)\s*:\s*", "", action, flags=re.I)
    try:
        pri = int(i.get("priority"))
    except (TypeError, ValueError):
        pri = None
    return {"id": i.get("id"), "code": code, "title": rest.strip() or title, "status": i.get("status"),
            "label": ps.LABEL.get(i.get("status"), i.get("status")), "owner": i.get("owner") or "",
            "priority": pri, "why": i.get("note") or i.get("trigger") or "", "short": _short(action), "action": action,
            "ref": i.get("ref") or "", "source": i.get("source") or "project-todo.json", "area": i.get("area") or ""}


def get():
    _fresh()
    f = ps.facts()
    items = ps.judged_items(f)
    open_items = [i for i in items if i["status"] != "done"]
    n = {k: sum(1 for i in items if i["status"] == k) for k in ps.ORDER}
    stats = [
        {"label": "Ready for Claude", "value": n["ready"], "tone": "warn" if n["ready"] else ""},
        {"label": "Waiting for you", "value": n["waiting-you"], "tone": "warn" if n["waiting-you"] else ""},
        {"label": "Waiting on time", "value": n["waiting-time"]},
        {"label": "Blocked / backlog", "value": n["blocked"] + n["backlog"]},
        {"label": "Done", "value": n["done"], "tone": "ok" if n["done"] else ""},
    ]
    rows = []
    for i in open_items[:SHOW]:
        why = i.get("note") or i.get("trigger") or ""
        rows.append([{"v": f"P{i.get('priority', '?')}  {i['title']}"},
                     {"v": f"{ps.LABEL.get(i['status'], i['status'])} ({i.get('owner', '?')})", "tone": ps.TONE.get(i["status"], "")},
                     why, i.get("next_action", "")])
    blocks = [{"type": "stats", "items": stats},
              {"type": "table", "title": "Do next (most actionable first)",
               "cols": ["Item", "Status (who)", "Why / when", "Next action"], "rows": rows}]
    if len(open_items) > SHOW:
        blocks.append({"type": "text", "text": f"+ {len(open_items) - SHOW} more in project-todo.json"})

    state = ps.read_json(ps.STATE_FILE, {}) or {}
    hist = [h for h in (state.get("history") or []) if h.get("to") == "done"][-5:][::-1]
    if hist:
        blocks.append({"type": "list", "title": "Closed by themselves (latest first)",
                       "items": [f"{h.get('at', '')[5:16].replace('T', ' ')}  {h.get('title', '')}  ({h.get('note') or 'done'})" for h in hist]})
    sugg = (ps.read_json(ps.SUGG_FILE, {}) or {}).get("items") or []
    if sugg:
        blocks.append({"type": "list", "title": "Suggested by the watcher (not in the backlog until you say so)",
                       "items": [f"{s.get('title', '')}  -  {s.get('detail', '')}" for s in sugg[:6]]})
    blocks.append({"type": "text", "title": "Paste into a new Claude chat to carry on (no need to ask what is next)",
                   "text": ps.next_prompt(items)})
    wage = ps.file_age(ps.STATE_FILE)
    blocks.append({"type": "kv", "items": [
        ["Backlog file", str(_sp.NAV / r"project-todo.json (edit status, owner, priority freely)"), str(_sp.NAV / r"project-todo.json")],
        ["Auto-generated doc", "digest\\PROJECT_AUTO.md", ps.AUTO_DOC.as_posix().replace("/", "\\")],
        ["Watcher last ran", ps.ago(wage) if wage is not None else "never (run project-watch.py)"]]})

    alerts = []
    for i in items:
        if i["status"] == "ready" and i.get("signal") == "drive-parity":
            alerts.append({"level": "bad", "text": f"Drive Parity: {i.get('note')}", "tier": "data"})
    data = {"counts": n, "items": [_item(i) for i in open_items],
            "closed": [{"at": h.get("at", ""), "title": h.get("title", ""), "note": h.get("note") or "done"} for h in hist],
            "suggested": [{"title": x.get("title", ""), "detail": x.get("detail", "")} for x in sugg[:6]],
            "prompt": ps.next_prompt(items), "watcher_age_s": wage,
            "files": {"backlog": str(_sp.NAV / r"docs\BACKLOG.md"), "todo": str(_sp.NAV / r"project-todo.json"),
                      "auto": ps.AUTO_DOC.as_posix().replace("/", "\\")}}
    status = "bad" if alerts else ("warn" if n["ready"] or n["waiting-you"] else "ok")
    return {"status": status, "wide": True,
            "summary": f"{n['ready']} ready for Claude, {n['waiting-you']} need you, {n['waiting-time']} waiting on time, {n['done']} done",
            "blocks": blocks, "alerts": alerts, "data": data}


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import re, feedkit as fk
    res = fk.sync("next.get", get, 10)
    if not res:
        return {}
    lab = lambda label: (fk.find_stat(res, label) or {}).get("value", 0)
    top = []
    for b in res.get("blocks") or []:
        if b.get("type") == "table" and (b.get("cols") or [""])[0] == "Item":
            for r in (b.get("rows") or [])[:3]:
                status = str(fk.cell(r[1]))
                m = re.search(r"\((\w+)\)\s*$", status)
                top.append({"title": re.sub(r"^P\d+\s+", "", str(fk.cell(r[0]))), "priority": (re.match(r"P(\d+)", str(fk.cell(r[0]))) or [None, None])[1],
                            "status": re.sub(r"\s*\(\w+\)\s*$", "", status), "who": m.group(1) if m else None, "why": r[2], "action": r[3]})
    return {"alerts": fk.alerts_from(ID, res, "#/project"),
            "metrics": {"next_counts": {"ready": lab("Ready for Claude"), "waiting_you": lab("Waiting for you"), "waiting_time": lab("Waiting on time"),
                                        "blocked": lab("Blocked / backlog"), "done": lab("Done")}, "next_top": top}}
