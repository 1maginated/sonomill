#!/usr/bin/env python3
r"""sonomill/ops/backup.py, was backup.py (2 Dec 2026) - Sonomill's own backup: settings, logins, play history and covers, with restic.

Why restic: free (BSD-2), encrypted before anything leaves the machine, deduplicated (a nightly run only adds what changed), and
it writes to a local folder or disk, SFTP, S3, Backblaze B2, or through rclone to Google Drive, OneDrive, Dropbox and 70 more.
It runs as a separate program; Sonomill only calls it. Docker images already contain restic and rclone; elsewhere install them
(Windows: winget install restic.restic rclone.rclone; Debian/Ubuntu: apt install restic rclone; macOS: brew install restic rclone).

What goes in (config.json "backup", all optional):
  always         Sonomill's home folder: config.json, users.json, users.secrets.json, keys and tokens, digest/ (play history,
                 taste profile, mixes, requests), schedule.json. Skipped: logs, caches, __pycache__, the ai/ model folder.
  navidrome      the newest copy from Navidrome's own nightly backup (ND_BACKUP_SCHEDULE), or a consistent snapshot of its
                 live database when there is none. Holds every account, play count, star, rating and playlist.
  covers  true   <music>/covers, including the original thumbnails Redo covers rebuilds from.
  music   false  the audio files themselves. Most can be downloaded again from the playlists, so they are off by default;
                 switch on when the backup target has room.

Where it goes: Settings > Services and keys > "Backup location" (or SONO_BACKUP_REPOSITORY). Empty = a folder on this computer
(Docker: the SONO_BACKUP_DIR folder from .env; otherwise "sonomill-backups" next to the home folder). That protects against
mistakes and a broken database, not against a dead disk, so add an off-site location when you can, e.g. rclone:gdrive:sonomill
after `rclone config` (docs/BACKUPS.md walks through it).

The password: generated on the first run and kept in Settings > Services and keys > "Backup password" (keys.secrets.json).
Without it the backup cannot be read, so print it once with `python -m sonomill.ops.backup password` and keep it somewhere off this machine.

  python -m sonomill.ops.backup run [--dry-run]      back up now (the scheduler's "backup" job runs it nightly)
  python -m sonomill.ops.backup status [--json]      the last run and the snapshots in the repository
  python -m sonomill.ops.backup snapshots            list snapshots
  python -m sonomill.ops.backup restore <id|latest> --target <empty folder> [--include <path>]
  python -m sonomill.ops.backup check                verify the repository (the nightly job does this once a week)
  python -m sonomill.ops.backup password             print the repository password (only on the server itself)
  python -m sonomill.ops.backup password --set       type in the password of an existing backup (restoring onto a new machine)
Writes digest/backup-status.json for the dashboard (System > Backups) and feedhealth.py.
"""
import sonomill.ops  # noqa: F401,E402  (puts the app folder on the import path for sonopaths)
import sonopaths  # noqa: E402

import argparse
from contextlib import contextmanager
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from sonomill.core.durable import replace_retry  # noqa: E402

HERE = Path(str(sonopaths.NAV))
STATUS = HERE / "digest" / "backup-status.json"
STAGE = HERE / "digest" / "backup-stage"          # the Navidrome database copy, made just before a run
LOCK = HERE / "digest" / "backup.lock"             # serializes restic and the shared database stage
HOST = "sonomill"                                 # fixed: a Docker container gets a new host name on every re-create
TAG = "sonomill"
DEFAULTS = {"enabled": True, "covers": True, "music": False,
            "keep": {"daily": 7, "weekly": 4, "monthly": 6}, "check_day": "sun", "timeout_s": 6 * 3600}
EXCLUDES = ["backup-progress.json*", "__pycache__", "*.pyc", "*.log", "*.log.*", "*.lock", "*.tmp", "*.bak", "*.bak-*",
            "digest/backup-stage-old", "digest/*-cache.json", "*.npz",
            ".tools",                                      # BUG-05: yt-dlp copy, re-downloaded on start
            "digest/sonoweb-sessions.json"]                # 9 Dec 2026: sign-ins; a restored backup signs everyone in again
STALE_H = 30
ND_COPY_MAX_S = 36 * 3600


def settings():
    try:
        with open(sonopaths.CONFIG_FILE, encoding="utf-8-sig") as f:
            b = json.load(f).get("backup") or {}
    except (OSError, ValueError, AttributeError):
        b = {}
    out = dict(DEFAULTS, **{k: v for k, v in b.items() if k in DEFAULTS})
    out["keep"] = dict(DEFAULTS["keep"], **(b.get("keep") or {})) if isinstance(b.get("keep"), dict) else dict(DEFAULTS["keep"])
    return out


def default_repository():
    env = (os.environ.get("SONO_BACKUP_DIR") or "").strip()
    return env or str(HERE.parent / "sonomill-backups")


def repository():
    """(repository, is_local). A restic repository string: a folder, sftp:, s3:, b2:, rclone:<remote>:<path> ..."""
    from sonomill.core import sonokeys
    repo = sonokeys.get("backup_repository") or default_repository()
    local = not re.match(r"^(sftp|s3|b2|azure|gs|swift|rest|rclone):", repo)
    return repo, local


def mask_repo(repo):
    """What the dashboard may show: the kind and the last part, never a user name, key or query string."""
    m = re.match(r"^(sftp|s3|b2|azure|gs|swift|rest|rclone):(.*)$", repo)
    if not m:
        return "this computer: " + repo
    rest = re.sub(r"^[a-z]+://", "", m.group(2))
    rest = re.sub(r"^[^@/]*@", "", rest).split("?")[0]
    return "%s: ...%s" % (m.group(1), rest[-24:]) if len(rest) > 24 else "%s: %s" % (m.group(1), rest)


def password(create=False):
    from sonomill.core import sonokeys
    pw = sonokeys.get("backup_password")
    if not pw and create:
        pw = secrets.token_urlsafe(32)
        sonokeys.set_value("backup_password", pw)
    return pw


def _version_key(p):
    """restic_0.20.0_windows_amd64.exe -> (0, 20, 0), so 0.10 sorts after 0.9."""
    parts = p.name.split("_")
    return tuple(int(n) for n in re.findall(r"\d+", parts[1])) if len(parts) > 1 else ()


def _winget_restic():
    """9 Dec 2026: `winget install restic.restic` without Developer Mode cannot make the restic.exe link. It puts the package
    folder on PATH, but the program there is restic_0.20.0_windows_amd64.exe, which shutil.which("restic") never finds."""
    dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    roots = []
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages")    # winget, per user
    if os.environ.get("ProgramFiles"):
        roots.append(Path(os.environ["ProgramFiles"]) / "WinGet" / "Packages")                  # winget --scope machine
    for root in roots:
        try:
            dirs += [str(d) for d in root.glob("restic.restic_*") if d.is_dir()]
        except OSError:
            pass
    found = []
    for d in dirs:
        try:
            found += [p for p in Path(d).glob("restic_*_windows_*.exe") if p.is_file()]
        except OSError:
            continue
    return str(max(found, key=_version_key)) if found else None


def restic_bin():
    return shutil.which("restic") or (os.environ.get("SONO_RESTIC") or None) or _winget_restic()


def _env():
    env = dict(os.environ)
    repo, _local = repository()
    env["RESTIC_REPOSITORY"] = repo
    env["RESTIC_PASSWORD"] = password(create=True)
    rc = HERE / "rclone.conf"                      # `rclone config --config <home>/rclone.conf` keeps it with the settings
    if rc.exists() and not env.get("RCLONE_CONFIG"):
        env["RCLONE_CONFIG"] = str(rc)
    env.setdefault("RESTIC_CACHE_DIR", str(HERE / "ai" / "restic-cache"))
    return env


def restic(args, timeout=3600, check=False):
    exe = restic_bin()
    if not exe:
        raise FileNotFoundError("restic is not installed (Windows: winget install restic.restic; Debian/Ubuntu: apt install restic)")
    cmd = [sys.executable, exe] if exe.endswith(".py") else [exe]     # a .py stand-in (tests) runs on Windows too
    r = subprocess.run(cmd + list(args), env=_env(), capture_output=True, text=True, timeout=timeout,
                       creationflags=(0x08000000 if os.name == "nt" else 0))
    if check and r.returncode != 0:
        raise RuntimeError(_short(r.stderr or r.stdout) or "restic exit %d" % r.returncode)
    return r


def restic_live(args, timeout, on_line):
    """restic() for a long command: on_line(text) gets each line as it comes, instead of all of them at the end. -> the
    finished process (its stdout is empty: on_line had it)."""
    exe = restic_bin()
    if not exe:
        raise FileNotFoundError("restic is not installed (Windows: winget install restic.restic; Debian/Ubuntu: apt install restic)")
    cmd = ([sys.executable, exe] if exe.endswith(".py") else [exe]) + list(args)
    late = []
    with tempfile.TemporaryFile() as err:                    # a file, so a long list of errors never fills a pipe
        p = subprocess.Popen(cmd, env=dict(_env(), RESTIC_PROGRESS_FPS="0.5"), stdout=subprocess.PIPE, stderr=err,
                             creationflags=(0x08000000 if os.name == "nt" else 0))
        stop = threading.Timer(timeout, lambda: (late.append(1), p.kill()))
        stop.daemon = True
        stop.start()
        try:
            for raw in p.stdout:
                on_line(raw.decode("utf-8", "replace"))
            code = p.wait()
        finally:
            stop.cancel()
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()
        if late:
            raise subprocess.TimeoutExpired(cmd, timeout)
        err.seek(0)
        return subprocess.CompletedProcess(cmd, code, "", err.read().decode("utf-8", "replace"))


# 22 Dec 2026 (roadmap 47b): where a running backup is, for the update that waits for it (updater.py reads this file, and
# Settings > Updates shows it). {"phase": "database" | "files" | "tidy" | "check", "percent": 0-100 or None, "since", "t"}.
# It is gone when no backup runs. Only a help for the page: a failed write never touches the backup itself.
def progress_file():
    return STATUS.with_name("backup-progress.json")


_shown = {"phase": None, "since": 0, "t": 0}


def show_progress(phase, percent=None):
    now = time.time()
    if phase == _shown["phase"] and now - _shown["t"] < 2:
        return
    if phase != _shown["phase"]:
        _shown.update(phase=phase, since=now)
    _shown["t"] = now
    p = progress_file()
    tmp = p.with_name(p.name + ".tmp")
    try:
        if phase is None:
            p.unlink(missing_ok=True)
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps({"phase": phase, "percent": percent, "since": int(_shown["since"]), "t": int(now)}), encoding="utf-8")
        replace_retry(str(tmp), str(p))
    except OSError:
        pass


def _short(text, n=300):
    lines = [l.strip() for l in str(text or "").splitlines() if l.strip()]
    return " | ".join(lines[-3:])[:n]


@contextmanager
def backup_lock(timeout=900):
    """Serialize repository access and the stable database staging directory across processes."""
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    f = open(LOCK, "a+b")
    acquired = False
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0, os.SEEK_END)
            if f.tell() == 0:
                f.write(b"0")
                f.flush()
            deadline = time.monotonic() + timeout
            while not acquired:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    acquired = True
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("another backup is still running (waited 15 minutes)")
                    time.sleep(0.2)
        else:
            import fcntl
            deadline = time.monotonic() + timeout
            while not acquired:
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("another backup is still running (waited 15 minutes)")
                    time.sleep(0.2)
        yield
    finally:
        if acquired:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        f.close()


def ensure_repo():
    """Create the repository on the first run. True when it was just made."""
    r = restic(["cat", "config"], timeout=300)
    if r.returncode == 0:
        return False
    err = (r.stderr or "") + (r.stdout or "")
    # restic 0.17+: exit 10 = no repository there. Older versions say it in words.
    if r.returncode == 10 or re.search(r"does not exist|no such file|unable to open config file|Is there a repository", err, re.I):
        repo, local = repository()
        if local:
            Path(repo).mkdir(parents=True, exist_ok=True)
        restic(["init"], timeout=600, check=True)
        return True
    if re.search(r"wrong password|no key found", err, re.I):
        raise RuntimeError("the backup password does not open this repository (Settings > Services and keys > Backup password)")
    raise RuntimeError(_short(err) or "restic could not open the repository")


def navidrome_source():
    """Return (source path, needs_snapshot), preferring Navidrome's newest consistent backup."""
    backups = sorted(Path(sonopaths.ND_BACKUPS).glob("navidrome_backup_*.db"), key=lambda p: p.stat().st_mtime) \
        if Path(sonopaths.ND_BACKUPS).exists() else []
    ndb = Path(sonopaths.NDB)
    # 23 Dec 2026: only while Navidrome still makes them. Once its nightly copy was switched off, the last one it made was
    # saved every night in place of today's database.
    if backups and (time.time() - backups[-1].stat().st_mtime < ND_COPY_MAX_S or not ndb.exists()):
        return backups[-1], False
    return (ndb, True) if ndb.exists() else (None, False)


def stage_navidrome():
    """Path of a consistent Navidrome database copy for this run, or None."""
    source, needs_snapshot = navidrome_source()
    if STAGE.exists():
        shutil.rmtree(STAGE, ignore_errors=True)
    if source is None:
        return None
    if not needs_snapshot:
        return source
    STAGE.mkdir(parents=True, exist_ok=True)
    from sonomill.core import dbsnap
    dst = STAGE / "navidrome.db"
    dbsnap.snapshot(str(source), str(dst))
    return dst


def paths(cfg, stage_db=True):
    """(include paths, exclude patterns) for this run."""
    inc, exc = [HERE], list(EXCLUDES)
    for sub in ("ai", "sonomill-backups"):
        exc.append(str(HERE / sub))
    repo, local = repository()
    if local:
        exc.append(str(Path(repo)))
    music, covers, lib = Path(sonopaths.MUSIC), Path(sonopaths.COVERS), Path(sonopaths.LIB)
    if stage_db:
        nd = stage_navidrome()
    else:
        source, needs_snapshot = navidrome_source()
        nd = None if needs_snapshot else source
    if nd and not _under(nd, HERE):
        inc.append(nd)
    if cfg["covers"] and covers.exists() and not _under(covers, HERE):
        inc.append(covers)
    if cfg["music"]:
        for p in (lib, music):
            if p.exists() and not _under(p, HERE) and not any(_under(p, i) for i in inc):
                inc.append(p)
                break
    elif _under(music, HERE):
        exc.append(str(music))
    return inc, exc


def _under(p, root):
    try:
        Path(p).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def write_status(d):
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATUS.with_name(STATUS.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    replace_retry(str(tmp), str(STATUS))


def read_status():
    try:
        return json.loads(STATUS.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _run_locked(cfg, base, t0):
    try:
        show_progress("database")
        made = ensure_repo()
        inc, exc = paths(cfg)
        args = ["backup", "--json", "--host", HOST, "--tag", TAG]
        for e in exc:
            args += ["--exclude", e]
        args += [str(p) for p in inc]
        summary = {}
        show_progress("files")

        def on_line(line):
            try:
                j = json.loads(line)
                if j.get("message_type") == "summary":
                    summary.update(j)
                elif j.get("message_type") == "status" and j.get("percent_done") is not None:
                    show_progress("files", max(0, min(100, round(100 * float(j["percent_done"])))))
            except (ValueError, TypeError, AttributeError):
                pass
        r = restic_live(args, int(cfg["timeout_s"]), on_line)
        # Exit 3: some files could not be read (open elsewhere, often on Windows), but the snapshot was made. BUG-03 (7 Dec 2026):
        # treat it as a warning, not a failure, and still apply retention; a file that is never readable must not stop
        # old snapshots from being cleaned up forever. restic keeps the partial snapshot as a normal one.
        if r.returncode not in (0, 3):
            raise RuntimeError(_short(r.stderr) or "restic backup exit %d" % r.returncode)
        partial = r.returncode == 3
        msg = "%d files, %s added%s" % (summary.get("total_files_processed", 0), _mb(summary.get("data_added", 0)),
                                          "; some files could not be read: " + _short(r.stderr, 160) if partial else "")
        out = dict(base, ok=True, partial=partial, snapshot=(summary.get("snapshot_id") or "")[:8],
                   files=summary.get("total_files_processed"), added_bytes=summary.get("data_added"),
                   total_bytes=summary.get("total_bytes_processed"), duration_s=round(time.time() - t0),
                   new_repository=made, message=msg)
        show_progress("tidy")
        k = cfg["keep"]
        f = restic(["forget", "--prune", "--host", HOST, "--tag", TAG, "--keep-daily", str(int(k["daily"])),
                    "--keep-weekly", str(int(k["weekly"])), "--keep-monthly", str(int(k["monthly"]))], timeout=3600)
        if f.returncode != 0:
            out["message"] += "; clean-up of old snapshots failed: " + _short(f.stderr, 120)
        if time.strftime("%a").lower().startswith(str(cfg["check_day"]).lower()[:3]):
            show_progress("check")
            c = restic(["check"], timeout=3600)
            out["checked"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            out["check_ok"] = c.returncode == 0
            if c.returncode != 0:
                out.update(ok=False, message="the weekly repository check found a problem: " + _short(c.stderr, 200))
        s = restic(["snapshots", "--json", "--host", HOST, "--tag", TAG], timeout=600)
        try:
            out["snapshots"] = len(json.loads(s.stdout or "[]"))
        except ValueError:
            pass
        write_status(out)
        print(out["message"])
        return 0 if out["ok"] else 1
    except Exception as e:
        out = dict(base, ok=False, message=str(e)[:300], duration_s=round(time.time() - t0))
        write_status(out)
        print("backup FAILED: %s" % out["message"], file=sys.stderr)
        return 1
    finally:
        show_progress(None)
        if STAGE.exists():
            shutil.rmtree(STAGE, ignore_errors=True)


def run(dry=False):
    cfg = settings()
    repo, local = repository()
    base = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "repository": mask_repo(repo), "local_only": local,
            "covers": cfg["covers"], "music": cfg["music"]}
    if not cfg["enabled"]:
        if dry:
            print("dry run: backups are switched off; no files changed")
            return 0
        try:
            with backup_lock():
                write_status(dict(base, ok=False, off=True, message="Backups are switched off (config.json backup.enabled)"))
            print("backups are switched off (config.json \"backup\": {\"enabled\": false})")
            return 0
        except Exception as e:
            print("backup FAILED: %s" % str(e)[:300], file=sys.stderr)
            return 1
    if dry:
        try:
            inc, exc = paths(cfg, stage_db=False)
            source, needs_snapshot = navidrome_source()
            print("dry run: no files changed; Restic and repository initialization were not run")
            print("repository: %s" % base["repository"])
            print("Navidrome database: %s%s" % ("snapshot from " if needs_snapshot else "include ", source or "not found"))
            print("include:")
            for p in inc:
                print("  %s" % p)
            print("exclude patterns:")
            for p in exc:
                print("  %s" % p)
            return 0
        except Exception as e:
            print("backup plan FAILED: %s" % str(e)[:300], file=sys.stderr)
            return 1
    t0 = time.time()
    try:
        with backup_lock():
            return _run_locked(cfg, base, t0)
    except Exception as e:
        print("backup FAILED: %s" % str(e)[:300], file=sys.stderr)
        return 1


def _mb(n):
    n = int(n or 0)
    return "%.1f GB" % (n / 1e9) if n >= 1e9 else "%.1f MB" % (n / 1e6) if n >= 1e5 else "%d KB" % (n // 1000)


def health_row():
    """One feedhealth row (key feed:backup), or None when this install has never been asked to back up (the original
    Windows server, which uses its own cloud-backup script)."""
    st = read_status()
    builtin = getattr(sonopaths, "SCHEDULER", "windows") == "builtin"
    if st is None:
        if not builtin:
            return None
        return {"key": "feed:backup", "name": "Sonomill backup", "level": "warn",
                "text": "No backup has run yet. It runs every night, or now with: python -m sonomill.ops.backup run (docs/BACKUPS.md)"}
    if st.get("off"):
        return {"key": "feed:backup", "name": "Sonomill backup", "level": "warn", "text": "Backups are switched off"}
    try:
        age = (time.time() - STATUS.stat().st_mtime) / 3600
    except OSError:
        age = None
    where = " (this computer only: add an off-site location, docs/BACKUPS.md)" if st.get("local_only") else ""
    if not st.get("ok"):
        return {"key": "feed:backup", "name": "Sonomill backup", "level": "bad", "sig": "failed",
                "text": "Last backup FAILED: %s" % str(st.get("message"))[:200]}
    if st.get("partial"):
        return {"key": "feed:backup", "name": "Sonomill backup", "level": "warn", "sig": "partial",
                "text": "Last backup skipped some files: %s" % str(st.get("message"))[:200]}
    if age is not None and age > STALE_H:
        return {"key": "feed:backup", "name": "Sonomill backup", "level": "warn", "sig": "stale",
                "text": "Newest backup is %.0f h old (expected under %d h)" % (age, STALE_H)}
    return {"key": "feed:backup", "name": "Sonomill backup", "level": "ok",
            "text": "Backed up %s ago: %s, %s snapshots%s" % (("%.0f h" % age) if age is not None else "?", st.get("message", ""),
                                                            st.get("snapshots", "?"), where)}


def status(as_json=False):
    st = read_status() or {}
    repo, local = repository()
    st = dict(st, repository=mask_repo(repo), local_only=local, restic=bool(restic_bin()),
              password_set=bool(password()))
    if as_json:
        print(json.dumps(st, indent=1, ensure_ascii=False))
    else:
        row = health_row()
        print("where:     %s" % st["repository"])
        print("restic:    %s" % ("installed" if st["restic"] else "NOT installed"))
        print("password:  %s" % ("set" if st["password_set"] else "made on the first run"))
        print("last run:  %s" % (row["text"] if row else "never"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="back up now")
    r.add_argument("--dry-run", action="store_true", help="show what would be saved, write nothing")
    s = sub.add_parser("status", help="the last run and where backups go")
    s.add_argument("--json", action="store_true")
    sub.add_parser("snapshots", help="list the snapshots")
    rs = sub.add_parser("restore", help="restore a snapshot into an empty folder (never over the live files)")
    rs.add_argument("snapshot", help="a snapshot id from `snapshots`, or latest")
    rs.add_argument("--target", required=True, help="an empty folder to restore into")
    rs.add_argument("--include", action="append", default=[], help="only this path (repeatable)")
    sub.add_parser("check", help="verify the repository")
    pw = sub.add_parser("password", help="print the repository password, to keep somewhere off this machine")
    pw.add_argument("--set", action="store_true", help="type in the password of an existing backup (restoring onto a new machine)")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if a.cmd == "run":
        return run(dry=a.dry_run)
    if a.cmd == "status" or a.cmd is None:
        return status(as_json=getattr(a, "json", False))
    if a.cmd == "password" and a.set:
        import getpass
        from sonomill.core import sonokeys
        v = getpass.getpass("Password of the existing backup: ").strip()
        if not v:
            return 1
        sonokeys.set_value("backup_password", v)
        print("Saved. Check it with: python -m sonomill.ops.backup snapshots")
        return 0
    if a.cmd == "password":
        pw = password()
        if not pw:
            print("No backup password yet: it is made on the first run (python -m sonomill.ops.backup run).")
            return 1
        print(pw)
        print("Keep this somewhere off this machine (a password manager). Without it the backup cannot be read.", file=sys.stderr)
        return 0
    try:
        if a.cmd == "snapshots":
            res = restic(["snapshots", "--host", HOST, "--tag", TAG], timeout=600)
        elif a.cmd == "check":
            res = restic(["check"], timeout=3600)
        elif a.cmd == "restore":
            t = Path(a.target)
            if t.exists() and any(t.iterdir()):
                print("Restore into an EMPTY folder, then copy back what you need (with Sonomill stopped).", file=sys.stderr)
                return 2
            args = ["restore", a.snapshot, "--target", str(t), "--host", HOST, "--tag", TAG]
            for i in a.include:
                args += ["--include", i]
            res = restic(args, timeout=6 * 3600)
        else:
            ap.print_help()
            return 2
    except (FileNotFoundError, RuntimeError) as e:
        print(e, file=sys.stderr)
        return 1
    sys.stdout.write(res.stdout or "")
    sys.stderr.write(res.stderr or "")
    return res.returncode


if __name__ == "__main__":
    sys.exit(main())
