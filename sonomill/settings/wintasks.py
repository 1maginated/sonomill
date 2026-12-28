r"""sonomill/settings/wintasks.py (28 Dec 2026): when the Windows scheduled tasks run Sonomill's jobs, for Settings > Schedule.

A server that starts its jobs from Windows Task Scheduler (the tasks in contrib/windows) doesn't use the times in schedule.json,
so the page showed times that mean nothing there: "Backup, 05:15" for a task that runs at 02:30. This reads the tasks and changes
none of them. Which task runs which job goes by the task's name or by the script in its command.
"""
import datetime as _dt, json, re, subprocess

from sonomill.settings import schedule as S

NO_WINDOW = 0x08000000 if hasattr(subprocess, "STARTUPINFO") else 0
# job: the names contrib/windows gives the task (and older ones), then what a task's command holds when it runs that job
RUNS = {
    "library-sync": (("yt playlist sync",), r"task-wrapper\.ps1|sonomill\.fetch\.sync\b"),
    "nightly-digest": (("library digest",), r"run-digest\.ps1"),
    "cover-ai": (("cover ai night",), r"cover[-_ ]?ai\b|sonomill\.covers\.ai\b"),
    "sound-data": ((), r"sonomill\.audio\.sound_data\b"),
    "discovery-weekly": (("discovery weekly",), r"run-discovery\.ps1"),
    "tempo-tiers": (("sonomill tempo tiers",), r"speed-tiers\.py"),
    "morning-check": (("morning check",), r"morning[-_]check\b"),
    "backup": (("sonomill backup",), r"sonomill\.ops\.backup\b"),
    "health-alerts": (("sonomill health alerts",), r"health_alerts\b"),
}
SCRIPT = (
    "$o=Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\\Microsoft\\*' } | ForEach-Object { $t=$_; "
    "$c=(@($t.Actions | ForEach-Object { [string]$_.Execute + ' ' + $_.Arguments }) -join ' ; '); "
    "if(($t.TaskName + ' ; ' + $c) -match '%s'){ $i=$t | Get-ScheduledTaskInfo; "
    "[pscustomobject]@{name=$t.TaskName; cmd=$c; state=[string]$t.State; "
    "next=$(if($i.NextRunTime -and $i.NextRunTime.Year -gt 2000){$i.NextRunTime.ToString('s')}else{$null}); "
    "triggers=@($t.Triggers | Where-Object { $_.Enabled } | ForEach-Object { [pscustomobject]@{kind=$_.CimClass.CimClassName; "
    "start=[string]$_.StartBoundary; days=[int]$_.DaysOfWeek; step=[int]$(if($_.DaysInterval){$_.DaysInterval}else{$_.WeeksInterval}); "
    "rep=[string]$_.Repetition.Interval} })} } }; "
    "ConvertTo-Json -InputObject @($o) -Compress -Depth 4")


def script():
    every = [re.escape(n).replace(r"\ ", " ") for names, _ in RUNS.values() for n in names] + [rx for _, rx in RUNS.values()]
    return SCRIPT % "|".join(every)


def _clock(start):
    """'2026-12-18T02:30:00' -> '02:30' in this computer's time. A start "synchronised across time zones" carries an offset."""
    try:
        d = _dt.datetime.fromisoformat(str(start).replace("Z", "+00:00"))
    except ValueError:
        return ""
    return (d.astimezone() if d.tzinfo else d).strftime("%H:%M")


def _trigger(t):
    """One trigger -> {"kind", "value"} as sonomill/settings/schedule.py writes a time, or kind "other" with words for it."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:\d+S)?)?", str(t.get("rep") or ""))
    mins = (int(m.group(1) or 0) * 1440 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)) if m else 0
    if mins:
        return {"kind": "every", "value": "%dh" % (mins // 60) if mins % 60 == 0 else "%dm" % mins}
    kind, at = str(t.get("kind") or ""), _clock(t.get("start"))
    once = int(t.get("step") or 1) == 1                       # every day or week; every second one has no short name here
    if "Daily" in kind and at and once:
        return {"kind": "daily", "value": at}
    if "Weekly" in kind and at and once:
        bits = int(t.get("days") or 0)                        # Sunday is 1, Monday 2, ... Saturday 64
        days = [d for n, d in enumerate(("sun",) + S.DAYS[:6]) if bits >> n & 1]
        if days:
            return {"kind": "weekly", "value": "%s %s" % (",".join(d for d in S.DAYS if d in days), at)}
    word = "when Windows starts" if "Boot" in kind else "when you sign in to Windows" if "Logon" in kind else ""
    return {"kind": "other", "value": word}


def job_of(task):
    name, cmd = str(task.get("name") or "").strip().lower(), str(task.get("cmd") or "")
    return next((j for j, (names, rx) in RUNS.items() if name in names or re.search(rx, cmd, re.I)), None)


def parse(raw):
    """What the script printed -> {job: [{"name", "on", "next", "times": [{"kind", "value"}]}]}. Raises when it isn't the list."""
    data = json.loads(raw)
    out = {}
    for t in data if isinstance(data, list) else [data]:
        job = job_of(t or {})
        if not job:
            continue
        on, trig = t.get("state") != "Disabled", t.get("triggers") or []
        out.setdefault(job, []).append({"name": str(t.get("name") or ""), "on": on, "next": (t.get("next") or None) if on else None,
                                        "times": [_trigger(x) for x in (trig if isinstance(trig, list) else [trig])]})
    return out


def read(run=subprocess.run):
    """The tasks as they are now (PowerShell, some seconds). Raises when they can't be read."""
    r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script()],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=NO_WINDOW)
    return parse(r.stdout)
