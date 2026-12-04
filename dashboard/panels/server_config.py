"""Local owner editor for dashboard/config.json, the single source for server options."""
import json
import os
import shutil
import threading
import time

import sonopaths

ID = "server_config"
TITLE = "Server configuration"
ORDER = 105
TTL = 0
PAGE, TAB, SLOT, ICON = "settings", "server", "main", "sliders"

_LOCK = threading.Lock()
_MAX_BYTES = 64 * 1024


def get():
    path = sonopaths.CONFIG_FILE
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        text = "{}\n"
    return {"status": "info", "summary": "Edit Sonomill server options as JSON.",
            "data": {"text": text}}


def act(action, body, ctx):
    if action != "save":
        return 404, {"error": "unknown action"}
    if not (ctx.is_local or ctx.proxied):
        return 403, {"error": "Server configuration can only be changed by an admin on the Sonomill server or listener page."}
    text = body.get("text")
    if not isinstance(text, str) or len(text.encode("utf-8")) > _MAX_BYTES:
        return 400, {"error": "Configuration must be text smaller than 64 KB."}
    try:
        config = json.loads(text)
    except json.JSONDecodeError as e:
        return 400, {"error": "Invalid JSON at line %d, column %d: %s" % (e.lineno, e.colno, e.msg)}
    if not isinstance(config, dict):
        return 400, {"error": "Configuration must be a JSON object."}

    ctx.need_confirm(body, "Replace Sonomill's server configuration? A timestamped backup is saved first.")
    path = sonopaths.CONFIG_FILE
    rendered = json.dumps(config, indent=2, ensure_ascii=False) + "\n"
    with _LOCK:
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
    ctx.log("server configuration saved")
    return 200, {"ok": True, "message": "Saved. Restart Sonomill to apply folder, network, or model settings."}
