import json
from datetime import datetime
import common as c

ID = "tasks"
TITLE = "Scheduled tasks"
ORDER = 20
TTL = 60
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "tasks", "scheduled", "main", "clock"

# Add task names here as the project grows.
NAMES = ["YT Playlist Sync", "Artist Lookup", "Artist Recover", "Library Digest",
         "Now Playing Capture", "Drive Parity", "Boot Check", "Project Watch", "C to E Sync",
         "Navidrome Now Playing Poll", "YouTube Listen Receiver", "Doc Maintenance", "Morning Check"]

NEVER = 267011   # task has not run yet
RUNNING = 267009  # task is currently running
REFUSED = 0x800710E0   # "the operator or administrator has refused the request": a start skipped while off or already running

SCRIPT = (
    "$n=@(" + ",".join(f"'{n}'" for n in NAMES) + ");"
    "$o=foreach($x in $n){$t=Get-ScheduledTask -TaskName $x -ErrorAction SilentlyContinue;"
    "if(-not $t){[pscustomobject]@{name=$x;state='Missing'}}else{$i=$t|Get-ScheduledTaskInfo;"
    "[pscustomobject]@{name=$x;state=[string]$t.State;"
    "last=$(if($i.LastRunTime -and $i.LastRunTime.Year -gt 2000){$i.LastRunTime.ToString('s')}else{$null});"
    "next=$(if($i.NextRunTime -and $i.NextRunTime.Year -gt 2000){$i.NextRunTime.ToString('s')}else{$null});"
    "result=[int64]$i.LastTaskResult}}};"
    "ConvertTo-Json -InputObject @($o) -Compress"
)


def get():
    raw = c.ps(SCRIPT)
    try:
        data = json.loads(raw)
    except Exception:
        return {"status": "warn", "summary": "could not read tasks",
                "blocks": [{"type": "text", "tone": "warn", "text": "PowerShell returned nothing usable."}], "alerts": []}
    if isinstance(data, dict):
        data = [data]
    rows, alerts, status = [], [], "ok"
    now = datetime.now()
    for t in data:
        name, state, res = t.get("name"), t.get("state"), t.get("result")
        last = t.get("last")
        when = "never"
        if last:
            try:
                when = c.ago((now - datetime.fromisoformat(last)).total_seconds())
            except Exception:
                when = last
        nxt = (t.get("next") or "")[5:16].replace("T", " ")
        # 24 Nov 2026 (top-20 item 9, owner: "ignore while disabled"): a task that is off on purpose (YT Playlist Sync and Artist
        # Lookup during an artist lookup session) raises no alert, whatever its last result was; the row still shows both.
        if state == "Disabled":
            res_txt = "ok" if res in (0, None) else ("refused" if (res or 0) & 0xFFFFFFFF == REFUSED else f"error {hex(res & 0xFFFFFFFF)}")
            rows.append([{"v": name}, {"v": state, "tone": "muted"}, {"v": res_txt, "tone": ""}, when, nxt or "-"])
            continue
        if state == "Missing":
            tone, res_txt = "bad", "missing"
            alerts.append({"level": "bad", "text": f"Task '{name}' is not registered"})
        elif res in (0, None):
            tone, res_txt = "ok", "ok"
        elif res == RUNNING:
            tone, res_txt = "info", "running"
        elif res == NEVER:
            tone, res_txt = "", "not run yet"
        elif res & 0xFFFFFFFF == REFUSED:
            # 0x800710E0: Task Scheduler refused one start (the task was off, or its previous run was still going). Not a script failure.
            tone, res_txt = "warn", "start refused"
            alerts.append({"level": "warn", "text": f"Task '{name}': last start was refused (0x800710E0: it was off or still running)"})
        else:
            tone, res_txt = "bad", f"error {hex(res & 0xFFFFFFFF)}"
            alerts.append({"level": "bad", "text": f"Task '{name}' last result {hex(res & 0xFFFFFFFF)}"})
        if state == "Disabled":
            tone = "warn"
            alerts.append({"level": "warn", "text": f"Task '{name}' is Disabled (normal only during an artist lookup session)"})
        if tone == "bad":
            status = "bad"
        elif tone == "warn" and status == "ok":
            status = "warn"
        rows.append([{"v": name}, {"v": state, "tone": "warn" if state == "Disabled" else ""},
                     {"v": res_txt, "tone": tone}, when, nxt or "-"])
    ok = sum(1 for r in rows if r[2]["tone"] == "ok")
    return {"status": status, "summary": f"{ok} of {len(rows)} last runs ok",
            "blocks": [{"type": "table", "cols": ["Task", "State", "Last result", "Last run", "Next"], "rows": rows}],
            "alerts": alerts}


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import re, feedkit as fk
    res = fk.bg("tasks.get", get, 120, wait=1.4)          # PowerShell, about 7 s: runs in the background, the feed never waits for it
    if not res:
        return {}
    rows = ((res.get("blocks") or [{}])[0]).get("rows") or []
    sched, tasks = [], []
    for r in rows:
        name, state, result = fk.cell(r[0]), fk.cell(r[1]), fk.cell(r[2])
        tone = (r[2].get("tone") if isinstance(r[2], dict) else "") or ""
        sched.append({"name": name, "state": state, "result": result, "tone": tone, "last": r[3], "next": r[4]})
        if result == "running":
            tasks.append(fk.task("sched:" + str(name), str(name), "server", "running", detail="scheduled task", link="#/tasks"))
    alerts = []
    for a in fk.alerts_from(ID, res, "#/tasks"):
        m = re.search(r"Task '(.+?)'", a["text"])
        if m:
            kind = ("missing" if "not registered" in a["text"] else "disabled" if "Disabled" in a["text"]
                    else "refused" if "was refused" in a["text"] else "error")
            a["key"] = "task-%s:%s" % (kind, m.group(1))
        alerts.append(a)
    return {"alerts": alerts, "tasks": tasks, "metrics": {"scheduled_tasks": sched}}
