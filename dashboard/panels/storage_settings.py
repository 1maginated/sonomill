"""Storage and backups (14 Dec 2026, roadmap item 41c): Settings > Storage and backups.

Shows where music, Sonomill's data and the backups live with their free space (read only), and edits the storage guard's
levels (users.json "storage_guard", diskguard.py) and what the backup keeps (config.json "backup", backup.py). The logic
lives in sonomill/settings/storage.py. Every save asks first and logs what changed (names, never paths).
Actions: save {guard: {...}} or {backup: {...}}.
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


def act(action, body, ctx):
    from sonomill.settings import storage as S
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
    return 400, {"error": "Nothing to save."}
