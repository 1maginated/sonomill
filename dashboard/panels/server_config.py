"""Editor for dashboard/config.json, the single source for server options.

13 Dec 2026 (roadmap item 18, owner's decision: admins are owners, no permission tiers): anyone the dashboard trusts can
save here, that is this PC, the owner's tailnet devices and admins through the listener page. Every save logs which keys
changed (names only, never values). A change to a guard setting from anywhere but this PC alerts the owner
(admin_alert.py). The editor keeps its 10 newest backups."""
import json
import hashlib
import os
import shutil
import time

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


def get():
    path = sonopaths.CONFIG_FILE
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raw = b""
    text = raw.decode("utf-8-sig") if raw else "{}\n"
    return {"status": "info", "summary": "Edit Sonomill server options as JSON.",
            "data": {"text": text, "revision": hashlib.sha256(raw).hexdigest()}}


def act(action, body, ctx):
    if action != "save":
        return 404, {"error": "unknown action"}
    if not (ctx.is_local or getattr(ctx, "is_tailnet", False) or ctx.proxied):
        return 403, {"error": "Server configuration can only be changed from the Sonomill server, the owner's devices, "
                              "or by an admin on the listener page."}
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
