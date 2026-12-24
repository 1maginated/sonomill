r"""Services and keys (2 Dec 2026): data and actions for Settings > Services and keys (static/app/js/pages/keys.js).

Every install brings its own keys and contact: nothing defaults to the project owner's. The values live in sonomill.core.sonokeys's store
(dashboard\keys.secrets.json, git-ignored, 0600 on Linux/macOS), an environment variable SONO_<ID> wins over it.

Rules:
  * A full secret is never sent to a browser, logged or kept in this panel's cache. The page sees "set", where it comes from
    and at most the last 4 characters.
  * 13 Dec 2026 (roadmap item 18, owner's decision: admins are owners): admins who come through the listener page can
    set every key and the cookie files too. (Immich, the one exception, was removed on 14 Dec 2026 with the Photos page,
    roadmap item 35; ADMIN_HIDDEN stays for any later owner-only key.) A change to a cookie file or a formerly owner-only key
    from anywhere but this PC alerts the owner (admin_alert.py), naming the setting, never the value.
  * 20 Dec 2026 (roadmap 66, A2): a change to an alert target (phone alerts, webhook, heartbeat) from anywhere but this PC
    sends one alert to the targets as they were before it, so changing the topic can't silence the owner's phone unseen.
  * get() is cached and does not know who is asking, so it carries only counts. The rows come from the "list" action.

Actions (the dashboard gate, this PC or the tailnet plus X-Dash, runs in server.py first):
  list   {}                         -> {rows, cookies, owner}
  set    {id, value}                -> {row}            save a key or contact (validated)
  clear  {id, confirmed}            -> {row}            remove the value saved here (env vars and older key files stay)
  cookie {id, value}                -> {cookie}         the cookies setting in config.json ("" = none); shown on Settings >
                                                        Music sources since 24 Dec 2026 (roadmap 78e)
  test   {id}                       -> {row, test}      one small call to that row's service with the saved value
                                                        (19 Dec 2026, roadmap 61; sonomill/settings/keytest.py). The page
                                                        runs it right after Save for "auto" rows; ntfy and the webhook send a
                                                        real test alert, so they only run on the owner's press.
"""
import json
import os
import re
import sys

import admin_alert
import common as c
from sonomill.core.config_lock import lock_config
from sonomill.core.durable import replace_retry

if str(c.NAV) not in sys.path:
    sys.path.append(str(c.NAV))

ID = "keys"
TITLE = "Services and keys"
ORDER = 95
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "keys", "main", "lock"

_CTRL = re.compile(r"[\x00-\x1f\x7f]")
# Keys hidden from admins on the listener page. Empty since 14 Dec 2026: the Immich key went with the Photos page (item 35).
ADMIN_HIDDEN = set()


class _Bad(Exception):
    pass


def _sk():
    import importlib
    from sonomill.core import sonokeys
    return sonokeys if hasattr(sonokeys, "SERVICES") else importlib.reload(sonokeys)


def _kt():
    from sonomill.settings import keytest
    return keytest


def get():
    sk = _sk()
    rows = sk.status(include_local=False)
    n = sum(1 for r in rows if r["set"])
    contact = any(r["id"] == "musicbrainz_contact" and r["set"] for r in rows)
    broken = sum(1 for r in rows if r["set"] and (r.get("test") or {}).get("ok") is False)
    return {"status": "warn" if broken else ("ok" if contact else "info"),
            "summary": "%d of %d shared service settings filled in%s%s" % (
                n, len(rows), "" if contact else "; no MusicBrainz contact yet",
                "; %d not working" % broken if broken else ""),
            "blocks": [], "alerts": [], "data": {"set": n, "total": len(rows), "contact": contact, "not_working": broken}}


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
            import sonopaths
            v = sonopaths._default_cookies()
        if v.lower() == "none":                                  # what a new install starts with: the same as not set
            v = ""
        row = {"id": cid, "label": s["label"], "what": s["what"], "get_url": s["get_url"], "set": bool(env or v),
               "source": "env" if env else ("config.json" if v else ""), "editable": owner and not env}
        if owner:                                                # a path on this PC; admins only learn whether one is set
            row["value"] = env or v
        out.append(row)
    return out


def _rows(sk, ctx):
    rows = sk.status(include_local=True)
    if ctx.proxied:
        rows = [r for r in rows if r["id"] not in ADMIN_HIDDEN]
    kt = _kt()
    for r in rows:
        r["test_kind"] = kt.kind(r["id"])
    return rows


def _cookie(body, ctx):
    sk = _sk()
    cid = str(body.get("id") or "")
    if cid not in sk.COOKIE_SETTINGS:
        raise _Bad("Unknown cookie setting.")
    v = str(body.get("value") or "").strip()
    if len(v) > 400 or _CTRL.search(v):
        raise _Bad("Use a browser name (firefox, chrome, edge ...) or the path of a cookies.txt file.")
    if not getattr(ctx, "is_local", False) and not admin_alert.cookie_value_ok(v, c.NAV):
        raise _Bad(admin_alert.COOKIE_HINT)
    path = sk.COOKIE_SETTINGS[cid]["path"]
    f = _cfg_path()
    with lock_config(f):
        cfg = _read_cfg()
        blk = cfg
        for k in path[:-1]:
            if not isinstance(blk.get(k), dict):
                blk[k] = {}
            blk = blk[k]
        blk[path[-1]] = v
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".json.tmp-keys")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, f)
    ctx.log("keys: %s %s" % (cid, "set" if v else "cleared"))       # the path is not logged
    admin_alert.notify(ctx, sk.COOKIE_SETTINGS[cid]["label"])
    return 200, {"ok": True, "message": "%s %s. Used from the next run." % (sk.COOKIE_SETTINGS[cid]["label"], "saved" if v else "turned off"),
                 "cookie": next(r for r in _cookie_rows(True) if r["id"] == cid)}


# ---- keys -------------------------------------------------------------------------------------------------------------
def _row(sk, name, ctx):
    for r in _rows(sk, ctx):
        if r["id"] == name:
            return r
    raise _Bad("Unknown service.")


def _check_id(sk, body, ctx):
    name = str(body.get("id") or "")
    if name not in sk.SERVICES:
        raise _Bad("Unknown service.")
    if name in ADMIN_HIDDEN and ctx.proxied:
        raise _Bad("Only the server's owner can change this one, from the server PC or its tailnet.")
    return name


def act(action, body, ctx):
    sk = _sk()
    try:
        if action == "list":
            return 200, {"rows": _rows(sk, ctx), "cookies": _cookie_rows(True), "owner": True,
                         "store": "dashboard/keys.secrets.json"}
        if action == "set":
            name = _check_id(sk, body, ctx)
            before = (admin_alert.current_targets(), sk.get(name)) if name in admin_alert.ALERT_KEYS else None
            if sk.lookup(name)[1] == "env":
                raise _Bad("%s is set by the environment variable SONO_%s, which wins. Change it there (Docker: .env)." % (
                    sk.SERVICES[name]["label"], name.upper()))
            try:
                sk.set_value(name, body.get("value"))
            except ValueError as e:
                raise _Bad(str(e))
            ctx.log("keys: %s saved" % name)                     # never the value
            if sk.SERVICES[name].get("local_only"):
                admin_alert.notify(ctx, sk.SERVICES[name]["label"])
            if before is not None and sk.get(name) != before[1]:  # roadmap 66 A2: tell the phone that was getting alerts
                admin_alert.notify_old_targets(ctx, sk.SERVICES[name]["label"], before[0])
            return 200, {"ok": True, "message": "%s saved." % sk.SERVICES[name]["label"], "row": _row(sk, name, ctx)}
        if action == "clear":
            name = _check_id(sk, body, ctx)
            ctx.need_confirm(body, "Remove the %s saved here? Features that use it stop using it from their next run." % sk.SERVICES[name]["label"])
            before = (admin_alert.current_targets(), sk.get(name)) if name in admin_alert.ALERT_KEYS else None
            sk.clear(name)
            ctx.log("keys: %s removed" % name)
            if sk.SERVICES[name].get("local_only"):
                admin_alert.notify(ctx, sk.SERVICES[name]["label"])
            if before is not None and sk.get(name) != before[1]:
                admin_alert.notify_old_targets(ctx, sk.SERVICES[name]["label"], before[0])
            row = _row(sk, name, ctx)
            still = {"env": " The environment variable %s still sets one." % row["env"],
                     "older key file": " An older key file next to the project still sets one; delete that file to stop it."}.get(row["source"], "")
            return 200, {"ok": True, "message": "%s removed.%s" % (sk.SERVICES[name]["label"], still), "row": row}
        if action == "test":
            name = _check_id(sk, body, ctx)
            kt = _kt()
            if not kt.kind(name):
                raise _Bad("%s has no test." % sk.SERVICES[name]["label"])
            res = kt.run(name)
            ctx.log("keys: %s tested: %s" % (name, {True: "works", False: "not working", None: "not tested"}[res["ok"]]))
            word = {True: "works", False: "isn't working", None: "couldn't be tested"}[res["ok"]]
            return 200, {"ok": True, "message": "%s %s. %s" % (sk.SERVICES[name]["label"], word, res["why"]),
                         "test": res, "row": _row(sk, name, ctx)}
        if action == "cookie":
            return _cookie(body, ctx)
        return 404, {"error": "unknown action"}
    except _Bad as e:
        return 400, {"error": str(e)}
