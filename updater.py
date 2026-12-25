r"""updater.py (14 Dec 2026, roadmap item 30): install a newer Sonomill release, safely, as its own program.

The dashboard never installs anything itself. It writes a request (Admin > Settings > Updates > Install now) and this
updater, run every 15 minutes by the server's scheduler, picks it up:
    Windows  contrib\windows\Register-UpdaterTask.ps1 registers "Sonomill Updater" (python updater.py tick)
    Linux    a cron line or systemd timer:  */15 * * * *  cd /path/to/sonomill && python3 updater.py tick
With "auto" on (Settings > Updates) a tick also installs by itself inside the maintenance window, within the channel's
rules (updatecheck.allowed): Stable takes patch updates (0.2.0 -> 0.2.1), and minor ones only when you allow them;
Beta also takes pre-releases. A new major version is never installed this way.

One install, in order. Any failure before the switch stops with nothing changed; any failure after it rolls back.
  1. checks   this folder is a git checkout of 1maginated/sonomill with no edited tracked files; the release tag exists; and no
              job on this computer needs a file the release removes (sonomill/ops/lost_files.py). When one does, nothing is
              installed until you press Install again, which goes ahead.
  2. backup   python -m sonomill.ops.backup run when backups are set up (restic installed and run once), and always a copy of the settings files in
              local/update-backups/<time>/ (local/ is git-ignored)
  3. probe    which of the dashboard (4540 /healthz) and the listener page (/api/ping on its own port) answer now
  4. switch   stop the services, git checkout <tag>, pip install -r requirements.txt, start the services, and on Windows
              restart the listen receiver and the Now Playing poll (BACKGROUND)
  5. health   everything that answered in step 3 must answer again within 3 minutes, the listen receiver included
  6. back     when 4 or 5 fails: checkout the commit from before, pip install, start, check again
ntfy (or the alert webhook) gets one message either way. Everything is written to <Sonomill folder>\update-run.json
(the dashboard shows it) and update-run.log.

Layouts ("updates": {"layout": ...} in config.json, or --layout; "auto" picks):
  windows  scheduled tasks 'Navidrome Dashboard' and 'Sonomill Listener Page' are stopped and started, and the tasks in
           BACKGROUND are restarted when they run
  docker   on the host, next to docker-compose.yml: after the checkout, docker compose up -d --build
  git      a plain checkout run some other way: the files and packages are switched, restart Sonomill yourself (Settings >
           Updates says so until you did)
Inside a container or a pipx install this updater refuses: update the host checkout, or `pipx upgrade sonomill`.

    python updater.py status | tick | run [--target v0.2.1] [--major] [--layout L] | rollback | request v0.2.1 | cancel
Standard library only.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import argparse, json, os, re, shutil, subprocess, sys, time, urllib.request

import updatecheck as UC

ROOT = _P(__file__).resolve().parent
REPO_SLUG = "1maginated/sonomill"
TASKS = ("Navidrome Dashboard", "Sonomill Listener Page")
# 25 Dec 2026: Sonomill's other long-running tasks -> the file that shows which process is theirs. An update left them on the
# code from before it, so Instant Mix (the listen receiver answers it) kept its old answers for days. They keep running during
# the checkout and pip, and are restarted right after, so the receiver misses a few seconds of plays instead of minutes.
BACKGROUND = {"YouTube Listen Receiver": "listen_receiver", "Navidrome Now Playing Poll": "nowplaying_poll"}
LOADED_AT = time.time()                       # when the program that runs this code started, for restart_needed()
PROBES = {"dashboard": ["http://127.0.0.1:%s/healthz" % os.environ.get("DASH_PORT", "4540")],
          "listener page": ["http://127.0.0.1:4541/sonomill/api/ping", "http://127.0.0.1:4541/api/ping"]}
HEALTH_WAIT_S = 180
REQUEST_MAX_AGE_S = 24 * 3600
TICK_S = 900                                  # the Sonomill Updater task runs a tick every 15 minutes
UPDATER_TASK = "Sonomill Updater"             # contrib/windows/Register-UpdaterTask.ps1
STARTING_S = 180                              # after Install now starts the task, it counts as starting this long
RUNNING_MAX_S = 7200                          # a run record still "running" after 2 hours is from a crashed run
LAYOUTS = ("windows", "docker", "git")
SETTINGS_FILES = ("dashboard/config.json", "users.json", "users.secrets.json", "dashboard/keys.secrets.json",
                  "schedule.json", "dashboard/proxy.token")
# State the app rewrites while it runs. Git does not track these (an old release did track both), so an
# edited copy never blocks an update, and _checkout keeps the live copy when git would remove or overwrite it.
RUNTIME_FILES = ("password-resets.json", "update-check.json")

try:
    import sonopaths as _sp
    _NAV = _P(_sp.NAV)
except Exception:
    _NAV = ROOT
STATE = str(_NAV / "update-run.json")
REQUEST = str(_NAV / "update-request.json")
LOCK = str(_NAV / "update-run.lock")
LOG = str(_NAV / "update-run.log")
BACKUP_PROGRESS = str(_NAV / "digest" / "backup-progress.json")      # sonomill/ops/backup.py writes it while a backup runs
# 20 Dec 2026 (roadmap 64): Restart Sonomill from Admin > System when the dashboard and listener page run as Windows
# scheduled tasks or Docker containers (when Sonomill's own scheduler runs them, it restarts them instead: scheduler.py).
RESTART_REQUEST = str(_NAV / "updater-restart.json")
RECEIVER_STATUS = str(_NAV / "digest" / "listen-receiver-status.json")     # sonomill/listening/listen_receiver.py writes it
RESTART_MAX_AGE_S = 3600
RESTART_WAIT_S = 120


class Stop(Exception):
    """A step failed before anything changed: nothing to undo."""


# ---- seams (replaced in tests) ---------------------------------------------------------------------------------------
def _run(cmd, timeout=900):
    """-> (exit code, last lines of output). cmd is a list; never a shell string."""
    try:
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return p.returncode, ((p.stdout or "") + (p.stderr or ""))[-2000:]
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, type(e).__name__


def _probe(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def _sleep(s):
    time.sleep(s)


def _notify(title, text, level):
    try:
        from sonomill.ops import health_alerts
        health_alerts.send(health_alerts.targets(), title, text, level)
    except Exception:
        pass


def _lost_after(tag):
    """What jobs on this computer need and `tag` removes (24 Dec 2026). Never a reason for an update to fail."""
    try:
        from sonomill.ops import lost_files
        return lost_files.after_update(tag, app=ROOT)
    except Exception as e:
        _log("could not check the jobs on this computer against %s (%s)" % (tag, type(e).__name__))
        return []


def _lost_words(rows):
    from sonomill.ops import lost_files
    return lost_files.words(rows), lost_files.sig(rows)


def _backup_tool():
    """Run the backup (sonomill.ops.backup) when backups are set up. -> (ran, ok)."""
    code, out = _run([sys.executable, "-m", "sonomill.ops.backup", "status", "--json"], timeout=60)
    try:
        st = json.loads(out[out.index("{"):]) if code == 0 else {}
    except ValueError:
        st = {}
    if not (st.get("restic") and st.get("password_set")):    # restic missing or never run: the settings copy stands in
        return False, True
    code, _ = _run([sys.executable, "-m", "sonomill.ops.backup", "run"], timeout=3600)
    return True, code == 0



# ---- small files -----------------------------------------------------------------------------------------------------
def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, d):
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        os.replace(tmp, path)
    except OSError:
        pass


def load():
    return _read(STATE)


def _log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except OSError:
        pass


def _lock():
    """One install at a time. A lock older than 2 hours is from a crashed run and is taken over."""
    try:
        if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) > 7200:
            os.remove(LOCK)
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except OSError:
        return False


def _unlock():
    try:
        os.remove(LOCK)
    except OSError:
        pass


# ---- requests from the dashboard -------------------------------------------------------------------------------------
def request(tag, by="", now=None):
    """Ask the updater to install `tag` at its next tick (Install now). -> error text or None."""
    if not UC.vkey(tag):
        return "not a version"
    _write(REQUEST, {"tag": tag, "by": str(by)[:60], "at": time.time() if now is None else now})
    return None


def pending():
    r = _read(REQUEST)
    return r if r.get("tag") else None


def cancel():
    try:
        os.remove(REQUEST)
        return True
    except OSError:
        return False


def start_now(now=None):
    """15 Dec 2026: Install now starts the Sonomill Updater task at once instead of waiting up to 15 minutes for its next
    tick. Windows only: Task Scheduler runs the task on its own, as the same user, never inside the dashboard, so the
    dashboard can be stopped while it works. -> True when the task was started; otherwise the next tick takes the
    request as before."""
    req = pending()
    if not req or layout() != "windows":
        return False
    now = time.time() if now is None else now
    _write(REQUEST, dict(req, kicked_at=now))
    code, out = _run(["schtasks", "/Run", "/TN", UPDATER_TASK], timeout=30)
    if code != 0:
        _log("could not start the %s task: %s" % (UPDATER_TASK, out.strip()[-200:]))
        again = pending()
        if again and again.get("tag") == req["tag"]:
            again.pop("kicked_at", None)
            _write(REQUEST, again)
        return False
    return True


def request_restart(by="", now=None):
    """Ask the updater to restart the dashboard and the listener page at its next tick (or at once: kick())."""
    _write(RESTART_REQUEST, {"by": str(by)[:60], "at": time.time() if now is None else now})


def restart_pending():
    r = _read(RESTART_REQUEST)
    return r if r.get("at") else None


def kick():
    """Start the Sonomill Updater task now (Windows), so a request doesn't wait for the next 15-minute tick. -> started."""
    if layout() != "windows":
        return False
    code, out = _run(["schtasks", "/Run", "/TN", UPDATER_TASK], timeout=30)
    if code != 0:
        _log("could not start the %s task: %s" % (UPDATER_TASK, out.strip()[-200:]))
        return False
    return True


def restart(lay=None, by="", now=None):
    """Stop and start the dashboard, the listener page and (Windows) the background tasks, then check that what answered before answers again.
    -> the record, also saved as update-run.json "last_restart". ntfy hears only about a failure."""
    lay = layout(lay)
    rec = {"by": str(by)[:60], "layout": lay, "started_at": time.time() if now is None else now, "result": "running"}

    def finish(result, msg):
        rec["result"], rec["message"], rec["ended_at"] = result, msg, time.time()
        _write(STATE, dict(load(), last_restart=rec))
        _log("restart: %s (%s)" % (result, msg))
        if result == "failed":
            _notify("Sonomill restart FAILED", msg, "bad")
        return rec

    if lay not in ("windows", "docker"):
        return finish("stopped", "This install is a %s; restart it the way you started it." % lay)
    if not _lock():
        return finish("stopped", "An update is running; it restarts the dashboard and the listener page itself.")
    try:
        expected = _answering(lay)
        if lay == "windows":
            _stop(lay)
            ok = _start(lay)
            rec["background"] = _background(lay)
        else:
            ok = _run(["docker", "compose", "restart"], timeout=600)[0] == 0
        if not ok:
            return finish("failed", "The dashboard and the listener page did not start again.")
        ok, down = _healthy(expected, RESTART_WAIT_S, lay)
        if not ok:
            return finish("failed", "After the restart the %s did not answer." % ", ".join(down))
        late = [n for n, res in (rec.get("background") or {}).items() if res == "failed"]
        return finish("done", "Restarted the %s.%s" % (", ".join(expected) or "services", _late(late)))
    finally:
        _unlock()


def progress(now=None):
    """Where an install stands, for Settings > Updates and the popup. -> {state: None | "queued" | "installing", tag,
    version, step, since, usual, slow, backup, starts_by, starting_now}. step: what it is doing now; since: when that step
    began; usual: how many seconds it took last time (None = never timed); slow: it takes much longer than that; backup:
    {"phase", "percent"} while the backup runs. queued: Install now was pressed and the updater has not taken it yet;
    starts_by is the next 15-minute tick when the updater ran in the last hour. installing: a run is under way."""
    now = time.time() if now is None else now
    st = load()
    out = {"state": None, "tag": None, "version": None, "step": None, "since": None, "usual": None, "slow": False,
           "backup": None, "starts_by": None, "starting_now": False}
    last = st.get("last") if isinstance(st.get("last"), dict) else {}
    started = float(last.get("started_at") or 0)
    if last.get("result") == "running" and 0 <= now - started < RUNNING_MAX_S:
        steps = last.get("steps") if isinstance(last.get("steps"), list) else []
        out.update(state="installing", tag=last.get("tag"), version=last.get("to_version") or UC.norm(last.get("tag") or ""),
                   step=(steps[-1] or {}).get("step") if steps and isinstance(steps[-1], dict) else None)
        doing = last.get("now") if isinstance(last.get("now"), dict) else {}
        if doing.get("step"):
            since = float(doing.get("since") or started)
            usual = (st.get("usual") if isinstance(st.get("usual"), dict) else {}).get(doing["step"])
            out.update(step=doing["step"], since=since, usual=usual,
                       slow=now - since > (max(2 * usual, usual + 60) if isinstance(usual, (int, float)) else 300))
            if doing["step"] == "backup":
                b = _read(BACKUP_PROGRESS)
                if b.get("phase") and float(b.get("t") or 0) >= since - 5:      # not one a killed run left behind
                    out["backup"] = {"phase": b["phase"], "percent": b.get("percent")}
        return out
    req = pending()
    if req:
        seen = float(st.get("seen_at") or 0)
        kicked = float(req.get("kicked_at") or 0)
        out.update(state="queued", tag=req["tag"], version=UC.norm(req["tag"]),
                   starting_now=bool(kicked and 0 <= now - kicked < STARTING_S),
                   starts_by=(seen + TICK_S) if seen and 0 <= now - seen < 3600 else None)
    return out


# ---- layout ----------------------------------------------------------------------------------------------------------
def layout(arg=None):
    v = arg or os.environ.get("SONO_UPDATE_LAYOUT") or ((UC._read_config().get("updates") or {}).get("layout")
                                                         if isinstance(UC._read_config().get("updates"), dict) else None)
    if v in LAYOUTS + ("container", "pipx"):
        return v
    if os.path.exists("/.dockerenv") or os.environ.get("SONO_IN_DOCKER"):
        return "container"
    if not (ROOT / ".git").exists():
        return "pipx"
    return "windows" if os.name == "nt" else "git"


def _ps(verb):
    return [["powershell", "-NoProfile", "-NonInteractive", "-Command", "%s-ScheduledTask -TaskName '%s'" % (verb, t)]
            for t in TASKS]


def _stop(lay):
    for cmd in (_ps("Stop") if lay == "windows" else []):
        _run(cmd, timeout=120)                    # a task that is not running is fine


def _start(lay):
    if lay == "windows":
        return all(_run(cmd, timeout=120)[0] == 0 for cmd in _ps("Start"))
    if lay == "docker":
        return _run(["docker", "compose", "up", "-d", "--build"], timeout=3600)[0] == 0
    return True


# One background task: stop it, end what it leaves behind, start it. The tasks run Python through a hidden-window script, and
# stopping the task ends that script only: the old Python keeps the port, and the new one gives up (seen on a real server, 25 Dec
# 2026). So the task's processes are looked up first: by the task's own command line, by this folder, and whatever those started,
# through any program in between. "python -m sonomill..." names no folder, so a Python that an earlier stop left behind is known by
# the end of the task's command line and by having no parent any more. A second copy of Sonomill has one, and is left alone.
# "restarted" means that the old ones are gone and the new one is still there two seconds later.
# Prints one of: absent, off, restarted, failed.
_RESTART_PS = r"""
$ErrorActionPreference='SilentlyContinue'; $n='@TASK@'; $w='@FILE@'; $app='@APP@'.ToLower()
$t=Get-ScheduledTask -TaskName $n
if(-not $t){'absent';exit 0}
if([string]$t.State -eq 'Disabled'){'off';exit 0}
function Plain($x){ (([string]$x) -replace '"','' -replace '/','\' -replace '\s+',' ').Trim().ToLower() }
$own=@($t.Actions | ForEach-Object { Plain $_.Arguments } | Where-Object { $_ })
$ends=@($own | ForEach-Object { if($_ -match ('(\S*'+$w+'.*)$')){ $Matches[1] } })
function EndsLike($c,$list){ foreach($x in $list){ if($c.EndsWith($x)){ return $true } }; $false }
function Mine {
  $all=@(Get-CimInstance Win32_Process); $by=@{}; foreach($p in $all){ $by[[int]$p.ProcessId]=$p }
  $got=@{}
  foreach($p in $all){ $c=Plain $p.CommandLine
    if($p.Name -notmatch '^(py|wscript|cscript)' -or $c -notmatch $w){ continue }
    $up=$by[[int]$p.ParentProcessId]; $alone=(-not $up) -or ($up.CreationDate -gt $p.CreationDate)
    if($c.Contains($app) -or (EndsLike $c $own) -or ($alone -and (EndsLike $c $ends))){ $got[[int]$p.ProcessId]=$p } }
  do { $more=$false
    foreach($p in $all){ $up=$got[[int]$p.ParentProcessId]
      if($up -and -not $got.ContainsKey([int]$p.ProcessId) -and $up.CreationDate -le $p.CreationDate){ $got[[int]$p.ProcessId]=$p; $more=$true } }
  } while($more)
  $got.Values }
function Alive($p){ $q=Get-CimInstance Win32_Process -Filter ('ProcessId='+$p.ProcessId); $q -and $q.CreationDate -eq $p.CreationDate }
$old=@(Mine)
if([string]$t.State -ne 'Running' -and -not $old.Count){'off';exit 0}
Stop-ScheduledTask -TaskName $n
foreach($p in $old){ if(Alive $p){ Stop-Process -Id $p.ProcessId -Force } }
for($i=0;$i -lt 40 -and ([string](Get-ScheduledTask -TaskName $n).State -eq 'Running' -or @($old | Where-Object { Alive $_ }).Count);$i++){ Start-Sleep -Milliseconds 250 }
if(@($old | Where-Object { Alive $_ }).Count){'failed';exit 0}
Start-ScheduledTask -TaskName $n
$ids=@($old | ForEach-Object { $_.ProcessId })
for($i=0;$i -lt 30;$i++){ Start-Sleep -Milliseconds 500
  $new=@(Mine | Where-Object { $_.Name -match '^py' -and $ids -notcontains $_.ProcessId })
  if($new.Count){ Start-Sleep -Seconds 2; if(@($new | Where-Object { Alive $_ }).Count){'restarted'}else{'failed'}; exit 0 } }
'failed'
"""


def _app_path():
    return str(ROOT).rstrip("\\/")


def _refresh(name):
    """Restart one BACKGROUND task when it runs. -> "restarted", "off" (not running, or switched off), "absent" or "failed"."""
    ps = _RESTART_PS
    for key, value in (("@TASK@", name), ("@FILE@", BACKGROUND[name]), ("@APP@", _app_path())):
        ps = ps.replace(key, value.replace("'", "''"))
    code, out = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps.strip()], timeout=120)
    word = (out.split() or [""])[-1] if code == 0 else ""
    res = word if word in ("absent", "off", "restarted") else "failed"
    _log("%s: %s" % (name, res if res != "failed" else "not restarted (%s)" % out.strip()[-200:]))
    return res


def _background(lay, only=None):
    """After the switch, the other long-running tasks start again on the files that are here now. Docker makes every container
    new, and Sonomill's own scheduler restarts all its services, so this is for Windows tasks. -> {task: _refresh()}."""
    return {n: _refresh(n) for n in (BACKGROUND if only is None else only)} if lay == "windows" else {}


def _late(res):
    return " %s didn't start again, so it may still run the old version; restart the computer or start that task by hand." % (
        " and ".join(res)) if res else ""


def catch_up():
    """The update to the first version that knows a BACKGROUND task is still done by the updater from before it, which leaves
    that task alone. So the next tick restarts it, once. -> {task: _refresh()}."""
    st = load()
    last = st.get("last") if isinstance(st.get("last"), dict) else {}
    done = last.get("background") if isinstance(last.get("background"), dict) else {}
    left = [n for n in BACKGROUND if n not in done]
    if last.get("result") != "done" or last.get("layout") != "windows" or not left or not _lock():
        return {}
    try:
        res = _background("windows", left)
        _write(STATE, dict(load(), last=dict(last, background=dict(done, **res))))
        return res
    finally:
        _unlock()


def _pip():
    return _run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", "requirements.txt"],
                timeout=1800)[0] == 0


def _page_urls(lay=None):
    """Where the listener page answers on this computer: its own port and address (config.json "listener_web"; the published
    ones in .env for Docker). Never 4541 as a second guess, since another copy of Sonomill could be the one that answers."""
    if layout(lay) == "docker":
        env = {}
        try:
            for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
                key, eq, value = line.partition("=")
                if eq:
                    env[key.strip()] = value.split(" #")[0].strip().strip("'\"")
        except (OSError, ValueError):
            pass
        port, host = env.get("SONO_PAGE_PORT"), env.get("SONO_BIND_IP")
    else:
        web = UC._read_config().get("listener_web")
        web = web if isinstance(web, dict) else {}
        port, host = os.environ.get("SONO_WEB_PORT") or web.get("port"), os.environ.get("SONO_WEB_HOST") or web.get("host")
    port = int(port) if str(port or "").isdigit() else 4541
    hosts = ["127.0.0.1"] + [h for h in [str(host or "")] if h and h not in ("127.0.0.1", "0.0.0.0", "localhost", "::", "::1")]
    return ["http://%s:%d%s/api/ping" % (h, port, path) for h in hosts for path in ("/sonomill", "")]


def _receiver_urls(lay=None):
    """Where the listen receiver answers, from its own status file: it listens on the one address its task gives it."""
    bind = _read(RECEIVER_STATUS).get("bind") if layout(lay) == "windows" else None
    return ["http://%s/health" % bind] if isinstance(bind, str) and re.match(r"^[\w.\[\]:-]+:\d+$", bind) else []


def _answering(lay=None):
    urls = dict(PROBES, **{"listener page": _page_urls(lay), "listen receiver": _receiver_urls(lay)})
    return sorted(name for name, us in urls.items() if any(_probe(u) for u in us))


def _healthy(expected, wait=HEALTH_WAIT_S, lay=None):
    """Everything in `expected` answers within `wait` seconds. -> (ok, [names still down])."""
    waited, step = 0, 10
    while True:
        up = set(_answering(lay))
        down = [n for n in expected if n not in up]
        if not down:
            return True, []
        if waited >= wait:
            return False, down
        _sleep(step)
        waited += step


# ---- the install -----------------------------------------------------------------------------------------------------
def _checks(tag):
    code, url = _run(["git", "remote", "get-url", "origin"], timeout=30)
    if code != 0 or REPO_SLUG not in url:
        raise Stop("this folder is not a checkout of %s" % REPO_SLUG)
    code, dirty = _run(["git", "status", "--porcelain", "--untracked-files=no"], timeout=60)
    if code != 0:
        raise Stop("git status failed")
    dirty = [ln for ln in dirty.splitlines() if ln.strip() and ln[3:].strip().strip('"') not in RUNTIME_FILES]
    if dirty:
        raise Stop("files tracked by git were edited here, so an update could lose them (git status lists them)")
    if _run(["git", "fetch", "--quiet", "--tags", "origin"], timeout=300)[0] != 0:
        raise Stop("could not fetch from GitHub")
    code, sha = _run(["git", "rev-parse", "-q", "--verify", "refs/tags/%s^{commit}" % tag], timeout=30)
    if code != 0 or not sha.strip():
        raise Stop("the release tag %s is not on GitHub" % tag)
    code, head = _run(["git", "rev-parse", "HEAD"], timeout=30)
    if code != 0 or not head.strip():
        raise Stop("could not read the current commit")
    return head.strip().splitlines()[-1], sha.strip().splitlines()[-1]


def _backup(stamp):
    dest = ROOT / "local" / "update-backups" / stamp
    copied = []
    try:
        dest.mkdir(parents=True, exist_ok=True)
        for rel in SETTINGS_FILES + RUNTIME_FILES:
            src = ROOT / rel
            if src.is_file():
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest / rel)
                copied.append(rel)
    except OSError as e:
        raise Stop("could not copy the settings files (%s)" % type(e).__name__)
    ran, ok = _backup_tool()
    if not ok:
        raise Stop("the backup failed, so nothing was installed (sonomill script backup.py status)")
    return {"copy": str(dest.relative_to(ROOT)), "files": copied, "restic": ran}


def _checkout(ref):
    """git checkout `ref`, keeping RUNTIME_FILES as they are. -> True when the checkout worked.

    A release that tracks one of them would make git refuse to switch (or delete it on the way to a release that does
    not), so each live copy is read first, put back to what git expects, and written back after the switch either way."""
    kept = {}
    for rel in RUNTIME_FILES:
        path = ROOT / rel
        try:
            kept[rel] = path.read_bytes()
        except OSError:
            continue
        code, out = _run(["git", "ls-files", "--", rel], timeout=30)
        if code == 0 and out.strip():
            _run(["git", "checkout", "--quiet", "--", rel], timeout=30)  # tracked here: back to this commit's copy
        else:
            try:
                path.unlink()  # untracked here: out of the way of a release that tracks it
            except OSError:
                pass
    ok = _run(["git", "-c", "advice.detachedHead=false", "checkout", "--quiet", ref], timeout=300)[0] == 0
    for rel, data in kept.items():
        path = ROOT / rel
        tmp = path.with_name(path.name + ".tmp")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, path)
        except OSError as e:
            _log("could not put back %s (%s); the copy is in the update backup" % (rel, type(e).__name__))
    return ok


def _switch(lay, ref, rec=None):
    """-> what went wrong, or None. rec["background"] gets what became of the background tasks."""
    _stop(lay)
    if not _checkout(ref):
        return "git checkout failed"
    if not _pip():
        return "pip install failed"
    if not _start(lay):
        return "the services did not start"
    res = _background(lay)
    if rec is not None and res:
        rec["background"] = res
    return None


def install(tag, lay=None, reason="", major=False, now=None, by_itself=False):
    """Install release `tag`. -> the run record (also saved to update-run.json). by_itself: nobody pressed anything, so it
    never goes past a warning."""
    lay = layout(lay)
    earlier = load().get("last")
    have = UC.installed()
    target = UC.norm(tag)
    rec = {"tag": tag, "from_version": have, "to_version": target, "layout": lay, "reason": reason,
           "started_at": time.time() if now is None else now, "result": "running", "steps": []}

    def begin(name):
        """What the run is doing from now on, so the page can say it while a slow step runs."""
        rec["now"] = {"step": name, "since": time.time()}
        _write(STATE, dict(load(), last=rec))

    def step(name, ok=True, detail=""):
        rec["steps"].append({"step": name, "ok": ok, "detail": detail[:300]})
        st, doing = load(), rec.pop("now", None) or {}
        if ok and doing.get("step") == name:             # how long it takes on this computer, for the next update
            st["usual"] = dict(st.get("usual") or {}, **{name: round(max(0.0, time.time() - doing["since"]), 1)})
        _log("%s %s %s %s" % (tag, name, "ok" if ok else "FAILED", detail))
        _write(STATE, dict(st, last=rec))

    def finish(result, msg, level):
        rec.pop("now", None)
        rec["result"], rec["message"], rec["ended_at"] = result, msg, time.time()
        st = dict(load(), last=rec)
        if result == "done":
            st.pop("held", None)
        _write(STATE, st)
        _notify({"done": "Sonomill updated to %s" % target, "rolled_back": "Sonomill update rolled back",
                 "stopped": "Sonomill update stopped", "held": "Sonomill update waits for you", "failed": "Sonomill update FAILED"}[result], msg, level)
        return rec

    if lay not in LAYOUTS:
        return finish("stopped", "This install is a %s; update it as docs/UPDATING.md says." % lay, "warn")
    if not major:
        ok, why = UC.allowed(have, target, "beta", allow_minor=True, manual=True)
        if not ok:
            return finish("stopped", "Not installing %s: %s." % (tag, why), "warn")
    if not _lock():
        # 15 Dec 2026: leave update-run.json alone, so the run that holds the lock still shows as Installing
        rec["result"], rec["message"], rec["ended_at"] = "stopped", "Another update is running.", time.time()
        _log("%s not started: another update is running" % tag)
        return rec
    try:
        _write(STATE, dict(load(), last=rec))       # shows as Installing from the first second (progress())
        try:
            begin("checks")
            before, _sha = _checks(tag)
            rec["from_commit"] = before
            step("checks", detail="from %s" % before[:12])
            lost = _lost_after(tag)
            st = load()
            held = st.get("held") if isinstance(st.get("held"), dict) else {}
            if lost:
                words, sig = _lost_words(lost)
                told = held.get("sig") == sig
                if by_itself or not told:
                    held = {"tag": tag, "version": target, "sig": sig, "text": words, "at": held.get("at") if told else time.time()}
                    _write(STATE, dict(st, held=held))
                    msg = ("Sonomill %s isn't installed yet, because it removes files that jobs on this computer use. %s Change that first, "
                           "or install it anyway on Settings > System > Updates." % (target, words))
                    rec["from_commit"] = (earlier or {}).get("from_commit") or before      # `rollback` still means the last real install
                    if not (by_itself and told):
                        return finish("held", msg, "warn")
                    rec.update(result="held", message=msg, ended_at=time.time())      # said before: no second message each 15 minutes
                    _write(STATE, dict(load(), last=earlier))
                    return rec
            elif held:
                st.pop("held")
                _write(STATE, st)
            begin("backup")
            rec["backup"] = _backup(time.strftime("%Y%m%d-%H%M%S", time.localtime(rec["started_at"])))
            step("backup", detail=rec["backup"]["copy"])
            expected = _answering(lay)
            rec["expected"] = expected
            step("probe", detail=", ".join(expected) or "nothing answered before the update")
        except Stop as e:
            step("checks", False, str(e))
            return finish("stopped", "Nothing changed: %s." % e, "warn")
        begin("switch")
        err = _switch(lay, tag, rec)
        late = [n for n, res in (rec.get("background") or {}).items() if res == "failed"]
        step("switch", err is None, err or "now on %s%s" % (tag, "; not restarted: " + ", ".join(late) if late else ""))
        if err is None:
            begin("health")
            ok, down = _healthy(expected, lay=lay)
            step("health", ok, "" if ok else "not answering: " + ", ".join(down))
            if ok:
                return finish("done", "Sonomill %s is installed (was %s).%s%s%s" % (
                    target, have, " Restart Sonomill to start using it." if lay == "git" else "", _late(late),
                    " " + words if lost else ""), "warn" if lost or late else "ok")
            err = "after the update the %s did not answer" % ", ".join(down)
        # roll back
        begin("rollback")
        back = _switch(lay, before, rec)
        ok, down = (False, []) if back else _healthy(expected, lay=lay)
        step("rollback", back is None and ok, back or ("" if ok else "not answering: " + ", ".join(down)))
        if back is None and ok:
            return finish("rolled_back", "Sonomill %s did not work (%s), so it went back to %s." % (target, err, have), "warn")
        return finish("failed", "Sonomill %s did not work (%s) and going back failed too (%s). Your settings are in %s; "
                      "see docs/UPDATING.md, \"Rolling back\"." % (target, err, back or "not answering", rec["backup"]["copy"]), "bad")
    finally:
        _unlock()


def restart_needed(loaded_at=None):
    """After an update of a plain checkout: the version whose files are here but which doesn't run yet, else None. Nothing
    restarts such an install by itself, and the page used to say only "is installed" (22 Dec 2026)."""
    last = load().get("last")
    last = last if isinstance(last, dict) else {}
    if last.get("result") != "done" or last.get("layout") != "git":
        return None
    try:
        after = float(last.get("ended_at") or 0) > (LOADED_AT if loaded_at is None else loaded_at)
    except (TypeError, ValueError):
        return None
    return {"version": last.get("to_version"), "running": last.get("from_version")} if after else None


def rollback(lay=None):
    """Go back to the commit from before the last install."""
    last = load().get("last") or {}
    if not last.get("from_commit"):
        return "no earlier install to go back to"
    lay = layout(lay)
    if lay not in LAYOUTS:
        return "this install is a %s" % lay
    if not _lock():
        return "another update is running"
    try:
        err = _switch(lay, last["from_commit"])
        _log("manual rollback to %s: %s" % (last["from_commit"][:12], err or "ok"))
        return err
    finally:
        _unlock()


def tick(now=None):
    """Run by the scheduler every 15 minutes: a dashboard request first, else an automatic install in the window."""
    now = time.time() if now is None else now
    _write(STATE, dict(load(), seen_at=now, layout=layout()))
    catch_up()
    rr = restart_pending()
    if rr:                                            # 20 Dec 2026 (roadmap 64): Restart Sonomill comes first
        try:
            os.remove(RESTART_REQUEST)
        except OSError:
            pass
        if 0 <= now - float(rr.get("at") or 0) <= RESTART_MAX_AGE_S:
            return restart(by=rr.get("by") or "", now=now)
        _log("restart request was older than an hour; ignored")
    req = pending()
    if req:
        cancel()
        if now - float(req.get("at") or 0) > REQUEST_MAX_AGE_S:
            _log("request for %s was older than a day; ignored" % req.get("tag"))
            return None
        return install(req["tag"], reason="Install now%s" % (" by " + req["by"] if req.get("by") else ""), now=now)
    cfg = UC.settings()
    if not (cfg["check"] and cfg["auto"] and UC.in_window(cfg["window"], now)):
        return None
    st = UC.check(now=now, retry_s=TICK_S - 60)       # a check that failed earlier is tried again at each tick of the window
    target = UC.best_allowed(UC.load(), st["installed"], cfg["channel"], cfg["allow_minor"])
    last = load().get("last") or {}
    if not target or (last.get("tag") == target["tag"] and last.get("result") in ("rolled_back", "failed")):
        return None                                   # a version that failed here is not retried by itself
    return install(target["tag"], reason="automatic, in the %s window" % cfg["window"], now=now, by_itself=True)


def status():
    return {"layout": layout(), "state": load(), "request": pending(), "progress": progress(), "check": UC.status()}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install a newer Sonomill release (docs/UPDATING.md).")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("status")
    sub.add_parser("tick")
    r = sub.add_parser("run")
    r.add_argument("--target", help="a release tag such as v0.2.1 (default: the newest on your channel)")
    r.add_argument("--major", action="store_true", help="also allow a new major version")
    r.add_argument("--layout", choices=LAYOUTS)
    rb = sub.add_parser("rollback")
    rb.add_argument("--layout", choices=LAYOUTS)
    rq = sub.add_parser("request")
    rq.add_argument("tag")
    sub.add_parser("cancel")
    a = ap.parse_args(argv)
    if a.cmd == "tick":
        res = tick()
    elif a.cmd == "run":
        tag = a.target
        if not tag:
            latest = UC.check(force=True).get("latest") or {}
            tag = latest.get("tag")
            if not tag:
                print("No release found on your channel.")
                return 1
        res = install(tag, lay=a.layout, reason="by hand", major=a.major)
    elif a.cmd == "rollback":
        err = rollback(a.layout)
        print(err or "Went back.%s" % (" Restart Sonomill to run the older version." if layout(a.layout) == "git" else ""))
        return 1 if err else 0
    elif a.cmd == "request":
        err = request(a.tag, by="command line")
        print(err or "Requested; the next tick installs it.")
        return 1 if err else 0
    elif a.cmd == "cancel":
        print("Cancelled." if cancel() else "Nothing was requested.")
        return 0
    else:
        res = status()
    print(json.dumps(res, indent=1))
    return 0 if not isinstance(res, dict) or res.get("result") in (None, "done") else 1


if __name__ == "__main__":
    raise SystemExit(main())
