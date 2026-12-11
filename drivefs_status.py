r"""drivefs_status.py (21 Nov 2026): is Google Drive for Desktop keeping up with uploads? Read-only.

Reads a consistent snapshot (dbsnap) of Drive for Desktop's own metadata database, never the live file:
  operations         its queue of changes not yet confirmed by Google (uploads, renames, deletes)
  local_stable_ids   items that exist only locally so far (no cloud id yet)
These tables are UNDOCUMENTED (Drive app 134.0, Nov 2026). Treat the numbers as a hint: feedhealth.py warns only when work is
still pending long after the last backup, or when the app is not running at all.
    python drivefs_status.py
"""
import glob, json, os, sqlite3, tempfile

BASE = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "DriveFS")


def status():
    """{'running': bool, 'pending_ops': int|None, 'local_only': int|None, 'error': str|None}"""
    out = {"running": False, "pending_ops": None, "local_only": None, "error": None}
    try:
        import psutil
        out["running"] = any((p.info["name"] or "").lower() == "googledrivefs.exe" for p in psutil.process_iter(["name"]))
    except Exception as e:
        out["error"] = "process check: %s" % e
    dbs = [p for p in glob.glob(os.path.join(BASE, "*", "metadata_sqlite_db")) if os.path.basename(os.path.dirname(p)).isdigit()]
    if not dbs:
        out["error"] = "no Drive account database found"
        return out
    fd, tmp = tempfile.mkstemp(prefix="drivefs-", suffix=".db")   # 11 Dec 2026 (code scanning alert 7): was mktemp, a name only
    os.close(fd)
    try:
        import dbsnap
        dbsnap.snapshot(max(dbs, key=os.path.getmtime), tmp)
        con = sqlite3.connect(tmp)
        try:
            out["pending_ops"] = con.execute("select count(*) from operations").fetchone()[0]
            out["local_only"] = con.execute("select count(*) from local_stable_ids").fetchone()[0]
        finally:
            con.close()
    except Exception as e:
        out["error"] = "database read: %s" % str(e)[:120]
    finally:
        try: os.unlink(tmp)
        except OSError: pass
    return out


if __name__ == "__main__":
    print(json.dumps(status()))
