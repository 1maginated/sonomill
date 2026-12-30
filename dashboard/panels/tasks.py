import json
from datetime import datetime
import common as c

ID = "tasks"
TITLE = "Scheduled tasks"
ORDER = 20
TTL = 60
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "tasks", "scheduled", "main", "clock"

# Sonomill's own tasks. A server's other tasks go in config.json "watch_tasks" (sonomill/settings/watch.py), never here.
NAMES = ["YT Playlist Sync", "Artist Lookup", "Artist Recover", "Library Digest",
         "Now Playing Capture", "Boot Check",
         "Navidrome Now Playing Poll", "YouTube Listen Receiver", "Morning Check"]

NEVER = 267011   # task has not run yet
RUNNING = 267009  # task is currently running
REFUSED = 0x800710E0   # "the operator or administrator has refused the request": a start skipped while off or already running


def _script(names):
    return (
        "$n=@(" + ",".join("'%s'" % n.replace("'", "''") for n in names) + ");"
        "$o=foreach($x in $n){$t=Get-ScheduledTask -TaskName $x -ErrorAction SilentlyContinue;"
        "if(-not $t){[pscustomobject]@{name=$x;state='Missing'}}else{$i=$t|Get-ScheduledTaskInfo;"
        "[pscustomobject]@{name=$x;state=[string]$t.State;"
        "last=$(if($i.LastRunTime -and $i.LastRunTime.Year -gt 2000){$i.LastRunTime.ToString('s')}else{$null});"
        "next=$(if($i.NextRunTime -and $i.NextRunTime.Year -gt 2000){$i.NextRunTime.ToString('s')}else{$null});"
        "result=[int64]$i.LastTaskResult}}};"
        "ConvertTo-Json -InputObject @($o) -Compress"
    )


_asked = {"old": False}      # the old list is looked at once per start, and only by an install without a "watch_tasks" list


def _own_tasks():
    """-> (this server's own tasks from the configuration file, tasks that the list here had before and doesn't any more)."""
    from sonomill.settings import watch
    own = watch.task_names()
    if own is not None or _asked["old"]:
        return [n for n in own or [] if n not in NAMES], []
    _asked["old"] = True
    return [], watch.left_out(NAMES)


def _keep(data, before):
    """Tasks that were watched until this update and are on this computer go into the configuration file; the others were never here."""
    from sonomill.settings import watch
    here = [t.get("name") for t in data if t.get("name") in before and t.get("state") != "Missing"]
    if here:
        try:
            _asked["old"] = watch.keep_tasks(here)
        except OSError:
            _asked["old"] = False                                    # not written: again next time
    return [t for t in data if t.get("name") not in before or t.get("name") in here]


def _builtin():
    """30 Nov 2026 (packaging): the jobs of scheduler.py, from digest/scheduler-status.json (Docker, Linux, pipx installs)."""
    import sonopaths
    from sonomill.ops import scheduler
    st = scheduler.read_status()
    if not st:
        return {"status": "warn", "summary": "scheduler not running",
                "blocks": [{"type": "text", "tone": "warn", "text": "Sonomill's scheduler hasn't run here yet (no %s). Start it with `sonomill run`, "
                            "or the scheduler container." % scheduler.STATUS_FILE}],
                "alerts": [{"level": "warn", "text": "The Sonomill scheduler has not written its status file"}]}
    rows, alerts, status, now = [], [], "ok", datetime.now()
    try:
        age = (now - datetime.fromisoformat(st.get("updated"))).total_seconds()
    except Exception:
        age = None
    for name, j in sorted((st.get("jobs") or {}).items()):
        if name.startswith("_"):
            continue
        state, ex = j.get("state", ""), j.get("last_exit")
        last = j.get("last_end") or j.get("last_start")
        when = "never"
        if last:
            try:
                when = c.ago((now - datetime.fromisoformat(last)).total_seconds())
            except Exception:
                when = last
        held = [s for s in j.get("steps") or [] if s.get("state") == "held"]
        if held and ex in (0, None) and state != "running":
            # 13 Dec 2026 (roadmap item 20): the storage guard held the job back; it runs again by itself once there is room
            tone, res_txt = "warn", "held: disk nearly full"
            alerts.append({"level": "warn", "text": "Task '%s' is held back: %s" % (j.get("title") or name, held[0].get("why") or "low disk space")})
            if status == "ok":
                status = "warn"
        elif ex in (0, None):
            tone, res_txt = ("info", "running") if state == "running" else (("ok", "ok") if ex == 0 else ("", "not run yet"))
        else:
            # no alert from here: Health's "scheduled tasks" row (feedhealth.py) says it, and one failure used to show twice
            tone, res_txt = "bad", {124: "took too long", 127: "couldn't start"}.get(ex, "failed (code %s)" % ex)
        if state in ("disabled", "off (condition)", "runs elsewhere", "not installed", "windows only"):
            tone = "" if tone != "bad" else tone
        if tone == "bad":
            status = "bad"
        nxt = str(j.get("next_run") or "-")[5:16].replace("T", " ") if j.get("next_run") and "T" in str(j.get("next_run")) else (j.get("next_run") or "-")
        rows.append([{"v": j.get("title") or name}, {"v": state, "tone": "muted" if state == "disabled" else ""},
                     {"v": res_txt, "tone": tone}, when, nxt])
    ok = sum(1 for r in rows if r[2]["tone"] == "ok")
    ran = sum(1 for r in rows if r[2]["v"] != "not run yet")          # 26 Dec 2026: a new install read "2 of 14 last runs ok", as if 12 had failed
    summary = "%d of %d last runs ok%s" % (ok, ran, ", %d not run yet" % (len(rows) - ran) if ran < len(rows) else "")
    if age is not None and age > 900:
        status = "bad"
        alerts.append({"level": "bad", "text": "The Sonomill scheduler has not updated its status for %d min" % (age // 60)})
    return {"status": status, "summary": summary,
            "blocks": [{"type": "table", "cols": ["Task", "State", "Last result", "Last run", "Next"], "rows": rows}],
            "alerts": alerts}


def _kind():
    import sonopaths
    return "builtin" if sonopaths.SCHEDULER == "builtin" else "windows"


def get():
    if _kind() == "builtin":
        return _builtin()
    own, before = _own_tasks()
    raw = c.ps(_script(NAMES + own + before))
    try:
        data = json.loads(raw)
    except Exception:
        _asked["old"] = _asked["old"] and not before                 # nothing learned about those: again next time
        return {"status": "warn", "summary": "could not read tasks",
                "blocks": [{"type": "text", "tone": "warn", "text": "PowerShell returned nothing usable."}], "alerts": []}
    if isinstance(data, dict):
        data = [data]
    if before:
        data = _keep(data, before)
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
    # 8 Dec 2026 (PRE-05): with no rows (the built-in scheduler has not written its status yet) the Jobs page waited forever
    # on "Reading Task Scheduler"; it now shows the panel's own sentence, and names the scheduler this install uses
    note = ""
    if not sched:
        texts = [b.get("text") for b in res.get("blocks") or [] if isinstance(b, dict) and b.get("type") == "text" and b.get("text")]
        note = texts[0] if texts else "No scheduled jobs have reported yet."
    return {"alerts": alerts, "tasks": tasks, "metrics": {"scheduled_tasks": sched, "scheduled_note": note, "scheduler_kind": _kind()}}


def _heartbeat_age(st):
    try:
        hb = ((st or {}).get("jobs") or {}).get("_scheduler", {}).get("heartbeat")
        return (datetime.now() - datetime.fromisoformat(hb)).total_seconds()
    except Exception:
        return None


def act(action, body, ctx):
    """15 Dec 2026 (roadmap 44b, Get started step 4 "First sync"):
      run_now {job}  -> ask the built-in scheduler to start that job within a minute. Only the jobs in scheduler.RUN_NOW
                        (the library sync, and the backup since 21 Dec 2026). Nothing runs in the dashboard itself; it writes
                        digest/job-request.json.
    """
    if action != "run_now":
        return 400, {"error": "unknown action"}
    from sonomill.ops import scheduler
    job = str((body or {}).get("job") or "library-sync")
    if job not in scheduler.RUN_NOW:
        return 400, {"error": "Only the library sync and the backup can be started from here."}
    if _kind() != "builtin":
        return 400, {"error": "This server runs its jobs as Windows scheduled tasks: start %s in Task Scheduler." %
                     ("'YT Playlist Sync'" if job == "library-sync" else "the backup task")}
    age = _heartbeat_age(scheduler.read_status())
    if age is None or age > 180:
        return 409, {"error": "The scheduler isn't running, so nothing can start. Docker: docker compose up -d scheduler. "
                              "Without Docker: sonomill run.", "scheduler": "down"}
    if job == "library-sync":                      # 22 Dec 2026: a press gives songs that failed, or wait for YouTube, one more try
        from sonomill.fetch import sync
        sync.try_again()
    scheduler.request_run(job)
    ctx.log("tasks: asked the scheduler to start %s now" % job)
    if job == "backup":
        return 200, {"ok": True, "message": "The backup starts within a minute. The first one can take a while; this step turns "
                                            "Done when it finishes, and its password is then in Services and keys."}
    return 200, {"ok": True, "message": "The sync starts within a minute. New songs show up as they download."}
