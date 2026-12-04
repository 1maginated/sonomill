"""Local owner editor for dashboard/config.json, the single source for server options."""
import json
import hashlib
import os
import shutil
import time

from config_lock import lock_config
import sonopaths

ID = "server_config"
TITLE = "Server configuration"
ORDER = 105
TTL = 0
PAGE, TAB, SLOT, ICON = "settings", "server", "main", "sliders"

_MAX_BYTES = 64 * 1024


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
