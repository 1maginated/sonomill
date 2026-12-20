r"""startup.py - "Start Sonomill with this PC" (roadmap 64 step 2, 20 Dec 2026). Standard library.

How Sonomill starts depends on how it was installed:

  pipx on Windows   `sonomill service install` makes one scheduled task, "Sonomill", that runs `sonomill run` when you
                    sign in to Windows (it needs no administrator rights, so it can't start before anyone signs in)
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
"""
from __future__ import annotations

import getpass
import os
import subprocess
from pathlib import Path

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
        code, _out = run(["schtasks", "/Query", "/TN", TASK])
        on = code == 0
        return {"how": "windows", "can_switch": True, "on": on,
                "title": "Starts when you sign in" if on else "Doesn't start by itself",
                "sentence": ("Sonomill starts when you sign in to Windows (scheduled task \"%s\")." % TASK) if on else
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
