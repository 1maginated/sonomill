"""Editor for dashboard/config.json, the single source for server options.

13 Dec 2026 (roadmap item 18, owner's decision: admins are owners, no permission tiers): anyone the dashboard trusts can
save here, that is this PC, the owner's tailnet devices and admins through the listener page. Every save logs which keys
changed (names only, never values). A change to a guard setting from anywhere but this PC alerts the owner
(admin_alert.py). The editor keeps its 10 newest backups."""
import json
import hashlib
import os
import re
import shutil
import time
from datetime import datetime

import admin_alert

from config_lock import lock_config
import sonopaths

ID = "server_config"
TITLE = "Server configuration"
ORDER = 105
TTL = 0
PAGE, TAB, SLOT, ICON = "settings", "server", "main", "sliders"

_MAX_BYTES = 64 * 1024
_KEEP_BACKUPS = 10
_BACKUP_TAG = ".bak-server-config-"
# Settings that decide who gets in or hold a login. Changing them is allowed for every admin; the owner just hears about it.
GUARD = ("admin_web", "listener_web.blocked_logins", "listener_web.trusted_proxies", "ytdlp_cookies")
_MISSING = object()


def changed_keys(old, new, prefix="", depth=2):
    """Dotted names of the keys that differ, at most two levels deep (sorted). Values never leave this function."""
    old = old if isinstance(old, dict) else {}
    new = new if isinstance(new, dict) else {}
    out = []
    for k in sorted(set(old) | set(new), key=str):
        a, b = old.get(k, _MISSING), new.get(k, _MISSING)
        if a == b:
            continue
        name = prefix + str(k)
        if depth > 1 and isinstance(a, dict) and isinstance(b, dict):
            out += changed_keys(a, b, name + ".", depth - 1)
        else:
            out.append(name)
    return out


def _cookie_paths():
    try:
        import sonokeys
        return [tuple(v["path"]) for v in sonokeys.COOKIE_SETTINGS.values()]
    except Exception:
        return [("ytdlp_cookies",)]


def _dig(d, path):
    for k in path:
        d = d.get(k) if isinstance(d, dict) else None
    return d if isinstance(d, str) else ""


def _is_guard(name):
    return any(name == g or name.startswith(g + ".") or g.startswith(name + ".") for g in GUARD)


def _prune_backups(path):
    """Keep the newest _KEEP_BACKUPS editor backups. Names carry the time, so they sort by age (mtimes are the config's own,
    copied by copy2). Other editors' backups are not touched."""
    old = sorted(path.parent.glob(path.name + _BACKUP_TAG + "*"), key=lambda f: f.name)
    for f in old[:-_KEEP_BACKUPS]:
        try:
            f.unlink()
        except OSError:
            pass


_TZ_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_+-]{0,40}(/[A-Za-z0-9_+-]{1,40}){0,2}$")


def _zone_info():
    """10 Dec 2026: the time zone card (config "timezone", read by sonopaths.time_zone). What is saved, and what the server
    uses now: an empty setting means this computer's own zone."""
    try:
        cfg = json.loads(sonopaths.CONFIG_FILE.read_text(encoding="utf-8-sig") or "{}")
    except (OSError, ValueError):
        cfg = {}
    saved = str((cfg if isinstance(cfg, dict) else {}).get("timezone") or "")
    now = datetime.now(sonopaths.time_zone(saved))
    own = datetime.now().astimezone()
    return {"saved": saved, "env": bool(os.environ.get("SONO_TZ")),
            "offset": now.strftime("%z"), "now": now.strftime("%Y-%m-%d %H:%M"),
            "own_offset": own.strftime("%z"), "own_name": own.tzname() or ""}


def valid_zone(name):
    """"" (this computer's zone) or an IANA name zoneinfo knows. Windows without tzdata knows none, so a well-formed name
    is accepted there; sonopaths falls back to the computer's zone if it cannot load it."""
    if name == "":
        return True
    if not isinstance(name, str) or not _TZ_RE.match(name):
        return False
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones
    except ImportError:
        return True
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return not available_timezones()            # no zone database at all: trust the shape


def get():
    path = sonopaths.CONFIG_FILE
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raw = b""
    text = raw.decode("utf-8-sig") if raw else "{}\n"
    return {"status": "info", "summary": "Edit Sonomill server options as JSON.",
            "data": {"text": text, "revision": hashlib.sha256(raw).hexdigest(), "timezone": _zone_info()}}


def _set_timezone(body, ctx):
    name = body.get("timezone")
    name = name.strip() if isinstance(name, str) else name
    if not valid_zone(name):
        return 400, {"error": "Pick a time zone from the list, or leave it on this computer's own zone."}
    path = sonopaths.CONFIG_FILE
    with lock_config(path):
        try:
            cfg = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
        except FileNotFoundError:
            cfg = {}
        except ValueError:
            return 409, {"error": "config.json is not valid JSON; fix it in the editor below first."}
        if not isinstance(cfg, dict):
            return 409, {"error": "config.json must be a JSON object; fix it in the editor below first."}
        if name:
            cfg["timezone"] = name
        else:
            cfg.pop("timezone", None)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + _BACKUP_TAG + time.strftime("%Y%m%d-%H%M%S")))
            _prune_backups(path)
        tmp = path.with_name(path.name + ".tmp-server-config")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        revision = hashlib.sha256(path.read_bytes()).hexdigest()
    ctx.log("time zone set to %s" % (name or "this computer's own zone"))
    return 200, {"ok": True, "revision": revision, "timezone": _zone_info(),
                 "message": "Saved. Days and hours use it from the next overnight summary; restart Sonomill to use it everywhere at once."}


def act(action, body, ctx):
    if action not in ("save", "timezone"):
        return 404, {"error": "unknown action"}
    if not (ctx.is_local or getattr(ctx, "is_tailnet", False) or ctx.proxied):
        return 403, {"error": "Server configuration can only be changed from the Sonomill server, the owner's devices, "
                              "or by an admin on the listener page."}
    if action == "timezone":
        return _set_timezone(body, ctx)
    text = body.get("text")
    if not isinstance(text, str) or len(text.encode("utf-8")) > _MAX_BYTES:
        return 400, {"error": "Configuration must be text smaller than 64 KB."}
    revision = body.get("revision")
    if not isinstance(revision, str) or len(revision) != 64 or any(c not in "0123456789abcdef" for c in revision):
        return 400, {"error": "Reload the current configuration before saving."}
    try:
        config = json.loads(text)
    except json.JSONDecodeError as e:
        return 400, {"error": "Invalid JSON at line %d, column %d: %s" % (e.lineno, e.colno, e.msg)}
    if not isinstance(config, dict):
        return 400, {"error": "Configuration must be a JSON object."}

    ctx.need_confirm(body, "Replace Sonomill's server configuration? A timestamped backup is saved first.")
    path = sonopaths.CONFIG_FILE
    rendered = json.dumps(config, indent=2, ensure_ascii=False) + "\n"
    with lock_config(path):
        try:
            current = path.read_bytes()
        except FileNotFoundError:
            current = b""
        if hashlib.sha256(current).hexdigest() != revision:
            return 409, {"error": "Configuration changed since it was loaded. Reload it and reapply your edits.", "conflict": True}
        try:
            before = json.loads(current.decode("utf-8-sig") or "{}")
        except (ValueError, UnicodeDecodeError):
            before = {}
        if not ctx.is_local:                  # only new values are checked: the owner's own setting from this PC stays as it is
            bad = [".".join(k) for k in _cookie_paths() if _dig(config, k) != _dig(before, k)
                   and not admin_alert.cookie_value_ok(_dig(config, k), sonopaths.NAV)]
            if bad:
                return 400, {"error": "%s: %s" % (", ".join(bad), admin_alert.COOKIE_HINT)}
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = path.with_name(path.name + _BACKUP_TAG + stamp)
            suffix = 1
            while backup.exists():
                backup = path.with_name(path.name + ".bak-server-config-%s-%d" % (stamp, suffix))
                suffix += 1
            shutil.copy2(path, backup)
            _prune_backups(path)
        tmp = path.with_name(path.name + ".tmp-server-config")
        tmp.write_text(rendered, encoding="utf-8")
        os.replace(tmp, path)
        new_revision = hashlib.sha256(path.read_bytes()).hexdigest()
    changed = changed_keys(before, config)
    shown = ", ".join(changed[:20]) + (" and %d more" % (len(changed) - 20) if len(changed) > 20 else "")
    ctx.log("server configuration saved; changed: %s" % (shown or "nothing"))
    guard = [k for k in changed if _is_guard(k)]
    if guard:
        admin_alert.notify(ctx, ", ".join(guard))
    return 200, {"ok": True, "revision": new_revision,
                 "message": "Saved. Restart Sonomill to apply folder, network, or model settings."}
