"""Consistent snapshots of a (WAL-mode) SQLite database while another process may be writing."""
import os, sqlite3, time
from pathlib import Path


def _clear_destination(dst):
    for ext in ("", "-wal", "-shm"):
        try:
            os.unlink(dst + ext)
        except FileNotFoundError:
            pass


def _owner_only(path):
    """24 Nov 2026 (security review finding 4): DB copies hold every listener's plays and Navidrome's password table, which
    uses the built-in key, so a copy must not inherit the repo's open ACL (Users read, sandbox accounts modify). Creates the
    empty file and makes it readable only by this account, SYSTEM and Administrators before any data is written. Copies under
    the user's own profile (ndread snapshots in %LOCALAPPDATA%) are already private and are skipped. Never fails the copy."""
    if os.name != "nt":
        return
    try:
        prof = os.path.normcase(os.path.abspath(os.environ.get("USERPROFILE", "~")))
        if os.path.normcase(os.path.abspath(path)).startswith(prof + os.sep):
            return
        open(path, "wb").close()
        import subprocess
        icacls = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "icacls.exe")
        me = "%s\\%s" % (os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", ""))
        subprocess.run([icacls, path, "/inheritance:r", "/grant:r", me + ":F", "*S-1-5-18:F", "*S-1-5-32-544:F"],
                       capture_output=True, timeout=30, creationflags=(0x08000000 if os.name == "nt" else 0))
    except Exception:
        pass


def snapshot(src, dst, retries=3):
    """Copy src to dst through SQLite's backup API as one consistent, self-contained file.

    If SQLite cannot produce a snapshot after the retries, fail closed. Copying the
    main DB and WAL sidecars separately can silently create an inconsistent view.
    """
    src, dst = str(src), str(dst)
    _clear_destination(dst)
    _owner_only(dst)
    last = None
    attempts = max(1, int(retries))
    for i in range(attempts):
        s = d = None
        try:
            s = sqlite3.connect(Path(src).resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
            d = sqlite3.connect(dst)
            s.backup(d)
            return "backup"
        except Exception as e:
            last = e
            if i + 1 < attempts:
                time.sleep(2)
        finally:
            for c in (d, s):
                try:
                    if c: c.close()
                except Exception: pass
    _clear_destination(dst)
    raise RuntimeError("SQLite backup failed after %d attempts; refusing an unsafe sidecar copy: %s" % (attempts, last)) from last
