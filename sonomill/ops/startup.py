r"""startup.py - "Start Sonomill with this PC" (roadmap 64 step 2, 20 Dec 2026). Standard library.

How Sonomill starts depends on how it was installed:

  pipx on Windows   `sonomill service install` makes one scheduled task, "Sonomill", that starts Sonomill without a window
                    when you sign in to Windows (sonomill/ops/background.py), so not before anyone signs in
  pipx on Linux     the same command writes a systemd user service; it starts when you sign in, or with the computer
                    once "lingering" is on for your account (`sudo loginctl enable-linger <you>`, once)
  Docker            Docker starts the containers with the computer (restart: unless-stopped in docker-compose.yml);
                    nothing to switch here
  a git checkout    on Windows, the original server's own scheduled tasks start it (contrib/windows/README.md); on Linux,
                    whatever the person set up. Nothing to switch here either.

This module answers which of these applies and whether the start is set, and switches the pipx start on or off through
the same code as `sonomill service install|remove` (sonomill/cli.py).

    status(home, layout=None, run=...)  -> {"how", "can_switch", "on", "title", "sentence", "linger"}
    switch(home, on, run=...)           -> (ok, output) after running the install or remove
    task_xml(home)                      the Windows task's description
    repair(home)                        makes a task from before 23 Dec 2026 again: Windows stopped it after 3 days
    start_now(home)                     start it through its task or systemd service, if there is one
"""
from __future__ import annotations

import getpass
import os
import subprocess
from pathlib import Path
from xml.sax.saxutils import escape

import sonomill.tags  # noqa: F401  (puts the app folder, where updater.py lives, on the import path)

TASK = "Sonomill"
UNIT = "sonomill.service"
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(cmd, timeout=30):
    """-> (exit code, output). A missing program counts as a failure, never an exception."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=NO_WIN)
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def layout() -> str:
    """container | pipx | windows (a git checkout on Windows) | git, as the updater sees it."""
    if os.path.exists("/.dockerenv") or os.environ.get("SONO_IN_DOCKER"):
        return "container"
    try:
        import updater
        return updater.layout()
    except Exception:
        root = Path(__file__).resolve().parents[2]
        if not (root / ".git").exists():
            return "pipx"
        return "windows" if os.name == "nt" else "git"


def _account():
    """This Windows account as DOMAIN\\name: the task is for this person's sign-in, not for everyone's."""
    user = os.environ.get("USERNAME") or getpass.getuser()
    domain = os.environ.get("USERDOMAIN") or ""
    return "%s\\%s" % (domain, user) if domain else user


def task_xml(home, argv=None, account=None):
    """The sign-in task. Left to its defaults, Windows stops a task after 72 hours, doesn't start it on battery and stops it when
    the power cord is pulled (learn.microsoft.com, Task Scheduler: ExecutionTimeLimit, DisallowStartIfOnBatteries,
    StopIfGoingOnBatteries), so each is said here. PT0S = no time limit."""
    from sonomill.ops import background
    argv = argv or background.command(home)
    who = escape(account or _account())
    return """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Starts Sonomill when you sign in. Settings &gt; System &gt; Start-up in Sonomill switches it on and off.</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>%s</UserId>
      <Delay>PT30S</Delay>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>%s</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>3</Count>
    </RestartOnFailure>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>%s</Command>
      <Arguments>%s</Arguments>
    </Exec>
  </Actions>
</Task>
""" % (who, who, escape(argv[0]), escape(subprocess.list2cmdline(argv[1:])))


def _task(run):
    """-> (is there a task?, is it an old one that Windows stops or that shows a window?)"""
    code, out = run(["schtasks", "/Query", "/TN", TASK, "/XML"])
    if code != 0:
        return False, False
    flat = "".join(out.replace("\0", "").split())
    if "<Task" not in flat:                      # there, but its description can't be read: say nothing about it
        return True, False
    good = ("--background" in flat and "<ExecutionTimeLimit>PT0S<" in flat and "<DisallowStartIfOnBatteries>false<" in flat
            and "<StopIfGoingOnBatteries>false<" in flat)
    return True, not good


def repair(home, run=_run, nt=None, lay=None):
    """`sonomill run` calls this: an old sign-in task is made again the new way. -> what to print, "" when all is well."""
    if not ((os.name == "nt") if nt is None else nt) or (lay or layout()) != "pipx":
        return ""
    if not _task(run)[1]:
        return ""
    ok, _out = switch(home, True, run=run, nt=True)
    if ok:
        return ("Repaired \"Start with this PC\": Windows would have stopped Sonomill after 3 days, or on battery. From your next "
                "sign-in it also runs without a window.")
    return ("\"Start with this PC\" is an old one: Windows stops it after 3 days, or on battery. To repair it, open PowerShell as "
            "administrator, once, and run: sonomill service install")


def start_now(home, run=_run, nt=None):
    """Start Sonomill through its sign-in task or systemd service. False when there is none, or an old task."""
    if (os.name == "nt") if nt is None else nt:
        there, old = _task(run)
        return bool(there and not old and run(["schtasks", "/Run", "/TN", TASK])[0] == 0)
    code, _out = run(["systemctl", "--user", "is-enabled", UNIT])
    return code == 0 and run(["systemctl", "--user", "start", UNIT])[0] == 0


def _linger(run) -> bool | None:
    code, out = run(["loginctl", "show-user", getpass.getuser(), "-p", "Linger"])
    if code != 0:
        return None
    return out.strip().lower().endswith("=yes")


def status(home, lay=None, run=_run, nt=None) -> dict:
    lay = lay or layout()
    nt = (os.name == "nt") if nt is None else nt
    if lay in ("container", "docker"):
        return {"how": "docker", "can_switch": False, "on": True, "title": "Docker starts it",
                "sentence": "Docker starts Sonomill with the computer (restart: unless-stopped in docker-compose.yml). "
                            "There's nothing to switch here."}
    if lay == "windows":
        return {"how": "tasks", "can_switch": False, "on": None, "title": "Its own scheduled tasks start it",
                "sentence": "This server starts through its own Windows scheduled tasks (Navidrome Dashboard, Sonomill "
                            "Listener Page and the jobs), set up before the pipx install existed. They stay as they "
                            "are; this switch is for pipx installs."}
    if lay == "git":
        return {"how": "git", "can_switch": False, "on": None, "title": "Started your own way",
                "sentence": "This is a git checkout, so it starts however you set it up. A pipx install can start "
                            "with the PC from here."}
    if nt:
        on, old = _task(run)
        if old:
            return {"how": "windows", "can_switch": True, "on": False, "old": True, "title": "Needs a repair",
                    "sentence": "The sign-in task is an old one: Windows stops it after 3 days, or on battery, and it shows a window. "
                                "Switch this on to repair it."}
        return {"how": "windows", "can_switch": True, "on": on,
                "title": "Starts when you sign in" if on else "Doesn't start by itself",
                "sentence": ("Sonomill starts when you sign in to Windows, without a window (scheduled task \"%s\")." % TASK) if on else
                            "Sonomill runs only while you keep `sonomill run` open. Switch this on and it starts when "
                            "you sign in to Windows."}
    code, out = run(["systemctl", "--user", "is-enabled", UNIT])
    on = code == 0 and out.strip().splitlines()[-1:] == ["enabled"]
    linger = _linger(run) if on else None
    if on and linger:
        sentence = "Sonomill starts with the computer (systemd user service, lingering on)."
    elif on:
        sentence = ("Sonomill starts when you sign in (systemd user service). To start it before anyone signs in, run "
                    "`sudo loginctl enable-linger %s` once." % getpass.getuser())
    else:
        sentence = ("Sonomill runs only while you keep `sonomill run` open. Switch this on and a systemd user service "
                    "starts it when you sign in.")
    return {"how": "systemd", "can_switch": True, "on": on, "linger": linger,
            "title": "Starts with the computer" if on and linger else "Starts when you sign in" if on
            else "Doesn't start by itself", "sentence": sentence}


def switch(home, on, run=_run, nt=None) -> tuple:
    """Install or remove the start, the same way `sonomill service install|remove` does. -> (ok, output)."""
    from sonomill import cli
    lines = []

    def call(cmd):
        code, out = run(cmd, timeout=60)
        if out:
            lines.append(out)
        return code

    code = cli.service(home, "install" if on else "remove", call=call, say=lines.append, nt=nt)
    return code == 0, "\n".join(lines)[-2000:]
