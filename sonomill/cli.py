r"""The `sonomill` command (pipx install) and the Docker entrypoint.

    sonomill setup [--home DIR]        install or upgrade the app into the home folder, create settings files from the
                                       examples, check the tools (Python packages, ffmpeg, yt-dlp)
    sonomill run                       start the scheduler with every service (dashboard, listen receiver, ...) in this console
    sonomill start | stop              start Sonomill in the background, without a window; stop it
    sonomill service install|remove    start it when you sign in: one Windows scheduled task (no window), or a systemd user service
    sonomill open                      open the dashboard in the browser, starting Sonomill first if it's off
    sonomill shortcuts install|remove  Windows: the same as an icon on the desktop and in the Start menu
    sonomill doctor                    the tool check again
    sonomill jobs | now <job>          the scheduler's job list / run one job now
    sonomill script <file.py> [args]   run any Sonomill script from the home folder (e.g. sonomill script users.py)
    sonomill home                      print the home folder

Docker entrypoint words (docker/entrypoint.sh): scheduler, dashboard, receiver, test.
The home folder is SONO_HOME, else %USERPROFILE%\Sonomill (Windows) or ~/sonomill-home (~/sonomill for installs made before 9 Dec 2026). Code and state live there together.
"""
import argparse, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

from sonomill import home as H


def _home(a):
    return Path(a.home).expanduser() if getattr(a, "home", None) else H.default_home()


def _py(home, script, args, replace=False):
    from sonomill.moved import module_for
    mod = module_for(script)        # stage 4 of the cleanup: a script that moved into the package runs as its module
    argv = [sys.executable] + (["-m", mod] if mod else [str(Path(home) / script)]) + list(args)
    env = dict(os.environ, SONO_HOME=str(home))
    # pipx keeps yt-dlp's command next to this Python, not on PATH: the scripts call "yt-dlp", so put that folder first.
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
    if replace and os.name != "nt":
        os.chdir(home)
        os.execve(sys.executable, argv, env)
    return subprocess.call(argv, cwd=str(home), env=env)


def doctor(home):
    ok = True
    print("Sonomill %s, home %s" % (H.version(), home))
    path = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")
    for tool in ("ffmpeg", "ffprobe", "yt-dlp"):
        p = shutil.which(tool, path=path)
        if not p and tool == "yt-dlp":
            try:
                import yt_dlp  # noqa: F401
                p = "python module yt_dlp"
            except ImportError:
                pass
        print("  %-8s %s" % (tool, p or "MISSING"))
        ok = ok and bool(p)
    deno = shutil.which("deno", path=path)
    print("  %-8s %s" % ("deno", deno or "missing (yt-dlp runs YouTube's scripts with it; some playlists won't download: pipx reinstall sonomill)"))
    from sonomill.ops import resticget
    restic = _which_tool("restic", path)
    if not restic and not os.environ.get("SONO_RESTIC"):
        restic = resticget.find(home)                                     # a winget copy, or the one Get it fetched
    print("  %-8s %s" % ("restic", restic or "MISSING (needed for backups: press Get it on Settings > Get started once Sonomill runs)"))
    ok = ok and bool(restic)
    rclone_required = _backup_uses_rclone(home)
    rclone = shutil.which("rclone", path=path)
    if rclone:
        print("  %-8s %s" % ("rclone", rclone))
    elif rclone_required:
        print("  %-8s MISSING (configured backup repository needs rclone)" % "rclone")
        ok = False
    else:
        print("  %-8s optional (backup repository does not use rclone)" % "rclone")
    for mod in ("apscheduler", "mutagen", "numpy", "requests", "PIL"):
        try:
            __import__(mod)
            print("  %-8s ok" % mod)
        except ImportError:
            print("  %-8s MISSING (pipx reinstall sonomill)" % mod)
            ok = False
    if not ok:
        print("Install missing tools. Windows: winget install Gyan.FFmpeg restic.restic; install rclone.rclone for rclone backups.")
    return 0 if ok else 1


def _backup_uses_rclone(home):
    """Check only the backend kind; never print or return the configured repository string."""
    name = "SONO_KEYS_FILE"
    previous = os.environ.get(name)
    changed = not previous
    if changed:
        os.environ[name] = str(Path(home) / "dashboard" / "keys.secrets.json")
    try:
        from sonomill.core import sonokeys
        repository = sonokeys.get("backup_repository") or ""
        return str(repository).lower().startswith("rclone:")
    except (ImportError, OSError, ValueError):
        return False
    finally:
        if changed and previous is None:
            os.environ.pop(name, None)
        elif changed:
            os.environ[name] = previous


def _which_tool(name, path):
    found = shutil.which(name, path=path)
    if found or name != "restic":
        return found
    custom = os.environ.get("SONO_RESTIC")
    if not custom:
        return None
    return shutil.which(custom, path=path) or (custom if Path(custom).is_file() else None)


def setup(home, quiet=False):
    log = (lambda *a: None) if quiet else print
    st = H.install(home, log=log)
    log("Sonomill %s in %s: %d added, %d updated, %d removed, %d unchanged" % (
        H.version(), home, st["added"], st["updated"], st["removed"], st["unchanged"]))
    made = H.first_run_files(home, log=log)
    for d in ("digest", "music/library"):
        (Path(home) / d).mkdir(parents=True, exist_ok=True)
    if made and not quiet:
        log("\nNext steps:")
        log("  1. Install and start Navidrome, the music server Sonomill works with:")
        log("       https://github.com/navidrome/navidrome/releases  (Windows: the windows_amd64 installer or zip)")
        log("     For a new Navidrome, use these two folders, and Sonomill finds everything by itself:")
        log("       music folder  %s" % (Path(home) / "music" / "library"))
        log("       data folder   %s" % (Path(home) / "navidrome-data"))
        log("     If Navidrome already uses your library, keep that folder and set the same path in Settings > System > Configuration file.")
        log("  2. While Navidrome runs, open http://127.0.0.1:4533 and create its first account.")
        log("  3. Run  sonomill run,  leave it open, and open http://127.0.0.1:4540 on this computer.")
        log("     Settings > Get started opens there by itself: your account, your playlist, the first sync, backups.")
        log("     The page for listening, with your mixes and search, is http://127.0.0.1:4541/sonomill/")
        log("  4. Settings > System > Start-up starts Sonomill with this computer from then on, without a window.")
        if os.name == "nt":
            log("     For an icon on the desktop and in the Start menu:  sonomill shortcuts install")
        log("  5. Optional AI: run  sonomill script model_presets.py  to see whether the light models suit this computer.")
        log("  Full guide: INSTALL.md (pipx section).")
    return st


def service_argv(home):
    """The command a systemd unit runs, as a list (its paths with spaces are quoted by the caller)."""
    exe = shutil.which("sonomill")
    base = [exe] if exe else [sys.executable, "-m", "sonomill"]
    return base + ["run", "--home", str(home)]


def _systemd_quote(a):
    # systemd splits ExecStart like a shell: double quotes keep a path with spaces in one piece; % must be doubled
    a = a.replace("%", "%%")
    return '"%s"' % a.replace("\\", "\\\\").replace('"', '\\"') if re.search(r'[\s"\\]', a) else a


def service(home, action, call=subprocess.call, say=print, nt=None):
    """install | remove the start at logon. call(cmd) -> exit code and say(line) are replaced by Settings > Startup
    (sonomill/ops/startup.py), which runs the same steps from the dashboard."""
    argv = service_argv(home)
    if (os.name == "nt") if nt is None else nt:
        from sonomill.ops import startup
        if action != "install":
            cmd = ["schtasks", "/Delete", "/F", "/TN", "Sonomill"]
            say(subprocess.list2cmdline(cmd))
            return call(cmd)
        # 23 Dec 2026: from a description (/XML), because the command line can't lift Windows' 3-day limit or its battery rules
        fd, xml = tempfile.mkstemp(prefix="sonomill-task-", suffix=".xml")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(startup.task_xml(home).encode("utf-16"))
            cmd = ["schtasks", "/Create", "/F", "/TN", "Sonomill", "/XML", xml]
            say(subprocess.list2cmdline(cmd))
            code = call(cmd)
        finally:
            os.unlink(xml)
        if code != 0:
            say("Windows refused the task. Open PowerShell as administrator, once, and run: sonomill service install")
        return code
    unit = Path.home() / ".config" / "systemd" / "user" / "sonomill.service"
    if action == "install":
        unit.parent.mkdir(parents=True, exist_ok=True)
        unit.write_text("[Unit]\nDescription=Sonomill\nAfter=network-online.target\n\n[Service]\nExecStart=%s\n"
                        "Restart=on-failure\nRestartSec=30\n\n[Install]\nWantedBy=default.target\n" % " ".join(_systemd_quote(a) for a in argv), encoding="utf-8")
        say("wrote %s" % unit)
        return call(["systemctl", "--user", "enable", "--now", "sonomill.service"])
    call(["systemctl", "--user", "disable", "--now", "sonomill.service"])
    if unit.exists():
        unit.unlink()
    return 0


def _background(a, home):
    home = Path(home).absolute()            # its own files first, also when this is typed inside a source copy, which has a sonopaths.py too
    sys.path.insert(0, str(home))
    from sonomill.ops import background as B
    if a.cmd == "run":
        return B.supervise(home)
    if a.cmd == "shortcuts":
        if os.name != "nt":
            print("Shortcuts are for Windows. On this computer, bookmark %s" % B.url())
            return 2
        ok, text = B.shortcuts(home, a.action == "install")
    else:
        ok, text = {"start": B.start, "stop": B.stop, "open": B.open_dashboard}[a.cmd](home)
    print(text, flush=True)
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sonomill", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version="sonomill " + H.version())
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("setup", "run", "doctor", "jobs", "home", "upgrade", "start", "stop", "open"):
        p = sub.add_parser(name)
        p.add_argument("--home")
        if name == "setup":
            p.add_argument("--quiet", action="store_true")
        if name == "run":
            p.add_argument("--background", action="store_true", help="without a window, and again if it ever fails (what the sign-in task runs)")
    p = sub.add_parser("shortcuts"); p.add_argument("action", choices=["install", "remove"]); p.add_argument("--home")
    p = sub.add_parser("service"); p.add_argument("action", choices=["install", "remove"]); p.add_argument("--home")
    p = sub.add_parser("now"); p.add_argument("job"); p.add_argument("--dry-run", action="store_true"); p.add_argument("--home")
    p = sub.add_parser("script"); p.add_argument("file"); p.add_argument("args", nargs=argparse.REMAINDER); p.add_argument("--home")
    # Docker entrypoint words
    for name in ("scheduler", "dashboard", "receiver"):
        p = sub.add_parser(name); p.add_argument("--home")
    a = ap.parse_args(argv)
    home = _home(a)
    os.environ["SONO_HOME"] = str(home)

    if a.cmd in ("setup", "upgrade"):
        setup(home, quiet=getattr(a, "quiet", False))
        from sonomill.ops import startup
        said = startup.repair(home)
        if said:
            print(said, flush=True)
        return 0 if a.cmd == "upgrade" or getattr(a, "quiet", False) else doctor(home)
    if a.cmd == "home":
        print(home)
        return 0
    if a.cmd == "doctor":
        return doctor(home)
    if not (home / "scheduler.py").exists():
        print("Sonomill is not set up in %s yet: run  sonomill setup" % home)
        return 2
    if a.cmd in ("start", "stop", "open", "shortcuts") or (a.cmd == "run" and a.background):
        return _background(a, home)
    if a.cmd == "run":
        from sonomill.ops import startup
        said = startup.repair(home)
        if said:
            print(said, flush=True)
        return _py(home, "scheduler.py", ["run"], replace=True)
    if a.cmd == "scheduler":
        return _py(home, "scheduler.py", ["run", "--skip-services", "dashboard,listen-receiver"], replace=True)
    if a.cmd == "dashboard":
        return _py(home, "dashboard/server.py", [], replace=True)
    if a.cmd == "receiver":
        return _py(home, "listen_receiver.py", ["--bind", os.environ.get("SONO_LISTEN_BIND", "127.0.0.1")], replace=True)
    if a.cmd == "jobs":
        return _py(home, "scheduler.py", ["list"])
    if a.cmd == "now":
        return _py(home, "scheduler.py", ["now", a.job] + (["--dry-run"] if a.dry_run else []))
    if a.cmd == "script":
        return _py(home, a.file, a.args)
    if a.cmd == "service":
        return service(home, a.action)
    return 2


if __name__ == "__main__":
    sys.exit(main())
