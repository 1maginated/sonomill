r"""sonomill/ops/background.py (23 Dec 2026, from the fresh-install test): Sonomill without a window.

`sonomill service install` used to make a scheduled task that ran sonomill.exe, a console program, in your own session: a
black window at every sign-in, and closing it stopped Sonomill. Now the task runs this module with pythonw.exe, which has no
window. It starts Sonomill's scheduler hidden, writes what it says to digest/scheduler/sonomill.log, and starts it again if it
ever stops with an error. It ends by itself when Sonomill is stopped on purpose (`sonomill stop`, or System > Machines).

    supervise(home)            run the scheduler hidden and keep it going (what the task and `sonomill start` run)
    launch(home)               start that in the background, whatever window this was called from
    running()                  does Sonomill's dashboard answer on this computer?
    start(home) / stop(home)   the two commands, with a wait until it is up or gone. -> (ok, sentence)
    open_dashboard(home)       the shortcut: start Sonomill if it is off, then open the dashboard in the browser
    shortcuts(home, on)        the Windows shortcuts on the desktop and in the Start menu

Standard library only.
"""
import json
import os
import struct
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

NO_WINDOW = 0x08000000           # CREATE_NO_WINDOW: a console nobody sees, which every job started from it shares
DETACHED = 0x00000008 | 0x00000200      # DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP: Ctrl+C in the caller's window doesn't reach it
WAITS_S = (30, 60, 120, 300)
NAME = "Sonomill"


def python(windowless=False, exe=None):
    """This Python as python.exe, or pythonw.exe for a program without a window. The one that runs now where there is only one."""
    exe = Path(exe or sys.executable)
    if exe.name.lower() not in ("python.exe", "pythonw.exe"):
        return str(exe)
    want = exe.with_name("pythonw.exe" if windowless else "python.exe")
    return str(want if want.exists() else exe)


def command(home):
    """The supervisor as a command, for the scheduled task and for launch()."""
    return [python(windowless=True), "-m", "sonomill", "run", "--background", "--home", str(home)]


def url():
    return "http://127.0.0.1:%s" % os.environ.get("DASH_PORT", "4540")


def running(timeout=2):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url() + "/healthz", timeout=timeout) as r:
            return "uptime" in json.loads(r.read(10_000))
    except (OSError, ValueError, TypeError):
        return False


def _log(home):
    p = Path(home) / "digest" / "scheduler" / "sonomill.log"
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        if p.exists() and p.stat().st_size > 1_000_000:
            p.replace(p.with_suffix(".old.log"))
    except OSError:
        pass
    return p


def _env(home):
    path = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")       # yt-dlp is next to pipx's Python
    return dict(os.environ, SONO_HOME=str(home), PATH=path, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")


def _run_once(home):
    with open(_log(home), "ab") as f:
        return subprocess.call([python(), "-m", "sonomill.ops.scheduler", "run"], cwd=str(home), env=_env(home), stdin=subprocess.DEVNULL,
                               stdout=f, stderr=subprocess.STDOUT, creationflags=NO_WINDOW if os.name == "nt" else 0)


def supervise(home, once=_run_once, sleep=time.sleep, clock=time.time, up=running, stopped=None):
    """Keep the scheduler running until it is stopped on purpose (exit 0). Never beside another Sonomill on this computer."""
    if stopped is None:
        from sonomill.ops import scheduler
        stopped = scheduler.take_stop
    if up():
        return 0
    fails = 0
    while True:
        t0 = clock()
        code = once(home)
        if code == 0:
            return 0
        fails = 0 if clock() - t0 > 600 else fails + 1             # it ran a while: a fresh start, not one failure after another
        for _ in range(WAITS_S[min(max(fails, 1), len(WAITS_S)) - 1]):
            if stopped():
                return 0
            sleep(1)
        if up():                                                    # somebody started it by hand meanwhile
            return 0


def launch(home, popen=subprocess.Popen):
    kw = {"creationflags": DETACHED} if os.name == "nt" else {"start_new_session": True}
    popen(command(home), cwd=str(home), env=_env(home), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
          stderr=subprocess.DEVNULL, close_fds=True, **kw)


def _wait(cond, seconds, sleep=time.sleep):
    for _ in range(seconds):
        if cond():
            return True
        sleep(1)
    return cond()


def start(home, up=running, begin=None, sleep=time.sleep, seconds=120):
    """Start Sonomill the way this computer starts it (its scheduled task or systemd service), else in the background."""
    if up():
        return True, "Sonomill is already running. Open %s" % url()
    if begin is None:
        from sonomill.ops import startup
        if not startup.start_now(home):
            launch(home)
    else:
        begin(home)
    if _wait(up, seconds, sleep):
        return True, "Sonomill is running. Open %s  (`sonomill stop` stops it.)" % url()
    return False, "Sonomill doesn't answer yet. What it says is in %s" % _log(home)


def stop(home, up=running, sleep=time.sleep, seconds=60, ask=None, status=None):
    """Ask the running Sonomill to stop, and wait until it has."""
    from sonomill.ops import scheduler, startup
    if startup.layout() in ("container", "docker"):
        return False, "Docker runs Sonomill here. On the host: docker compose stop  (docker compose up -d starts it again)."
    st = status() if status else scheduler.read_status() or {}
    if not scheduler.alive(st):
        return (False, "Something answers at %s, but Sonomill's scheduler doesn't run it, so it can't be stopped from here." % url()) \
            if up() else (True, "Sonomill isn't running.")
    (ask or scheduler.request_stop)("the command line")
    if _wait(lambda: not scheduler.alive(status() if status else scheduler.read_status() or {}), seconds, sleep):
        return True, "Sonomill has stopped. `sonomill start` starts it again."
    return False, "Sonomill was asked to stop but hasn't yet. What it says is in %s" % _log(home)


def open_dashboard(home, up=running, begin=start, browse=webbrowser.open):
    ok, text = (True, "") if up() else begin(home)
    browse(url() if ok else _log(home).as_uri())                    # it didn't start: show why instead of a page that can't load
    return ok, text or "Opened %s" % url()


# ---- shortcuts (Windows) ---------------------------------------------------------------------------------------------
# Paths go in as environment variables, never into the script, so a quote in a folder name can't end up as PowerShell.
_PS_FOLDERS = "[Environment]::GetFolderPath('Desktop'); [Environment]::GetFolderPath('Programs')"
_PS_MAKE = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:SONO_LNK); $s.TargetPath=$env:SONO_EXE; "
            "$s.Arguments=$env:SONO_ARGS; $s.WorkingDirectory=$env:SONO_DIR; $s.Description='Open Sonomill'; "
            "if ($env:SONO_ICO) { $s.IconLocation=$env:SONO_ICO }; $s.Save()")


def _ps(script, env=None):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, **(env or {})), creationflags=NO_WINDOW if os.name == "nt" else 0)
    if r.returncode != 0:
        raise OSError((r.stderr or r.stdout or "PowerShell failed").strip()[:200])
    return r.stdout


def _places(ps=_ps):
    return [Path(l.strip()) / (NAME + ".lnk") for l in ps(_PS_FOLDERS).splitlines() if l.strip()]


def icon(home):
    """sonomill.ico in the home folder, from the app's own picture (an .ico can hold a PNG as it is). '' when there is none."""
    ico = Path(home) / "sonomill.ico"
    try:
        png = (Path(home) / "sonoweb" / "static" / "apple-touch-icon.png").read_bytes()
        w, h = struct.unpack(">II", png[16:24])
        ico.write_bytes(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(png), 22) + png)
        return str(ico)
    except (OSError, struct.error):
        return ""


def has_shortcuts(ps=_ps):
    return any(p.exists() for p in _places(ps))


def shortcuts(home, on, ps=_ps):
    """Make or remove the shortcuts. -> (ok, sentence)"""
    try:
        places = _places(ps)
        if not on:
            for p in places:
                p.unlink(missing_ok=True)
            return True, "The shortcuts are gone."
        env = {"SONO_EXE": python(windowless=True), "SONO_ARGS": subprocess.list2cmdline(["-m", "sonomill", "open", "--home", str(home)]),
               "SONO_DIR": str(home), "SONO_ICO": icon(home)}
        for p in places:
            ps(_PS_MAKE, dict(env, SONO_LNK=str(p)))
        return True, "Sonomill is on the desktop and in the Start menu. It opens the dashboard, and starts Sonomill first if it's off."
    except (OSError, subprocess.SubprocessError) as e:
        return False, "The shortcuts couldn't be %s: %s" % ("made" if on else "removed", e)
