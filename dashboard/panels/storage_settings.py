"""Storage and backups (14 Dec 2026, roadmap item 41c): Settings > Storage and backups.

Shows where music, Sonomill's data and the backups live with their free space (read only), and edits the storage guard's
levels (users.json "storage_guard", diskguard.py) and what the backup keeps (config.json "backup", backup.py). The logic
lives in sonomill/settings/storage.py. Every save asks first and logs what changed (names, never paths).
Actions: save {guard: {...}}, {backup: {...}} or {backup_folder: "D:\\SonomillBackups"}.
  get_restic {}  -> fetch the backup program restic from its official release, after asking (sonomill/ops/resticget.py;
                    ui/resticget.js is the button, on three pages). Answers within seconds: {running, restic: {percent}}
                    while the download goes on, and {follow: true} then asks how far it is and never starts one.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "storage_settings"
TITLE = "Storage and backups"
ORDER = 19
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "storage", "main", "hard-drive"

AREA = {"library": "music drive", "data": "data drive"}
KEEP = {"daily": "daily", "weekly": "weekly", "monthly": "monthly"}


def get():
    from sonomill.settings import storage as S
    d = S.current()
    alerts = []
    if not d["guard"]["enabled"]:
        alerts.append({"key": "storage-guard-off", "level": "warn", "link": "#/settings/storage",
                       "text": "The storage guard is off, so jobs can fill a drive completely."})
    if not d["backup"]["enabled"]:
        alerts.append({"key": "backup-off", "level": "warn", "link": "#/settings/storage",
                       "text": "Backups are switched off."})
    return {"data": d, "status": "warn" if alerts else "ok", "alerts": alerts}


def _gb(v):
    return ("%g" % v) + " GB"


def describe_guard(new, cur):
    out = []
    if new.get("enabled", True) is not cur["enabled"]:
        out.append("storage guard %s" % ("on" if new.get("enabled", True) else "off"))
    for area in ("library", "data"):
        a, b = new.get(area) or {}, cur[area]
        for k, word in (("warn", "warning at"), ("stop", "jobs stop at"), ("resume", "start again at")):
            if k in a and float(a[k]) != float(b[k]):
                out.append("%s: %s %s" % (AREA[area], word, _gb(float(a[k]))))
    return out


def describe_backup(new, cur):
    out = []
    for k, word in (("enabled", "backups"), ("covers", "covers in the backup"), ("music", "music files in the backup")):
        if k in new and bool(new[k]) != cur[k]:
            out.append("%s %s" % (word, "on" if new[k] else "off"))
    for k, v in (new.get("keep") or {}).items():
        if k in cur["keep"] and v != cur["keep"][k]:
            out.append("keep %s %s" % (v, KEEP.get(k, k)))
    if "check_day" in new and new["check_day"] != cur["check_day"]:
        out.append("weekly check on %s" % new["check_day"])
    return out


def _get_restic(body, ctx):
    from sonomill.ops import resticget as R
    st = R.status()
    if not st["here"] and not st["busy"] and not body.get("follow"):
        if not st["can_get"]:
            return 400, {"error": "restic has no ready-made download here for this kind of computer. Install it with your system's package manager."}
        ctx.need_confirm(body, R.question())
        R.start(ctx.log)
    st = R.wait(2)
    if st["here"]:
        import feedkit
        feedkit.expire("serverhealth.backup")            # System > Backups and Health look again
        return 200, {"ok": True, "message": "The backup program is ready.", "restic": st}
    if st["busy"]:
        return 200, {"ok": True, "running": True, "message": "Getting restic.", "restic": st}
    return 502, {"error": st.get("problem") or "The download stopped before it was done. Press Get it again."}


def act(action, body, ctx):
    from sonomill.settings import storage as S
    if action == "get_restic":
        return _get_restic(body if isinstance(body, dict) else {}, ctx)
    if action != "save":
        return 400, {"error": "unknown action"}
    cur = S.current()
    if isinstance(body.get("guard"), dict):
        try:
            new = S.clean_guard(dict(cur["guard"], **body["guard"]))
        except ValueError as e:
            return 400, {"error": str(e)}
        lines = describe_guard(new, cur["guard"])
        if not lines:
            return 200, {"ok": True, "message": "Nothing changed.", "data": cur}
        off = "" if new["enabled"] else " With the guard off, a job can fill a drive until it's completely full."
        ctx.need_confirm(body, "Change the storage guard? %s.%s Jobs use it from their next run." % ("; ".join(lines), off))
        S.save_guard(new)
        ctx.log("storage guard: %s" % "; ".join(lines))
        if cur["guard"]["enabled"] and not new["enabled"]:      # roadmap 66 A3: a safety net off, the owner hears
            import admin_alert
            admin_alert.notify(ctx, "the storage guard (switched off)")
        return 200, {"ok": True, "message": "Saved.", "data": S.current()}
    if isinstance(body.get("backup"), dict):
        try:
            new = S.clean_backup(body["backup"])
        except ValueError as e:
            return 400, {"error": str(e)}
        lines = describe_backup(new, cur["backup"])
        if not lines:
            return 200, {"ok": True, "message": "Nothing changed.", "data": cur}
        fewer = any(new.get("keep", {}).get(k, v) < v for k, v in cur["backup"]["keep"].items())
        note = " Older backups beyond the new numbers are removed at the next run." if fewer else ""
        ctx.need_confirm(body, "Change the backups? %s.%s" % ("; ".join(lines), note))
        S.save_backup(new)
        ctx.log("backup settings: %s" % "; ".join(lines))
        # roadmap 66 A3 (20 Dec 2026): backups switched off or fewer kept, from anywhere but this PC, alerts the owner
        what = (["backups (switched off)"] if cur["backup"]["enabled"] and new.get("enabled") is False else []) + \
               (["how many backups are kept (fewer)"] if fewer else [])
        if what:
            import admin_alert
            admin_alert.notify(ctx, " and ".join(what))
        return 200, {"ok": True, "message": "Saved. The next backup uses it.", "data": S.current()}
    if isinstance(body.get("backup_folder"), str):             # 22 Dec 2026 (from the fresh-install test)
        place = cur["place"]
        if place["fixed"]:
            return 400, {"error": "Docker sets the backup folder: change SONO_BACKUP_DIR in .env." if place["fixed"] == "docker" else
                         "SONO_BACKUP_REPOSITORY sets the backup folder. Change it there."}
        try:
            new = S.clean_backup_folder(body["backup_folder"], getattr(ctx, "is_local", False))
        except ValueError as e:
            return 400, {"error": str(e)}
        if not place["online"] and _P(new) == _P(place["folder"]):
            return 200, {"ok": True, "message": "Backups already go there.", "data": cur}
        same = " It's on the same disk as your music, so one broken disk still loses both." if S._same_disk(new, S.sonopaths.LIB) else ""
        ctx.need_confirm(body, "Put backups in %s?%s The next backup starts a new set there. Backups you already have stay where "
                               "they are, and the backup password stays the same." % (new, same))
        S.save_backup_folder(new)
        ctx.log("backup folder changed")
        import admin_alert
        admin_alert.notify(ctx, "where backups go")
        return 200, {"ok": True, "message": "Saved. The next backup goes there.", "data": S.current()}
    return 400, {"error": "Nothing to save."}
