r"""sonomill/ops/scheduler.py, was scheduler.py (30 Nov 2026, packaging, section D): Sonomill's own
scheduler, so it runs the same on Windows, Linux and in Docker.

It replaces the Windows Task Scheduler tasks (Register-*Task.ps1, run-digest.ps1, run-discovery.ps1, task-wrapper.ps1,
boot-check.ps1). The jobs and their times are in schedule.default.json (shipped); your changes go in schedule.json next to it
(gitignored, never overwritten by an upgrade): per job you can change "enabled", the trigger, or a step's "args" / "timeout".
Changes are picked up within a minute without a restart.

Timing comes from APScheduler (MIT): one run of a job at a time, a run missed while the computer slept happens once on wake
(within misfire_grace seconds), never a burst. Everything else is here:

  job       {"name", "title", "enabled", one trigger, "when", "steps"}
  trigger   "every": "30m" | "daily": "03:30" | "weekly": "mon 03:05" | "cron": "*/30 * * * *" | "service": true
            (a long-running program: started at once, restarted after a crash with growing pauses, stopped while its "when"
            is false) | "at_start": "2m" (once, that long after the scheduler starts)
  step      {"name", "run": "digest.py" (relative to this folder; .py runs with this Python, .ps1 only on Windows),
             "args": [...], "timeout": 300 (s; the whole process tree is stopped after it, exit 124), "retry": {"times": 1,
             "wait": 300}, "when": ..., "needs": "<earlier step name that must have exit 0>", "soft": true (failure is
             logged but does not fail the job), "per_user": "<feature>" (once for each other listener with that feature,
             SONO_UID set; users.py others <feature>), "args_if": {"<condition>": [extra args]}, "locks": [files removed after
             a timeout], "env": {...}, "ok_exits": [0, 3] (other exit codes that mean "not ready yet", not a failure)}
  when      a condition or a list of them (all must hold): "multiuser", "sources-due" (multi-user on, or playlists of the
            owner's that the sync step doesn't read), "players.<switch>", "ai" (ai_backend is not off), "listener-web",
            "extras.<name>" (a heavy extra switched on in config.json "extras"), "navidrome-db" (Navidrome's database
            exists), "file:<path>", "windows", "posix";
            a leading "!" negates
A step whose script is not installed is skipped and logged, never a failure (the public export leaves out the owner's
personal scripts). Every job run adds one row to digest/runs.jsonl (runlog.py) and updates digest/scheduler-status.json,
which the dashboard's Scheduled tasks panel and feedhealth.py read. Job output goes to digest/scheduler/<job>.log.

    python scheduler.py run [--skip-services a,b] [--no-services] [--only-services]
                                                                the scheduler itself (foreground; Docker's command)
    python scheduler.py list                                    jobs, triggers, next run times
    python scheduler.py now <job> [--dry-run]                   run one job now in this console and print what it did
    python scheduler.py status                                  the status file in short
"""
import argparse, copy, datetime as _dt, json, os, re, signal, subprocess, sys, threading, time, urllib.request
from pathlib import Path

import sonomill.ops  # noqa: E402  (puts the app folder on the import path)
import sonopaths  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

HERE = sonomill.ops.app_folder()     # where the schedule files, the services and your own scripts are, not this file's folder

DEFAULT_FILE = HERE / "schedule.default.json"
USER_FILE = Path(os.environ.get("SONO_SCHEDULE") or (HERE / "schedule.json"))
STATUS_FILE = sonopaths.DIGEST / "scheduler-status.json"
# 15 Dec 2026 (roadmap 44b): "Start it now" from the dashboard (Get started's first sync). The dashboard only writes this file;
# the running scheduler picks it up within a minute (_reload) and moves the job's next run to now. Only jobs listed in
# RUN_NOW may be asked for, so a written file can never start anything else.
REQUEST_FILE = sonopaths.DIGEST / "job-request.json"
RUN_NOW = ("library-sync", "backup", "sound-data")     # 21 Dec 2026: Get started's Back up now; 24 Dec: sound data just switched on
# 20 Dec 2026 (roadmap 64): Restart Sonomill from Admin > System. The dashboard writes RESTART_FILE; within a minute this
# scheduler stops each service it runs (dashboard, listener page, listen receiver, ...) and starts it again. Timed jobs are
# left alone: a running one finishes, and the scheduler itself keeps going. A request older than RESTART_MAX_AGE_S is dropped.
RESTART_FILE = sonopaths.DIGEST / "restart-request.json"
RESTART_MAX_AGE_S = 3600
STOP_FILE = sonopaths.DIGEST / "stop-request.json"
LOG_DIR = sonopaths.DIGEST / "scheduler"
IS_WIN = os.name == "nt"
MISFIRE_GRACE = 3600
SERVICE_BACKOFF = (10, 30, 60, 120, 300)
TRIGGER_KEYS = ("every", "daily", "weekly", "cron", "service", "at_start")
DAYS = {"mon": "mon", "tue": "tue", "wed": "wed", "thu": "thu", "fri": "fri", "sat": "sat", "sun": "sun"}
_status_lock = threading.Lock()
_status = {"jobs": {}}


# ------------------------------------------------------------------------------------------------ config
def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}


def load_jobs(default_file=None, user_file=None):
    """The shipped jobs with the user's overrides merged in. Raises ValueError on a broken job so a typo shows up at once."""
    base = _read(default_file or DEFAULT_FILE)
    user = _read(user_file or USER_FILE)
    jobs = []
    over = (user.get("jobs") or {}) if isinstance(user, dict) else {}
    for j in base.get("jobs", []) + list((user or {}).get("extra_jobs") or []):
        j = copy.deepcopy(j)
        o = over.get(j.get("name")) or {}
        if any(k in o for k in TRIGGER_KEYS):
            for k in TRIGGER_KEYS:
                j.pop(k, None)
        for k, v in o.items():
            if k == "steps" and isinstance(v, dict):          # {"step name": {"args": [...], "timeout": 900}}
                for s in j.get("steps", []):
                    s.update(v.get(s.get("name")) or {})
            else:
                j[k] = v
        validate(j)
        jobs.append(j)
    return jobs


def _writes(d):
    """The storage areas a job or step writes to: "writes": "library" or ["library", "data"]."""
    w = d.get("writes") or []
    return [w] if isinstance(w, str) else list(w)


def validate(j):
    name = j.get("name")
    if not name or not re.match(r"^[a-z0-9][a-z0-9-]*$", name):
        raise ValueError("job name must be lowercase letters, digits and dashes: %r" % name)
    trig = [k for k in TRIGGER_KEYS if j.get(k) not in (None, False, "")]
    if len(trig) != 1:
        raise ValueError("job %s needs exactly one trigger of %s, has %s" % (name, TRIGGER_KEYS, trig or "none"))
    for w in [j] + list(j.get("steps") or []):
        bad = [a for a in _writes(w) if a not in ("library", "data")]
        if bad:
            raise ValueError("job %s: \"writes\" takes library and/or data, not %s" % (name, ", ".join(map(str, bad))))
    make_trigger(j)              # parses the trigger, raises on a bad one
    steps = j.get("steps") or []
    if not steps:
        raise ValueError("job %s has no steps" % name)
    seen = set()
    for s in steps:
        if not s.get("run") or not s.get("name"):
            raise ValueError("job %s: every step needs a name and run" % name)
        if s.get("needs") and s["needs"] not in seen:
            raise ValueError("job %s step %s needs %s, which is not an earlier step" % (name, s["name"], s["needs"]))
        seen.add(s["name"])
    if j.get("service") and len(steps) != 1:
        raise ValueError("service job %s must have exactly one step" % name)


def parse_duration(v):
    """'30m' -> 1800, '10s', '2h', '1d', or a plain number of seconds."""
    if isinstance(v, (int, float)):
        return float(v)
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([smhd]?)\s*$", str(v).lower())
    if not m:
        raise ValueError("bad duration %r (use 30s, 10m, 2h or 1d)" % v)
    return float(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]


def _hhmm(v):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(v))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError("bad time %r (use HH:MM, 24-hour)" % v)
    return int(m.group(1)), int(m.group(2))


def make_trigger(j):
    """An APScheduler trigger for a timed job, or None for "service" and "at_start" jobs (handled here)."""
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger
    if j.get("service") or j.get("at_start"):
        if j.get("at_start"):
            parse_duration(j["at_start"])
        return None
    if j.get("every"):
        sec = parse_duration(j["every"])
        if sec < 10:
            raise ValueError("job %s: every must be at least 10 s" % j["name"])
        return IntervalTrigger(seconds=sec)
    if j.get("daily"):
        h, m = _hhmm(j["daily"])
        return CronTrigger(hour=h, minute=m)
    if j.get("weekly"):
        parts = str(j["weekly"]).lower().split()
        if len(parts) != 2:
            raise ValueError("job %s: weekly is 'mon 03:05'" % j["name"])
        days = [DAYS.get(d[:3]) for d in parts[0].split(",")]
        if None in days:
            raise ValueError("job %s: bad weekday in %r" % (j["name"], j["weekly"]))
        h, m = _hhmm(parts[1])
        return CronTrigger(day_of_week=",".join(days), hour=h, minute=m)
    if j.get("cron"):
        return CronTrigger.from_crontab(j["cron"])
    raise ValueError("job %s has no trigger" % j.get("name"))


def trigger_text(j):
    for k in TRIGGER_KEYS:
        if j.get(k) not in (None, False, ""):
            return "service" if k == "service" else "%s %s" % (k.replace("_", " "), j[k])
    return "?"


# ------------------------------------------------------------------------------------------------ conditions
def _users():
    from sonomill.core import users
    return users


def condition(c):
    """One "when" condition (see the module doc). Unknown words are False, so a typo switches a step off, never on."""
    c = str(c).strip()
    if c.startswith("!"):
        return not condition(c[1:])
    if c == "windows":
        return IS_WIN
    if c == "posix":
        return not IS_WIN
    if c == "multiuser":
        try:
            return bool(_users().multiuser())
        except Exception:
            return False
    if c == "sources-due":                       # 21 Dec 2026: multi-user is on, or the owner has playlists sync.ps1
        try:                                     # doesn't read (sync.py reads all of them, so never with this scheduler's own)
            if _users().multiuser():
                return True
            from sonomill.fetch import sources as _src
            return bool(_src.owner_extras())
        except Exception:
            return False
    if c == "ai":
        return sonopaths.llm_base() is not None
    if c == "navidrome-db":                      # Navidrome has created its database (a new install has none yet)
        return Path(sonopaths.NDB).exists()
    if c == "listener-web":                      # the listener page's own switch (dashboard/config.json listener_web.enabled)
        try:
            from sonoweb import settings as _web
            return bool(_web.web(refresh=True)["enabled"])
        except Exception:
            return False
    if c.startswith("players."):
        try:
            return bool(sonopaths.player_switch(c[len("players."):]))
        except KeyError:
            return False
    if c.startswith("extras."):
        return extra_on(c[len("extras."):])
    if c.startswith("file:"):
        p = Path(c[len("file:"):])
        return (p if p.is_absolute() else HERE / p).exists()
    return False


def conditions(when):
    if when in (None, "", []):
        return True
    return all(condition(c) for c in ([when] if isinstance(when, str) else when))


def extra_on(name):
    """config.json "extras": {"<name>": true}. Heavy extras (models, GPU work) are off until switched on."""
    try:
        blk = json.loads(Path(sonopaths.CONFIG_FILE).read_text(encoding="utf-8-sig")).get("extras") or {}
    except Exception:
        blk = {}
    v = os.environ.get("SONO_EXTRAS_" + name.upper().replace("-", "_"))
    if v is not None and v.strip():
        return sonopaths._as_bool(v, False)
    return sonopaths._as_bool(blk.get(name, False), False)


# ------------------------------------------------------------------------------------------------ running steps
def _script(step):
    p = Path(step["run"])
    return p if p.is_absolute() else HERE / p


def expand(a):
    """"{listen_bind}" style placeholders in args: config values (sonopaths.CFG), plus listen_bind (SONO_LISTEN_BIND, else
    tailscale_ip: 0.0.0.0 inside Docker, where the published port decides who can reach it) and nav (this folder)."""
    a = str(a)
    if "{" not in a:
        return a
    vals = {k: str(v) for k, v in sonopaths.CFG.items() if isinstance(v, str)}
    vals["nav"] = str(HERE)
    vals["listen_bind"] = os.environ.get("SONO_LISTEN_BIND") or sonopaths.TAILSCALE_IP
    return re.sub(r"\{([a-z_]+)\}", lambda m: vals.get(m.group(1), m.group(0)), a)


def _moved(run):
    """The module a moved script now lives in (sonomill/moved.py), or None. Never fails: without the sonomill package
    nothing has moved. 19 Dec 2026: a step may also name a module of the package directly ("run": "sonomill.ops.follow"),
    for jobs that never had a script of their own in this folder."""
    if re.match(r"^sonomill(\.[a-z_][a-z0-9_]*)+$", str(run or "")):
        return str(run)
    try:
        from sonomill.moved import module_for
    except Exception:
        return None
    return module_for(run)


def installed(step):
    """True when the step's script is here, or has moved into the sonomill package."""
    return bool(_moved(step["run"])) or _script(step).exists()


def command(step, extra=()):
    """argv for a step, or None when it cannot run on this system (a .ps1 off Windows). A script that moved into the
    sonomill package runs as python -m <module>, in this folder like every step."""
    args = [expand(a) for a in step.get("args") or []] + list(extra)
    mod = _moved(step["run"])
    if mod:
        return [sys.executable, "-m", mod] + args
    p = _script(step)
    if p.suffix.lower() == ".py":
        return [sys.executable, str(p)] + args
    if p.suffix.lower() == ".ps1":
        if not IS_WIN:
            return None
        return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p)] + args
    return [str(p)] + args


def _kill_tree(proc):
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=30)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


STOPPED = 130            # a step that ended because Sonomill was stopped: not a failure, and never the job's last result


def run_process(argv, timeout, env=None, out=None, stop=None):
    """Runs argv with a hard time limit. -> (exit code, last lines of output). 124 on timeout, like the old wrappers; STOPPED
    when Sonomill itself is being stopped (23 Dec 2026: Ctrl+C left two red "exit 124" rows on Health)."""
    kw = {}
    if IS_WIN:
        kw["creationflags"] = 0x08000000 | 0x00000200      # no window, own process group
    else:
        kw["start_new_session"] = True                      # own process group, so the whole tree can be stopped
    e = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    e.update(env or {})
    try:
        proc = subprocess.Popen(argv, cwd=str(HERE), env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, **kw)
    except OSError as ex:
        return 127, "could not start: %s" % ex
    tail = []

    def reader():
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            tail.append(line)
            del tail[:-20]
            if out:
                out(line)
    t = threading.Thread(target=reader, daemon=True)
    t.start()
    deadline = time.time() + timeout if timeout else None
    while proc.poll() is None:
        if (deadline and time.time() > deadline) or (stop and stop.is_set()):
            _kill_tree(proc)
            proc.wait()
            t.join(5)
            proc.stdout.close()
            ended = bool(stop and stop.is_set())
            why = "stopped after %d s (time limit)" % timeout if not ended else "stopped (scheduler shutting down)"
            return STOPPED if ended else 124, why + (": " + " | ".join(l for l in tail[-2:] if l.strip()) if tail else "")
        time.sleep(0.2)
    t.join(5)
    proc.stdout.close()
    return proc.returncode, " | ".join(l for l in tail[-3:] if l.strip())


def _uptime(url):
    """How many seconds the dashboard that answers at url/healthz has been up; None when nothing answers."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url + "/healthz", timeout=3) as r:
            return int(json.loads(r.read(10_000))["uptime"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _others(feature):
    try:
        u = _users()
        return [r["uid"] for r in u.all(feature) if r["uid"] != u.OWNER_UID]
    except Exception:
        return []


class JobLog:
    def __init__(self, name, echo=False):
        self.path = LOG_DIR / (name + ".log")
        self.echo = echo

    def __call__(self, msg):
        line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
        if self.echo:
            print(line, flush=True)
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size > 1_000_000:
                self.path.replace(self.path.with_suffix(".old.log"))
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


def run_job(job, dry=False, echo=False, stop=None, runner=None):
    """Runs a job's steps in order. -> (exit code, [step result dicts]). Exit is the first counted failure's code, else 0."""
    runner = runner or run_process
    log = JobLog(job["name"], echo)
    results, done, code = [], {}, 0
    log("=== %s start (%s)" % (job["name"], trigger_text(job)))
    for step in job["steps"]:
        name = step["name"]
        if stop and stop.is_set():                            # between two steps: the job isn't done, so it must not read as done
            if not any(r["state"] == "stopped" for r in results):
                results.append({"step": name, "state": "stopped"})
            break
        if not conditions(step.get("when")):
            results.append({"step": name, "state": "off"})
            continue
        if step.get("needs") and done.get(step["needs"]) != 0:
            log("%s: skipped (%s did not succeed)" % (name, step["needs"]))
            results.append({"step": name, "state": "skipped", "why": "needs " + step["needs"]})
            continue
        if not installed(step):
            log("%s: skipped (%s is not installed)" % (name, step["run"]))
            results.append({"step": name, "state": "not installed"})
            continue
        areas = list(dict.fromkeys(_writes(job) + _writes(step)))
        if areas:
            # 13 Dec 2026 (roadmap item 20): the storage guard. Below a drive's stop floor the step is held, not run and not
            # counted as a failure; steps that need it are skipped. The guard alerts the owner and never deletes anything.
            from sonomill.ops import diskguard
            why = diskguard.would_hold(areas) if dry else diskguard.gate(job["name"], areas)
            if why:
                log("%s: held back (%s)" % (name, why))
                results.append({"step": name, "state": "held", "why": why})
                done[name] = None
                continue
        extra = []
        for cond, a in (step.get("args_if") or {}).items():
            if condition(cond):
                extra += [str(x) for x in a]
        argv = command(step, extra)
        if argv is None:
            log("%s: skipped (Windows only)" % name)
            results.append({"step": name, "state": "windows only"})
            continue
        uids = [None]
        if step.get("per_user"):
            uids = _others(step["per_user"])
            if not uids:
                results.append({"step": name, "state": "no listeners"})
                continue
        for uid in uids:
            label = name if uid is None else "%s[%s]" % (name, uid)
            env = {k: str(v) for k, v in (step.get("env") or {}).items()}
            if uid:
                env["SONO_UID"] = uid
            if dry:
                log("%s: would run %s" % (label, " ".join(argv[1:] if argv[0] == sys.executable else argv)))
                results.append({"step": label, "state": "dry run"})
                done[name] = 0
                continue
            retry = step.get("retry") or {}
            tries = 1 + int(retry.get("times", 0))
            t0 = time.time()
            for attempt in range(1, tries + 1):
                c, tail = runner(argv, step.get("timeout", 600), env, lambda l, lb=label: log("  %s> %s" % (lb, l)), stop)
                log("%s: exit %s in %.0fs%s%s" % (label, c, time.time() - t0, " (try %d)" % attempt if tries > 1 else "",
                                                   (": " + tail[:160]) if tail else ""))     # every line is above already
                if c == 0 or attempt == tries or (stop and stop.is_set()):
                    break
                waited = 0
                while waited < float(retry.get("wait", 300)) and not (stop and stop.is_set()):
                    time.sleep(1); waited += 1
            if c in (124, STOPPED):
                for lk in step.get("locks") or []:
                    try:
                        (HERE / lk).unlink()
                    except OSError:
                        pass
            if c == STOPPED:
                results.append({"step": label, "state": "stopped", "secs": round(time.time() - t0, 1)})
                break
            okx = [int(x) for x in step.get("ok_exits") or [0]]
            state = "ok" if c == 0 else ("not ready" if c in okx else "failed")
            results.append({"step": label, "state": state, "exit": c, "secs": round(time.time() - t0, 1)})
            if uid is None or done.get(name) in (None, 0):   # one listener's failure is the step's, whoever comes after
                done[name] = c
            if c not in okx and c != 0 and not step.get("soft") and code == 0:
                code = c
    log("=== %s end: exit %s" % (job["name"], code))
    return code, results


# ------------------------------------------------------------------------------------------------ status
def _now():
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def failure_text(name, job):
    """One plain sentence for a job whose last run failed, for Health and the phone."""
    failed = [str(s.get("step")) for s in job.get("steps") or [] if s.get("state") in ("failed", "crashed")]
    c = job.get("last_exit")
    what = {124: "took too long and was stopped", 127: "couldn't start"}.get(c, "failed (code %s)" % c)
    when = str(job.get("last_end") or "")[11:16]
    return "%s %s%s%s. The log is on System > Jobs." % (job.get("title") or name, what, " at %s" % when if when else "",
                                                       ", in the step %s" % ", ".join(failed) if failed else "")


def set_status(name, **kw):
    # 9 Dec 2026 (G3a): the write stays inside the lock. Outside it, two threads (a service starting while the main thread
    # updates a timed job) truncated and wrote the same .tmp file at once and left invalid JSON behind, which the health
    # check and the Scheduled tasks panel then read as "scheduler not running".
    with _status_lock:
        _status["jobs"].setdefault(name, {}).update(kw)
        _status["updated"] = _now()
        snap = json.dumps(_status, ensure_ascii=False, indent=1)
        try:
            STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = STATUS_FILE.with_name(STATUS_FILE.name + ".tmp")
            tmp.write_text(snap, encoding="utf-8")
            replace_retry(tmp, STATUS_FILE)
        except OSError:
            pass


def request_run(name, path=None):
    """Ask the running scheduler to start `name` now (dashboard side). Raises ValueError for a job not in RUN_NOW."""
    if name not in RUN_NOW:
        raise ValueError("only %s can be started from the dashboard" % ", ".join(RUN_NOW))
    from sonomill.core.config_lock import lock_config
    f = Path(path) if path else REQUEST_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    with lock_config(f):                                      # a second job asked for within the minute joins the first
        names = [n for n in _asked(f) if n != name] + [name]
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps({"job": name, "jobs": names, "at": _now()}), encoding="utf-8")
        replace_retry(tmp, f)
    return f


def _asked(f):
    """The jobs a request file names. An updater may leave one written by an older version, which held one job ("job")."""
    try:
        d = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    if not isinstance(d, dict):
        return []
    names = d["jobs"] if isinstance(d.get("jobs"), list) else [d.get("job")]
    return [n for n in dict.fromkeys(x for x in names if isinstance(x, str)) if n in RUN_NOW]


def take_requests(path=None):
    """The jobs asked for since the last look (scheduler side), oldest first. The file is removed either way, so a bad or
    refused request is not read again every minute."""
    from sonomill.core.config_lock import lock_config
    f = Path(path) if path else REQUEST_FILE
    if not f.exists():
        return []
    with lock_config(f):
        names = _asked(f)
        try:
            f.unlink()
        except OSError:
            pass
    return names


def request_restart(by="", path=None, now=None):
    """Ask the running scheduler to restart its services (dashboard side)."""
    f = Path(path) if path else RESTART_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"by": str(by)[:60], "at": time.time() if now is None else now}), encoding="utf-8")
    replace_retry(tmp, f)
    return f


def take_restart(path=None, now=None):
    """A restart request (scheduler side) -> {"by", "at"} or None. The file is removed either way; a stale one is ignored."""
    f = Path(path) if path else RESTART_FILE
    try:
        raw = f.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    try:
        f.unlink()
    except OSError:
        pass
    try:
        req = json.loads(raw)
        at = float(req.get("at"))
    except (ValueError, TypeError, AttributeError):
        return None
    now = time.time() if now is None else now
    return req if 0 <= now - at <= RESTART_MAX_AGE_S else None


def request_stop(by="", path=None, now=None):
    """Ask the running Sonomill to stop altogether: the dashboard's Stop button and `sonomill stop` (23 Dec 2026)."""
    return request_restart(by, path or STOP_FILE, now)


def take_stop(path=None, now=None):
    """A stop request -> {"by", "at"} or None. run() drops one left from before it started."""
    f = Path(path) if path else STOP_FILE
    return take_restart(f, now) if f.exists() else None


def alive(st=None, now=None):
    """Is a scheduler that runs the services at work? Its heartbeat is at most 3 minutes old and it didn't say it stopped."""
    st = (read_status() or {}) if st is None else st
    s = (st.get("jobs") or {}).get("_scheduler") or {}
    try:
        age = ((_dt.datetime.now() if now is None else now) - _dt.datetime.fromisoformat(str(s.get("heartbeat")))).total_seconds()
    except (TypeError, ValueError):
        return False
    return bool(st.get("services")) and age <= 180 and s.get("state") != "stopped"


def read_status():
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _record(name, code, results, secs):
    try:
        from sonomill.ops import runlog
        failed = [r["step"] for r in results if r.get("state") in ("failed", "crashed")]
        why = next((str(r["why"]) for r in results if r.get("state") == "crashed" and r.get("why")), "")
        runlog._append({"name": "scheduler " + name, "event": "end", "t": time.time(), "ok": code == 0, "exit": code,
                        "secs": round(secs, 1), "counts": {}, "notes": (["failed: " + ", ".join(failed)] if failed else []),
                        "error": None if code == 0 else why or ("in the step %s" % ", ".join(failed) if failed else None)})
    except Exception:
        pass


# ------------------------------------------------------------------------------------------------ the daemon
def _listener_page():
    """The listener page's address on this computer, "" when it is off or can't be read."""
    try:
        from sonomill.settings import exposure
        p = exposure.page_address()
        return "http://127.0.0.1:%s/sonomill/" % p["port"] if p["enabled"] and p["host"] in ("127.0.0.1", "localhost", "0.0.0.0", "") else ""
    except Exception:
        return ""


class Scheduler:
    def __init__(self, services=True, timed=True, skip=()):
        self.services, self.timed, self.skip = services, timed, set(skip)
        self.stop = threading.Event()
        self.sched = None
        self.jobs = {}
        self.service_threads = {}       # name -> (thread, its stop event, the job's fingerprint)
        self.svc_running = set()        # services whose process is up right now
        self.timed_defs = {}            # name -> fingerprint of the job APScheduler holds
        self.at_start_done = set()      # one-time at_start jobs that have run in this process
        self.mtimes = None

    def _mt(self):
        return tuple(p.stat().st_mtime if p.exists() else None for p in (DEFAULT_FILE, USER_FILE))

    def _timed(self, job):
        if self.stop.is_set():
            return
        name = job["name"]
        if job.get("at_start"):
            self.at_start_done.add(name)
            self.timed_defs.pop(name, None)
        if not conditions(job.get("when")):
            set_status(name, state="off (condition)", last_check=_now())
            return
        t0 = time.time()
        set_status(name, state="running", last_start=_now())
        try:
            code, results = run_job(job, stop=self.stop)
        except Exception as e:
            code, results = 1, [{"step": "-", "state": "crashed", "why": str(e)[:200]}]
        if any(r.get("state") == "stopped" for r in results):      # Sonomill is being stopped: the last real result stays
            set_status(name, state="stopped", next_run=None)
            return
        _record(name, code, results, time.time() - t0)
        nxt = None
        try:
            j = self.sched.get_job(name)
            nxt = j.next_run_time.replace(microsecond=0).isoformat() if j and j.next_run_time else None
        except Exception:
            pass
        set_status(name, state="idle", last_end=_now(), last_exit=code, steps=results, next_run=nxt)

    def _service(self, name, halt):
        """Keeps a long-running step alive while its job is on and its conditions hold. `halt` is this service's own stop
        event: apply() sets it when the job is switched off, removed, changed or its conditions stop holding."""
        fails = 0
        log = JobLog(name)
        while not (self.stop.is_set() or halt.is_set()):
            job = self.jobs.get(name)
            if not job or not job.get("enabled", True):
                break
            step = job["steps"][0]
            if not (conditions(job.get("when")) and conditions(step.get("when"))):
                set_status(name, state="off (condition)", last_check=_now())
                halt.wait(30)
                continue
            argv = command(step)
            if argv is None or not installed(step):
                set_status(name, state="not installed" if argv else "windows only")
                halt.wait(300)
                continue
            set_status(name, state="running", last_start=_now(), restarts=fails)
            log("=== %s start" % name)
            t0 = time.time()
            self.svc_running.add(name)
            try:
                c, tail = run_process(argv, None, {k: str(v) for k, v in (step.get("env") or {}).items()},
                                      lambda l: log("  " + l), halt)
            finally:
                self.svc_running.discard(name)
            log("=== %s exited %s%s" % (name, c, (": " + tail) if tail else ""))
            if self.stop.is_set() or halt.is_set():
                break
            fails = 0 if time.time() - t0 > 600 else fails + 1     # ran 10 min: a fresh start, not a crash loop
            wait = SERVICE_BACKOFF[min(fails, len(SERVICE_BACKOFF) - 1)]
            set_status(name, state="restarting", last_end=_now(), last_exit=c, restarts=fails, next_run="in %d s" % wait,
                       why=(tail or "")[-300:])
            halt.wait(wait)
        set_status(name, state="stopped", last_end=_now())

    def _announce(self, say=None, uptime=None, every=1.0, slow=120):
        """23 Dec 2026 (fresh-install test): `sonomill run` printed its job names and then nothing, so it looked stuck. Says when
        the dashboard can be opened, or why it can't. A dashboard that has been up longer than this program is another Sonomill
        on the same port; ours then stops with "Port 4540 is busy", and that is what gets said."""
        say = say or (lambda text: print(text, flush=True))
        url = "http://127.0.0.1:%s" % os.environ.get("DASH_PORT", "4540")
        uptime = uptime or (lambda: _uptime(url))
        name, t0, told = "dashboard", time.time(), set()
        log_file = LOG_DIR / (name + ".log")
        say("Starting Sonomill. The first time can take a minute or two ...")
        while not self.stop.is_set():
            st = _status["jobs"].get(name) or {}
            up = uptime() if name in self.svc_running else None
            if up is not None and up <= time.time() - t0 + 5:
                say("\nSonomill is running. Open %s on this computer." % url)
                page = _listener_page()
                if page:
                    say("Your listener page, for you and anyone you invite: %s" % page)
                if sys.stdout and sys.stdout.isatty():
                    say("Keep this window open: closing it, or pressing Ctrl+C, stops Sonomill.")
                return True
            if st.get("state") == "restarting" and "failed" not in told:
                told.add("failed")
                say("\nThe dashboard didn't start: %s" % (st.get("why") or "it stopped with code %s" % st.get("last_exit")))
                say("Sonomill keeps trying. The details are in %s" % log_file)
            elif not told and time.time() - t0 > slow:
                told.add("slow")
                say("\nThe dashboard doesn't answer yet. Sonomill keeps trying. The details are in %s" % log_file)
            self.stop.wait(every)
        return False

    @staticmethod
    def _fingerprint(job):
        return json.dumps(job, sort_keys=True, default=str)

    def _sync_services(self):
        """Starts, stops and restarts service threads so they match self.jobs. Also called every minute, so a service
        whose condition stops holding (a player switch turned off) is stopped without waiting for a file change."""
        want = {}
        for name, j in self.jobs.items():
            if j.get("service") and j.get("enabled", True) and self.services and name not in self.skip:
                want[name] = j
        for name, (t, halt, fp) in list(self.service_threads.items()):
            j = want.get(name)
            gone = j is None or fp != self._fingerprint(j) or not t.is_alive()
            cond_off = j is not None and name in self.svc_running and not (
                conditions(j.get("when")) and conditions(j["steps"][0].get("when")))
            if gone or cond_off:
                halt.set()
                t.join(20)
                del self.service_threads[name]
                if j is None:
                    jj = self.jobs.get(name)
                    set_status(name, state="removed" if jj is None else "disabled" if not jj.get("enabled", True)
                               else "runs elsewhere")
        for name, j in want.items():
            if name not in self.service_threads:
                halt = threading.Event()
                t = threading.Thread(target=self._service, args=(name, halt), name="svc-" + name, daemon=True)
                self.service_threads[name] = (t, halt, self._fingerprint(j))
                t.start()

    def apply(self):
        """(Re)loads the job files and brings APScheduler and the service threads in line with them. Timed jobs whose
        definition did not change keep their place (an interval is not restarted), and a one-time at_start job that has
        not run yet stays pending."""
        jobs = {j["name"]: j for j in load_jobs()}
        self.jobs = jobs
        self.mtimes = self._mt()
        want = {}
        for name, j in jobs.items():
            base = dict(title=j.get("title", name), trigger=trigger_text(j), enabled=j.get("enabled", True))
            if not j.get("enabled", True):
                set_status(name, state="disabled", **base)
            elif j.get("service"):
                set_status(name, **(base if self.services and name not in self.skip else dict(base, state="runs elsewhere")))
            elif self.timed and not (j.get("at_start") and name in self.at_start_done):
                want[name] = j
            elif self.timed:
                set_status(name, **base)
        for aj in self.sched.get_jobs():
            if aj.id == "_reload":
                continue
            j = want.get(aj.id)
            if j is None or self.timed_defs.get(aj.id) != self._fingerprint(j):
                self.sched.remove_job(aj.id)
                self.timed_defs.pop(aj.id, None)
        for name, j in want.items():
            if self.sched.get_job(name) is None:
                if j.get("at_start"):
                    run_at = _dt.datetime.now() + _dt.timedelta(seconds=parse_duration(j["at_start"]))
                    self.sched.add_job(self._timed, "date", run_date=run_at, args=[j], id=name, name=name)
                else:
                    self.sched.add_job(self._timed, make_trigger(j), args=[j], id=name, name=name, max_instances=1,
                                       coalesce=True, misfire_grace_time=int(j.get("misfire_grace", MISFIRE_GRACE)))
                self.timed_defs[name] = self._fingerprint(j)
            jj = self.sched.get_job(name)
            nxt = jj.next_run_time.replace(microsecond=0).isoformat() if jj and jj.next_run_time else None
            set_status(name, next_run=nxt, state=_status["jobs"].get(name, {}).get("state", "idle"),
                       title=j.get("title", name), trigger=trigger_text(j), enabled=True)
        self._sync_services()

    def _run_requested(self):
        """15 Dec 2026 (roadmap 44b): start a job the dashboard asked for (REQUEST_FILE) by moving its next run to now."""
        return [self._run_asked(name) for name in take_requests()]

    def _run_asked(self, name):
        j = self.jobs.get(name)
        aj = self.sched.get_job(name) if self.timed else None
        if not j or not j.get("enabled", True) or aj is None:
            set_status(name, requested=_now(), request_result="not scheduled here")
            print("scheduler: a run of %s was asked for, but it isn't scheduled here" % name, flush=True)
            return False
        if _status["jobs"].get(name, {}).get("state") == "running":
            set_status(name, requested=_now(), request_result="already running")
            return False
        aj.modify(next_run_time=_dt.datetime.now(aj.next_run_time.tzinfo if aj.next_run_time else None))
        set_status(name, requested=_now(), request_result="started")
        print("scheduler: starting %s now (asked for from the dashboard)" % name, flush=True)
        return True

    def _restart_services(self, req):
        """Roadmap 64: stop every service thread and start it again (each service's process is stopped with its tree)."""
        names = sorted(self.service_threads)
        for name, (t, halt, _fp) in list(self.service_threads.items()):
            halt.set()
        for name, (t, halt, _fp) in list(self.service_threads.items()):
            t.join(20)
            del self.service_threads[name]
        self._sync_services()
        set_status("_scheduler", last_restart=_now(), restart_by=str(req.get("by") or ""), restarted=names)
        print("scheduler: restarted %s (asked for from the dashboard%s)" % (", ".join(names) or "no services",
              " by " + req["by"] if req.get("by") else ""), flush=True)
        return names

    def _reload(self):
        set_status("_scheduler", state="running", heartbeat=_now())     # the health check reads this
        try:
            req = take_restart()
            if req and self.services:
                self._restart_services(req)
        except Exception as e:
            print("scheduler: restart asked for from the dashboard failed: %s" % e, flush=True)
        try:
            self._run_requested()
        except Exception as e:
            print("scheduler: a run asked for from the dashboard failed to start: %s" % e, flush=True)
        if self._mt() != self.mtimes:
            try:
                self.apply()
                print("scheduler: reloaded the job files", flush=True)
            except Exception as e:
                print("scheduler: kept the old jobs, the new files have a problem: %s" % e, flush=True)
                self.mtimes = self._mt()
        else:
            try:
                self._sync_services()
            except Exception as e:
                print("scheduler: service check failed: %s" % e, flush=True)

    def run(self):
        from apscheduler.schedulers.background import BackgroundScheduler
        self.sched = BackgroundScheduler(job_defaults={"max_instances": 1, "coalesce": True})
        self.sched.start()
        prev = (read_status() or {}).get("jobs") or {}       # keep the last results across a restart
        _status["jobs"] = {k: {x: v[x] for x in ("last_start", "last_end", "last_exit", "steps") if x in v} for k, v in prev.items()}
        _status.update(pid=os.getpid(), started=_now(), host=os.environ.get("HOSTNAME", ""), services=self.services)
        self.apply()
        # 9 Dec 2026 (G3a): misfire_grace_time=None runs the heartbeat however late it wakes. With APScheduler's 1 s default a
        # clock step or a busy CPU dropped every run, the heartbeat went stale and Docker marked the scheduler unhealthy.
        self.sched.add_job(self._reload, "interval", seconds=60, id="_reload", next_run_time=_dt.datetime.now(),
                           misfire_grace_time=None)
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, lambda *a: self.stop.set())
            except (ValueError, OSError):
                pass
        print("scheduler: %d jobs loaded (%s)" % (len(self.jobs), ", ".join(sorted(self.jobs))), flush=True)
        if "dashboard" in self.service_threads:
            threading.Thread(target=self._announce, name="announce", daemon=True).start()
        take_stop()                                    # one left from before this start
        while not self.stop.is_set():
            self.stop.wait(1)
            if self.services and not self.stop.is_set() and take_stop():
                print("scheduler: stopping, asked for from the dashboard or the command line", flush=True)
                self.stop.wait(2)                      # let the dashboard finish answering the press
                self.stop.set()
        print("scheduler: stopping", flush=True)
        self.sched.shutdown(wait=False)
        for t, halt, _ in self.service_threads.values():
            halt.set()
        for t, halt, _ in self.service_threads.values():
            t.join(15)
        set_status("_scheduler", state="stopped", stopped=_now())
        return 0


# ------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--no-services", action="store_true", help="timed jobs only (Docker runs the services as their own containers)")
    r.add_argument("--only-services", action="store_true")
    r.add_argument("--skip-services", default=os.environ.get("SONO_SCHED_SKIP", ""),
                   help="comma list of service jobs that run elsewhere (Docker: dashboard,listen-receiver have their own containers)")
    sub.add_parser("list")
    n = sub.add_parser("now")
    n.add_argument("job")
    n.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    sub.add_parser("health", help="exit 0 when a running scheduler wrote its heartbeat in the last 3 minutes (Docker health check)")
    a = ap.parse_args(argv)
    if a.cmd == "health":
        hb = ((read_status() or {}).get("jobs") or {}).get("_scheduler", {}).get("heartbeat")
        try:
            age = (_dt.datetime.now() - _dt.datetime.fromisoformat(hb)).total_seconds()
        except Exception:
            print("no heartbeat")
            return 1
        print("heartbeat %d s ago" % age)
        return 0 if age < 180 else 1
    if a.cmd == "run":
        no_svc = a.no_services or os.environ.get("SONO_SCHED_SERVICES", "1") == "0"
        skip = [x.strip() for x in a.skip_services.split(",") if x.strip()]
        return Scheduler(services=not no_svc, timed=not a.only_services, skip=skip).run()
    if a.cmd == "list":
        for j in load_jobs():
            nxt = ""
            trig = make_trigger(j)
            if trig is not None and j.get("enabled", True):
                t = trig.get_next_fire_time(None, _dt.datetime.now().astimezone())
                nxt = t.strftime("%a %Y-%m-%d %H:%M") if t else ""
            print("%-22s %-9s %-22s %-20s %s" % (j["name"], "on" if j.get("enabled", True) else "off", trigger_text(j), nxt,
                                                  ", ".join(s["name"] for s in j["steps"])))
        return 0
    if a.cmd == "now":
        jobs = {j["name"]: j for j in load_jobs()}
        if a.job not in jobs:
            print("no job %r; jobs: %s" % (a.job, ", ".join(sorted(jobs))))
            return 2
        code, res = run_job(jobs[a.job], dry=a.dry_run, echo=True)
        for x in res:
            print("  %-28s %s%s" % (x["step"], x["state"], (" exit %s" % x["exit"]) if "exit" in x else ""))
        return code
    if a.cmd == "status":
        st = read_status()
        if not st:
            print("no status yet (%s)" % STATUS_FILE)
            return 1
        print("scheduler pid %s, started %s, updated %s" % (st.get("pid"), st.get("started"), st.get("updated")))
        for name, j in sorted(st.get("jobs", {}).items()):
            if name.startswith("_"):
                continue
            print("  %-22s %-16s last exit %-5s last end %-20s next %s" % (name, j.get("state", ""), j.get("last_exit", "-"),
                                                                          j.get("last_end", "-"), j.get("next_run", "-")))
        return 0


if __name__ == "__main__":
    sys.exit(main())
