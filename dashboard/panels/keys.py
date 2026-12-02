r"""Services and keys (2 Dec 2026): data and actions for Settings > Services and keys (static/app/js/pages/keys.js).

Every install brings its own keys and contact: nothing defaults to the project owner's. The values live in sonokeys.py's store
(dashboard\keys.secrets.json, git-ignored, 0600 on Linux/macOS), an environment variable SONO_<ID> wins over it.

Rules:
  * A full secret is never sent to a browser, logged or kept in this panel's cache. The page sees "set", where it comes from
    and at most the last 4 characters.
  * Admins who come through the listener page (Navidrome admins) can set or remove the shared service keys (MusicBrainz
    contact, Last.fm, hosted AI). The owner-only keys (FreeLLMAPI, Immich, Tavily) and the cookie files (full logins to
    YouTube, SoundCloud, Bandcamp, and paths on this PC) are shown and changed only from this PC or the owner's tailnet.
  * get() is cached and does not know who is asking, so it carries only counts. The rows come from the "list" action.

Actions (the dashboard gate, this PC or the tailnet plus X-Dash, runs in server.py first):
  list   {}                         -> {rows, cookies, owner}
  set    {id, value}                -> {row}            save a key or contact (validated)
  clear  {id, confirmed}            -> {row}            remove the value saved here (env vars and older key files stay)
  cookie {id, value}                -> {cookie}         owner only: the cookies setting in config.json ("" = none)
"""
import json
import os
import re
import sys
import threading

import common as c

if str(c.NAV) not in sys.path:
    sys.path.append(str(c.NAV))

ID = "keys"
TITLE = "Services and keys"
ORDER = 95
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "keys", "main", "lock"

_CFG_LOCK = c.__dict__.setdefault("_keys_cfg_lock", threading.Lock())
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


class _Bad(Exception):
    pass


def _sk():
    import importlib
    import sonokeys
    return sonokeys if hasattr(sonokeys, "SERVICES") else importlib.reload(sonokeys)


def get():
    sk = _sk()
    rows = sk.status(include_local=False)
    n = sum(1 for r in rows if r["set"])
    contact = any(r["id"] == "musicbrainz_contact" and r["set"] for r in rows)
    return {"status": "ok" if contact else "info",
            "summary": "%d of %d shared service settings filled in%s" % (n, len(rows), "" if contact else "; no MusicBrainz contact yet"),
            "blocks": [], "alerts": [], "data": {"set": n, "total": len(rows), "contact": contact}}


# ---- cookies (paths in config.json) ----------------------------------------------------------------------------------
def _cfg_path():
    import sonopaths
    return sonopaths.CONFIG_FILE


def _read_cfg():
    try:
        return json.loads(_cfg_path().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except ValueError:
        raise _Bad("dashboard\\config.json cannot be read; nothing changed.")


def _cookie_value(cfg, path):
    v = cfg
    for k in path:
        v = v.get(k) if isinstance(v, dict) else None
    return (v or "").strip() if isinstance(v, str) else ""


def _cookie_rows(owner):
    sk = _sk()
    try:
        cfg = _read_cfg()
    except _Bad:
        cfg = {}
    out = []
    for cid, s in sk.COOKIE_SETTINGS.items():
        v = _cookie_value(cfg, s["path"])
        env = os.environ.get("SONO_" + cid.upper()) if cid == "ytdlp_cookies" else None
        if cid == "ytdlp_cookies" and not v and not env:
            v = "firefox" if os.name == "nt" else ""            # sonopaths' default on Windows
        row = {"id": cid, "label": s["label"], "what": s["what"], "get_url": s["get_url"], "set": bool(env or v),
               "source": "env" if env else ("config.json" if v else ""), "editable": owner and not env}
        if owner:                                                # a path on this PC; admins only learn whether one is set
            row["value"] = env or v
        out.append(row)
    return out


def _cookie(body, ctx):
    if ctx.proxied:
        raise _Bad("Cookie files are full logins, so only the server's owner changes them (from the server PC or its tailnet).")
    sk = _sk()
    cid = str(body.get("id") or "")
    if cid not in sk.COOKIE_SETTINGS:
        raise _Bad("Unknown cookie setting.")
    v = str(body.get("value") or "").strip()
    if len(v) > 400 or _CTRL.search(v):
        raise _Bad("Use a browser name (firefox, chrome, edge ...) or the path of a cookies.txt file.")
    path = sk.COOKIE_SETTINGS[cid]["path"]
    with _CFG_LOCK:
        cfg = _read_cfg()
        blk = cfg
        for k in path[:-1]:
            if not isinstance(blk.get(k), dict):
                blk[k] = {}
            blk = blk[k]
        blk[path[-1]] = v
        f = _cfg_path()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".json.tmp-keys")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, f)
    ctx.log("keys: %s %s" % (cid, "set" if v else "cleared"))       # the path is not logged
    return 200, {"ok": True, "message": "%s %s. Used from the next run." % (sk.COOKIE_SETTINGS[cid]["label"], "saved" if v else "turned off"),
                 "cookie": next(r for r in _cookie_rows(True) if r["id"] == cid)}


# ---- keys -------------------------------------------------------------------------------------------------------------
def _row(sk, name, owner):
    for r in sk.status(include_local=owner):
        if r["id"] == name:
            return r
    raise _Bad("Unknown service.")


def _check_id(sk, body, ctx):
    name = str(body.get("id") or "")
    if name not in sk.SERVICES:
        raise _Bad("Unknown service.")
    if sk.SERVICES[name].get("local_only") and ctx.proxied:
        raise _Bad("Only the server's owner can change this one, from the server PC or its tailnet.")
    return name


def act(action, body, ctx):
    sk = _sk()
    owner = not ctx.proxied
    try:
        if action == "list":
            return 200, {"rows": sk.status(include_local=owner), "cookies": _cookie_rows(owner), "owner": owner,
                         "store": "dashboard/keys.secrets.json"}
        if action == "set":
            name = _check_id(sk, body, ctx)
            if sk.lookup(name)[1] == "env":
                raise _Bad("%s is set by the environment variable SONO_%s, which wins. Change it there (Docker: .env)." % (
                    sk.SERVICES[name]["label"], name.upper()))
            try:
                sk.set_value(name, body.get("value"))
            except ValueError as e:
                raise _Bad(str(e))
            ctx.log("keys: %s saved" % name)                     # never the value
            return 200, {"ok": True, "message": "%s saved." % sk.SERVICES[name]["label"], "row": _row(sk, name, owner)}
        if action == "clear":
            name = _check_id(sk, body, ctx)
            ctx.need_confirm(body, "Remove the %s saved here? Features that use it stop using it from their next run." % sk.SERVICES[name]["label"])
            sk.clear(name)
            ctx.log("keys: %s removed" % name)
            row = _row(sk, name, owner)
            still = {"env": " The environment variable %s still sets one." % row["env"],
                     "older key file": " An older key file next to the project still sets one; delete that file to stop it."}.get(row["source"], "")
            return 200, {"ok": True, "message": "%s removed.%s" % (sk.SERVICES[name]["label"], still), "row": row}
        if action == "cookie":
            return _cookie(body, ctx)
        return 404, {"error": "unknown action"}
    except _Bad as e:
        return 400, {"error": str(e)}
