"""Local owner editor for dashboard/config.json, the single source for server options."""
import json
import hashlib
import os
import re
import shutil
import time
from datetime import datetime

from config_lock import lock_config
import sonopaths

ID = "server_config"
TITLE = "Server configuration"
ORDER = 105
TTL = 0
PAGE, TAB, SLOT, ICON = "settings", "server", "main", "sliders"

_MAX_BYTES = 64 * 1024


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
            shutil.copy2(path, path.with_name(path.name + ".bak-server-config-" + time.strftime("%Y%m%d-%H%M%S")))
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
    if not (ctx.is_local or ctx.proxied):
        return 403, {"error": "Server configuration can only be changed by an admin on the Sonomill server or listener page."}
    if action == "timezone":
        return _set_timezone(body, ctx)
    if not (ctx.is_local or ctx.proxied):
        return 403, {"error": "Server configuration can only be changed by an admin on the Sonomill server or listener page."}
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
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = path.with_name(path.name + ".bak-server-config-" + stamp)
            suffix = 1
            while backup.exists():
                backup = path.with_name(path.name + ".bak-server-config-%s-%d" % (stamp, suffix))
                suffix += 1
            shutil.copy2(path, backup)
        tmp = path.with_name(path.name + ".tmp-server-config")
        tmp.write_text(rendered, encoding="utf-8")
        os.replace(tmp, path)
        new_revision = hashlib.sha256(path.read_bytes()).hexdigest()
    ctx.log("server configuration saved")
    return 200, {"ok": True, "revision": new_revision,
                 "message": "Saved. Restart Sonomill to apply folder, network, or model settings."}
