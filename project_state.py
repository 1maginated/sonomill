"""project_state.py - READ-ONLY project state for the dashboard panels and project-watch.py (written 26 Oct 2026).

What it does: reads the backlog (project-todo.json), looks at live facts (scheduled tasks, files, git, the inset pass,
the report) and judges every backlog item that has a "signal", so items close themselves and the dashboard always shows
what is next without anyone asking. Nothing in this module writes to the project. Standard library only.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os, re, shutil, socket, subprocess, time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

NAV = Path(str(_sp.NAV))
COVERS = Path(str(_sp.COVERS))
MUSIC = Path(str(_sp.MUSIC))
LIB = MUSIC / "library"
DIGEST = NAV / "digest"
REPORT = NAV / "Navidrome_Music_Server_Project_Report.md"
REPORT_ARCHIVE = NAV / "Navidrome_Music_Server_Project_Report_ARCHIVE.md"   # older Summary entries (26 Oct 2026); read after the report


def _report_all():
    """Report text followed by the archive text (newest first overall), and the newest modification time of the two."""
    txt, mt = REPORT.read_text(encoding="utf-8", errors="replace"), REPORT.stat().st_mtime
    try:
        txt += "\n" + REPORT_ARCHIVE.read_text(encoding="utf-8", errors="replace"); mt = max(mt, REPORT_ARCHIVE.stat().st_mtime)
    except OSError:
        pass
    return txt, mt
TODO = NAV / "project-todo.json"
STATE_FILE = DIGEST / "project-state.json"      # written by project-watch.py
NOTES_FILE = DIGEST / "project-notes.json"      # written by project-watch.py
SUGG_FILE = DIGEST / "project-suggestions.json"  # written by project-watch.py
AUTO_DOC = DIGEST / "PROJECT_AUTO.md"            # written by project-watch.py

TASKS = ["YT Playlist Sync", "Artist Lookup", "Artist Recover", "Library Digest", "Now Playing Capture",
         "Drive Parity", "Embed Songs", "Cover Run (Startup)", "Navidrome Dashboard", "Boot Check", "Project Watch", "C to E Sync",
         "Navidrome Now Playing Poll",   # 20 Nov 2026: AmpSonic starts (nowplaying_poll.py)
         "YouTube Listen Receiver", "Doc Maintenance"]   # 21 Nov 2026: the receiver was down a day unseen
CURRENT_VERDICT = 3          # keep in step with dashboard/panels/pipeline.py
from sonopaths import LAPTOP_IP as LAPTOP   # 21 Nov 2026: was a literal (review item 3)
NOWINDOW = 0x08000000 if os.name == "nt" else 0
ORDER = ["ready", "waiting-you", "waiting-time", "blocked", "backlog", "done"]
LABEL = {"ready": "Ready for Claude", "waiting-you": "Waiting for you", "waiting-time": "Waiting on time",
         "blocked": "Blocked", "backlog": "Backlog", "done": "Done"}
TONE = {"ready": "info", "waiting-you": "warn", "waiting-time": "", "blocked": "", "backlog": "", "done": "ok"}

_cache = {}


def cached(key, ttl, fn):
    c = _cache.get(key)
    if c and time.time() - c[0] < ttl:
        return c[1]
    try:
        v = fn()
    except Exception:
        v = c[1] if c else None
    _cache[key] = (time.time(), v)
    return v


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except Exception:
        return default


def read_jsonl(path):
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except Exception:
                        pass
    except OSError:
        pass
    return rows


def file_age(path):
    try:
        return time.time() - os.stat(path).st_mtime
    except OSError:
        return None


def ago(sec):
    if sec is None:
        return "never"
    sec = int(sec)
    if sec < 90:
        return f"{sec}s ago"
    if sec < 5400:
        return f"{sec // 60} min ago"
    if sec < 172800:
        return f"{sec // 3600} h ago"
    return f"{sec // 86400} d ago"


def port_open(host, port, timeout=0.8):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _ps(cmd, timeout=45):
    full = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", full], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=NOWINDOW)
    return r.stdout


# ---------------------------------------------------------------- live facts
_PS = ("$n=@(" + ",".join("'%s'" % n for n in TASKS) + ");"
       "$t=foreach($x in $n){$a=Get-ScheduledTask -TaskName $x -EA SilentlyContinue;if($a){$i=$a|Get-ScheduledTaskInfo;"
       "[pscustomobject]@{name=$x;state=[string]$a.State;"
       "last=$(if($i.LastRunTime -and $i.LastRunTime.Year -gt 2000){$i.LastRunTime.ToString('s')}else{$null});"
       "next=$(if($i.NextRunTime -and $i.NextRunTime.Year -gt 2000){$i.NextRunTime.ToString('s')}else{$null});"
       "result=[int64]$i.LastTaskResult}}};"
       "$p=@(Get-CimInstance Win32_Process -EA SilentlyContinue|?{$_.CommandLine -match 'covers-inset-vlm|covers-run\\.py|covers-redo\\.py|project-watch'}"
       "|%{$_.CommandLine.Substring(0,[Math]::Min(140,$_.CommandLine.Length))});"
       "ConvertTo-Json -Compress -Depth 4 -InputObject ([pscustomobject]@{tasks=@($t);procs=@($p)})")


def sched():
    def go():
        d = json.loads(_ps(_PS))
        return {"tasks": {t["name"]: t for t in (d.get("tasks") or []) if isinstance(t, dict)},
                "procs": [p for p in (d.get("procs") or []) if isinstance(p, str)]}
    return cached("sched", 40, go) or {"tasks": {}, "procs": []}


def git_dirty(repo):
    def go():
        r = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=40, creationflags=NOWINDOW)
        if r.returncode != 0:
            return None
        return [l for l in r.stdout.splitlines() if l.strip()]
    return cached("git:" + str(repo), 90, go)


def inset_progress():
    """Same 'finished' rule as covers-inset-vlm.py and inset-remaining.py: a verdict AND (at least two model answers OR source 'local': the single local-model pass of 27 Oct, bench 0 false crops on 27 covers).
    (Fixed 26 Oct 2026: it used to count any entry with one answer, which included the unfinished 'review' entries written during
    the Gemini quota failure, so it said 33 of 121 while inset-remaining.py said 22.) 'pending' = entries written but not finished."""
    d = read_json(COVERS / "inset-vlm.json", None)
    if not isinstance(d, dict):
        d = read_json(str(COVERS / "inset-vlm.json") + ".bak", {}) or {}
    det = read_json(COVERS / "inset-detect.json", None)
    ids = list(det) if isinstance(det, (dict, list)) else []
    n = len(ids)
    total = n if 100 <= n <= 140 else 121
    scope = [i for i in ids if isinstance(i, str)] or list(d)
    fin = {i: d[i] for i in scope if isinstance(d.get(i), dict) and d[i].get("verdict") and (len(d[i].get("answers") or []) >= 2 or d[i].get("source") == "local")}
    pending = sum(1 for i in scope if isinstance(d.get(i), dict) and i not in fin)
    return {"done": len(fin), "total": total, "pending": pending, "counts": dict(Counter(v.get("verdict", "?") for v in fin.values())),
            "age": file_age(COVERS / "inset-vlm.json")}


def library_counts():
    def go():
        mp3 = lrc = txt = 0
        for _, _, files in os.walk(LIB):
            for f in files:
                e = f.lower().rsplit(".", 1)[-1]
                if e == "mp3":
                    mp3 += 1
                elif e == "lrc":
                    lrc += 1
                elif e == "txt":
                    txt += 1
        return {"mp3": mp3, "lyrics": lrc + txt}
    return cached("lib", 600, go) or {"mp3": 0, "lyrics": 0}


def genre_counts():
    def go():
        latest = {}
        for r in read_jsonl(NAV / "genre-results.jsonl"):
            if r.get("id"):
                latest[r["id"]] = r
        cur = sum(1 for r in latest.values() if (r.get("v") or 0) >= CURRENT_VERDICT)
        return {"total": len(latest), "current": cur, "gym": sum(1 for r in latest.values() if r.get("gym"))}
    return cached("genres", 300, go) or {"total": 0, "current": 0, "gym": 0}


def artist_counts():
    def go():
        ev = read_jsonl(NAV / "artist-evidence.jsonl")
        t = Counter(r.get("tier") or "?" for r in ev)
        return {"total": len(ev), "verified": t.get("verified", 0), "likely": t.get("likely2", 0) + t.get("likely1", 0)}
    return cached("artists", 300, go) or {"total": 0, "verified": 0, "likely": 0}


def covers_written():
    def go():
        return len({r.get("id") for r in read_jsonl(NAV / "covers-apply-backup.jsonl") if r.get("id")})
    return cached("covers_written", 120, go) or 0


def laptop_ports():
    """Probes the laptop's ComfyUI and agent ports, unless you switched the laptop off on the dashboard (laptop_switch.py): then no
    connection is made and the answer is {'disabled': True, 'comfy': False, 'agent': False}."""
    try:
        import laptop_switch as LS
        if not LS.enabled():
            return {"disabled": True, "comfy": False, "agent": False}
    except Exception:
        pass
    try:
        from laptop_ctl import PORT as agent_port
    except Exception:
        agent_port = 8189
    return cached("laptop", 60, lambda: {"comfy": port_open(LAPTOP, 8188), "agent": port_open(LAPTOP, agent_port)}) or {}


def disks():
    out = {}
    for d in ("C:\\", "D:\\"):
        try:
            u = shutil.disk_usage(d)
            out[d[0]] = {"free_gb": round(u.free / 1e9, 1), "total_gb": round(u.total / 1e9, 1)}
        except OSError:
            pass
    return out


_UPD = re.compile(r"\*\*Update, ([^*]{3,320}?)\.\*\*\s*(?:\*\*([^*]{10,420}?)\*\*)?")
_MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def _clean(s):
    return re.sub(r"\s+", " ", s.replace("`", "")).strip()


def report_info():
    def go():
        main = REPORT.read_text(encoding="utf-8", errors="replace")
        txt, _mt = _report_all()
        ups = []
        for m in _UPD.finditer(txt):
            when = re.split(r"\s*\(", m.group(1).strip())[0]   # header text in brackets is not part of the time
            d = re.search(r"(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", when)
            date = None
            if d:
                try:
                    date = datetime(datetime.now().year, _MON[d.group(2)], int(d.group(1))).date().isoformat()
                except ValueError:
                    pass
            ups.append({"when": when, "date": date, "text": _clean(m.group(2) or "")})
            if len(ups) >= 120:
                break
        return {"lines": main.count("\n") + 1, "kb": len(main.encode("utf-8")) // 1024, "updates": ups, "lower": txt.lower(), "mtime": REPORT.stat().st_mtime}
    return cached("report", 90, go) or {"lines": 0, "updates": [], "lower": "", "mtime": 0}


def touched_per_day(days=21):
    def go():
        cut = (datetime.now() - timedelta(days=days - 1)).date()
        counts = Counter()
        for root in (NAV, NAV / "dashboard", NAV / "dashboard" / "panels"):
            try:
                it = list(os.scandir(root))
            except OSError:
                continue
            for e in it:
                n = e.name.lower()
                if not e.is_file() or ".bak" in n or n.startswith("_probe") or not n.endswith((".py", ".ps1", ".md", ".vbs", ".yml")):
                    continue
                d = datetime.fromtimestamp(e.stat().st_mtime).date()
                if d >= cut:
                    counts[d] += 1
        labels, vals = [], []
        for i in range(days):
            d = cut + timedelta(days=i)
            labels.append(d.strftime("%d %b"))
            vals.append(counts.get(d, 0))
        return {"labels": labels, "values": vals}
    return cached("touched", 300, go) or {"labels": ["-"], "values": [0]}


def facts(force=False):
    if force:
        _cache.clear()
    s = sched()
    rep = report_info()
    return {"now": datetime.now().isoformat(timespec="seconds"), "sched": s, "inset": inset_progress(),
            "lib": library_counts(), "genres": genre_counts(), "artists": artist_counts(),
            "covers_written": covers_written(), "laptop": laptop_ports(), "disks": disks(),
            "git_nav": git_dirty(NAV), "git_music": git_dirty(MUSIC),
            "report_lines": rep["lines"], "report_kb": rep.get("kb", 0), "report_age": file_age(REPORT)}


# ---------------------------------------------------------------- judging the backlog
def _t(task, key):
    try:
        return datetime.fromisoformat(task[key]) if task and task.get(key) else None
    except Exception:
        return None


def _hm(dt):
    return dt.strftime("%H:%M") if dt else "?"


def cover_review_undecided():
    """(undecided, listed) from the dashboard's own cover_review module; None if it cannot be read. Added 16 Nov 2026."""
    try:
        import importlib, sys
        for p in (str(NAV / "dashboard"), str(NAV)):
            if p not in sys.path:
                sys.path.insert(0, p)
        cr = importlib.import_module("cover_review")
        ids, d = cr._ids(), cr._load()
        return len([i for i in ids if i not in d]), len(ids)
    except Exception:
        return None


def judge(item, f, since):
    """Return (status, note) for one backlog item, from live facts. Items without a signal keep their stored status."""
    stored = item.get("status", "backlog")
    sig = item.get("signal")
    if stored == "done" or not sig:
        return stored, None
    tasks = f["sched"]["tasks"]
    procs = " ".join(f["sched"]["procs"])

    def ran_since(name):
        t = tasks.get(name)
        last = _t(t, "last")
        return t, last, bool(last and last > since)

    if sig in ("drive-parity", "library-digest"):
        name = "Drive Parity" if sig == "drive-parity" else "Library Digest"
        t, last, after = ran_since(name)
        if not t:
            return "ready", f"task '{name}' is not registered"
        if t.get("state") == "Running":
            return "waiting-time", f"running now (started {_hm(last)})"
        if after and t.get("result") == 0:
            age = file_age(NAV / "digest" / "digest-report.md") if sig == "library-digest" else None
            if age is not None and age > (datetime.now() - since).total_seconds():
                return "ready", "task result 0 but digest-report.md was not rewritten"
            return "done", f"last run {_hm(last)} returned 0"
        if after:
            return "ready", f"returned {t.get('result')} at {_hm(last)}: find the cause"
        nxt = _t(t, "next")
        return "waiting-time", f"next run {nxt.strftime('%d %b %H:%M') if nxt else 'not scheduled'}"
    if sig == "inset-pass":
        p = f["inset"]
        if p["done"] >= p["total"]:
            return "done", f"{p['done']}/{p['total']} covers judged: {p['counts']}"
        run = "covers-inset-vlm" in procs
        if run:
            return "waiting-time", f"running: {p['done']}/{p['total']} done"
        return "ready", f"not running at {p['done']}/{p['total']}: restart inset-vlm-resume.ps1 or check inset-vlm-run.log"
    if sig == "cover-routing":
        if any(COVERS.glob("sheets/route-*.jpg")):
            return "done", "routing sheets exist"
        if f["inset"]["done"] >= f["inset"]["total"]:
            return "ready", "inset pass finished: build the routing and the comparison sheet"
        return "blocked", f"waiting for the inset pass ({f['inset']['done']}/{f['inset']['total']})"
    if sig == "git-music":
        d = f.get("git_music")
        if d is None:
            return stored, "could not read git status"
        return ("done", "D:\\Music is clean") if not d else ("waiting-you", f"{len(d)} uncommitted item(s) in D:\\Music")
    if sig == "archive-report":
        kb = f.get("report_kb", 0)   # size is what a session pays to read; older entries now live in the ARCHIVE file
        return ("done", f"report is {kb} KB, {f['report_lines']} lines; older entries are in the archive file") if kb < 350 else ("waiting-you", f"report is {kb} KB")
    if sig == "cover-review":   # 16 Nov 2026: the count comes from the review panel's own module, so a stale 'N undecided' cannot linger in the backlog
        u = cover_review_undecided()
        if u is None:
            return stored, "could not read the review panel"
        n, total = u
        return ("done", f"review panel lists {total} covers, 0 undecided") if n == 0 else ("waiting-you", f"{n} of {total} covers undecided in the review panel")
    return stored, None


_RB = {"mt": 0, "items": []}
_BL_RE = re.compile(r"<!--\s*backlog:\s*(.*?)\s*-->")


def report_backlog():
    """Backlog items written into the project report as one-line HTML comments (hidden when the report is rendered):
    <!--backlog: id | status | owner | priority | title | next action-->
    The report is newest-first, so the first line seen for an id wins (a newer line with status done closes it).
    Read-only; cached until the report file changes. Added 26 Oct 2026."""
    try:
        txt, mt = _report_all()
    except OSError:
        return []
    if _RB["mt"] == mt:
        return _RB["items"]
    items, seen = [], set()
    for m in _BL_RE.finditer(txt):
        p = [x.strip() for x in m.group(1).split("|", 5)]
        if len(p) < 5:
            continue
        iid = re.sub(r"[^a-z0-9-]+", "-", p[0].lower()).strip("-")
        if not iid or iid in seen:
            continue
        seen.add(iid)
        try:
            prio = max(1, min(9, int(p[3])))
        except ValueError:
            prio = 5
        items.append({"id": iid, "title": p[4], "area": "report", "priority": prio,
                      "status": p[1].lower() if p[1].lower() in ORDER else "backlog",
                      "owner": p[2].lower() if p[2].lower() in ("you", "claude", "script") else "claude",
                      "trigger": "from the report", "next_action": p[5] if len(p) > 5 else "", "source": "report"})
    _RB["mt"], _RB["items"] = mt, items
    return items


BACKLOG_MD = NAV / "docs" / "BACKLOG.md"
DRIFT_FILE = DIGEST / "backlog-drift.json"
_BT = {"mt": None, "items": []}


def backlog_status(text):
    """Map the free-text Status cell of docs/BACKLOG.md to one of ORDER (21 Nov 2026, review item 9).
    'done ...' -> done; an explicit status word wins; 'implemented / registered / live / study done / partly' mean the work is in and
    only time or a real-world event confirms it -> waiting-time; 'idea / parked / pinned / backlog' -> backlog; anything else -> ready."""
    t = (text or "").strip().lower()
    for st in ("waiting-you", "waiting-time", "blocked"):
        if st in t:
            return st
    if t.startswith(("done", "closed")):
        return "done"
    if re.search(r"\b(idea|parked|pinned|backlog|ambiguous)\b", t):
        return "backlog"
    if re.search(r"\b(implemented|registered|live|study done|partly|being measured|answered)\b", t):
        return "waiting-time"
    return "ready"


def backlog_md_items(path=None):
    """Rows of the 'Summary table' in docs/BACKLOG.md as backlog items. The tracker-id column is the item id (so it lines up with
    project-todo.json); rows without one use the table ID. Cached until the file changes."""
    path = Path(path or BACKLOG_MD)
    try:
        mt = path.stat().st_mtime
        if path == BACKLOG_MD and _BT["mt"] == mt:
            return _BT["items"]
        txt = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    i = txt.find("## Summary table")
    if i < 0:
        return []
    items, seen = [], set()
    for line in txt[i:].splitlines()[1:]:
        if line.startswith("## "):
            break
        if not line.startswith("|") or line.startswith("|---") or line.startswith("| ID "):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) < 7 or c[0].startswith("("):     # "(existing)" summary rows are not tasks
            continue
        tracker = c[6].strip("`")
        iid = tracker if re.fullmatch(r"[a-z0-9-]+", tracker or "") else re.sub(r"[^a-z0-9-]+", "-", c[0].lower()).strip("-")
        if not iid or iid in seen:
            continue
        seen.add(iid)
        try:
            prio = max(1, min(9, int(c[4])))
        except ValueError:
            prio = 5
        owner = "you" if "waiting-you" in c[3].lower() else "claude"
        items.append({"id": iid, "title": "%s: %s" % (c[0], c[1]), "area": "backlog", "priority": prio, "status": backlog_status(c[3]),
                      "owner": owner, "trigger": "docs/BACKLOG.md " + c[0], "next_action": c[3], "source": "backlog.md"})
    if path == BACKLOG_MD:
        _BT["mt"], _BT["items"] = mt, items
    return items


def load_todo():
    """Backlog items from three sources, in this precedence (21 Nov 2026, review item 9):
    1. project-todo.json   items with live signals that close themselves
    2. docs/BACKLOG.md     the summary table people maintain (the single place to add or change a task from now on)
    3. report comments     the older hidden-line syntax, still read so nothing disappears
    When two sources disagree about an id's status, the disagreement is written to digest/backlog-drift.json."""
    data = read_json(TODO, {}) or {}
    try:
        since = datetime.fromisoformat(data.get("since") or "2026-10-26T00:00:00")
    except Exception:
        since = datetime(2026, 10, 26)
    items = list(data.get("items") or [])
    by_id = {i.get("id"): i for i in items}
    drift = []
    for src in (backlog_md_items(), report_backlog()):
        for it in src:
            have = by_id.get(it["id"])
            if have is None:
                items.append(it); by_id[it["id"]] = it
            elif (have.get("status") == "done") != (it["status"] == "done"):
                drift.append({"id": it["id"], "kept": [have.get("source", "project-todo.json"), have.get("status")],
                              "ignored": [it["source"], it["status"]]})
    try:
        DRIFT_FILE.parent.mkdir(exist_ok=True)
        old = DRIFT_FILE.read_text(encoding="utf-8") if DRIFT_FILE.exists() else ""
        new = json.dumps(drift, indent=1)
        if old != new:
            DRIFT_FILE.write_text(new, encoding="utf-8")
    except OSError:
        pass
    return items, since


def judged_items(f=None):
    f = f or facts()
    items, since = load_todo()
    out = []
    for it in items:
        st, note = judge(it, f, since)
        o = dict(it)
        o["status_stored"] = it.get("status")
        o["status"] = st
        o["note"] = note
        out.append(o)
    out.sort(key=lambda x: (ORDER.index(x["status"]) if x["status"] in ORDER else 9, x.get("priority", 9)))
    return out


def next_prompt(items):
    ready = [i for i in items if i["status"] == "ready"]
    mine = [i for i in items if i["status"] == "waiting-you"]
    lines = ["Continue the Navidrome project. Read C:\\navidrome\\AGENT_CONTEXT.md first, then C:\\navidrome\\digest\\PROJECT_AUTO.md "
             "(auto-generated status) and the top of the project report. Rules in AGENT_CONTEXT.md apply (dry run first, backups, "
             "no tag or music-file write without my yes, log changes in the report)."]
    if ready:
        lines.append("Do these now, in order:")
        lines += [f"{n}. {i['title']} - {i.get('next_action', '')}" + (f" [{i['note']}]" if i.get("note") else "")
                  for n, i in enumerate(ready, 1)]
    else:
        lines.append("Nothing is ready for you right now; check the waiting items and tell me what is closest to done.")
    if mine:
        lines.append("I still owe you decisions on: " + "; ".join(i["title"] for i in mine[:5]) + ".")
    return "\n".join(lines)
