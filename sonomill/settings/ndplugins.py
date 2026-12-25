r"""sonomill/settings/ndplugins.py - Navidrome's other plugins: on or off, who and what for, what they may do, and errors (25 Dec 2026, roadmap 78l).

Settings > Navidrome shows them. Sonomill's own plugin isn't here: panels/bridge.py looks after that one. A plugin is somebody else's
program inside Navidrome, so switching one on says first what it asked to be allowed. Each plugin brings its own form for its settings;
those stay in Navidrome, and what is saved in them (often a key) never leaves this module.
"""
import json

import sonomill.settings  # noqa: F401  (puts the app folder on the import path)
from sonomill.ops.bridge import PLUGIN_ID
from sonomill.settings.ndlibrary import Refused, _api

# what a plugin can ask for (Navidrome's plugins/manifest-schema.json, 0.65.0), in the order that matters to an admin
MAY = {
    "http": "Talk to %s", "websocket": "Keep a connection open to %s", "users": "See names and plays of the people it is for",
    "scrobbleRetriever": "Read the plays of the people it is for", "subsonicapi": "Use Navidrome like a music app, as the people it is for",
    "library": "See the libraries it is for", "matcher": "Look up songs in your library", "artwork": "Make links to covers",
    "storage": "Keep files of its own on the server", "kvstore": "Keep data of its own on the server", "cache": "Remember things for a while",
    "scheduler": "Run at set times", "taskqueue": "Run jobs in the background",
}
SHOW_HOSTS = 4


def _text(v, most=300):
    return " ".join(str(v or "").split())[:most]


def _json(v, kind):
    try:
        out = json.loads(v) if isinstance(v, str) and v else v
    except ValueError:
        out = None
    return out if isinstance(out, kind) else kind()


def _hosts(p):
    hosts = [_text(h, 80) for h in p.get("requiredHosts") or [] if h] if isinstance(p.get("requiredHosts"), list) else []
    if not hosts or "*" in hosts:
        return "any address"
    more = len(hosts) - SHOW_HOSTS
    return ", ".join(hosts[:SHOW_HOSTS]) + (" and %d more" % more if more > 0 else "")


def _may(perms):
    out = []
    for key in [k for k in MAY if k in perms] + sorted(k for k in perms if k not in MAY):
        p = perms[key] if isinstance(perms[key], dict) else {}
        what = MAY.get(key, _text(key, 40))
        if "%s" in what:
            what = what % _hosts(p)
        if key == "library" and p.get("filesystem") is True:
            what = "See the libraries it is for, and read their files"
        out.append({"what": what, "why": _text(p.get("reason"))})
    return out


def _one(r):
    m = _json(r.get("manifest"), dict)
    perms = m.get("permissions") if isinstance(m.get("permissions"), dict) else {}
    lib = perms.get("library") if isinstance(perms.get("library"), dict) else {}
    site = _text(m.get("website"))
    return {"id": str(r["id"]), "name": _text(m.get("name"), 80) or str(r["id"]), "version": _text(m.get("version"), 30), "author": _text(m.get("author"), 80), "about": _text(m.get("description")),
            "site": site if site.startswith(("https://", "http://")) else "", "on": bool(r.get("enabled")), "error": _text(r.get("lastError"), 500), "may": _may(perms), "form": bool(m.get("config")),
            "people": {"all": bool(r.get("allUsers")), "ids": [str(x) for x in _json(r.get("users"), list)]} if "users" in perms else None,
            "libs": {"all": bool(r.get("allLibraries")), "ids": [x for x in _json(r.get("libraries"), list) if isinstance(x, int)],
                     "write": bool(r.get("allowWriteAccess")) if lib.get("filesystem") is True else None} if "library" in perms else None}


def _records(api):
    """Navidrome's list without ours, or None when plugins are off there or it is older than 0.64."""
    try:
        rows = api.plugins()
    except RuntimeError as e:
        if str(e).endswith("HTTP 404"):
            return None
        raise
    return [r for r in rows if isinstance(r, dict) and r.get("id") and r["id"] != PLUGIN_ID] if isinstance(rows, list) else []


def plugins(api):
    """{"on": whether Navidrome has plugins on, "plugins", "people": [{"id", "name"}], "libs": the same}"""
    rows = _records(api)
    if rows is None:
        return {"on": False, "plugins": [], "people": [], "libs": []}
    out = sorted((_one(r) for r in rows), key=lambda p: p["name"].lower())
    people = [{"id": str(u["id"]), "name": str(u.get("name") or u.get("userName") or ""), "login": str(u.get("userName") or "")} for u in api.users()] if any(p["people"] for p in out) else []
    libs = [{"id": int(x["id"]), "name": str(x.get("name") or "")} for x in api.libraries()] if any(p["libs"] for p in out) else []
    return {"on": True, "plugins": out, "people": sorted(people, key=lambda x: x["name"].lower()), "libs": sorted(libs, key=lambda x: x["name"].lower())}


def folder():
    """Navidrome's plugins folder as Navidrome sees it, or ""."""
    from sonomill.settings import ndserver
    cfg = {k.lower(): v for k, v in ((ndserver._read() or {}).get("cfg") or {}).items()}
    return str(cfg.get("plugins.folder") or "")


def look(api=None):
    try:
        (api or _api()).rescan_plugins()
    except RuntimeError as e:
        raise Refused("Plugins are off in Navidrome." if str(e).endswith("HTTP 404") else "Navidrome couldn't look in its plugins folder. Its log says why.") from None


def _find(api, pid):
    cur = next((r for r in _records(api) or [] if r["id"] == pid), None)
    if not cur:
        raise Refused("That plugin is gone. Reload the page.")
    return _one(cur)


def _send(api, p, body):
    """Navidrome answers with a bare error number, and keeps the reason with the plugin."""
    try:
        api.update_plugin(p["id"], body)
    except RuntimeError:
        why = _find(api, p["id"])["error"]
        raise Refused("%s didn't start: %s" % (p["name"], why) if why else "Navidrome refused it. Its log says why.") from None


def _nobody(p):
    return p["people"] and not (p["people"]["all"] or p["people"]["ids"])


def _nothing(p):
    return p["libs"] and not (p["libs"]["all"] or p["libs"]["ids"])


def switch(pid, on, api=None):
    """-> (what to ask first or "", a function that does it and gives back what to say)"""
    api = api or _api()
    p = _find(api, pid)
    if p["on"] == on:
        return "", None
    if not on:
        return "", lambda: _send(api, p, {"enabled": False}) or "%s is off." % p["name"]
    if _nobody(p) or _nothing(p):
        raise Refused("First pick %s %s is for, and save that." % (" and ".join(w for w, x in (("who", _nobody(p)), ("which libraries", _nothing(p))) if x), p["name"]))
    may = "; ".join(m["what"][0].lower() + m["what"][1:] for m in p["may"])
    by = " by %s" % p["author"] if p["author"] else ""
    return ("Switch on %s%s? It is a program made by somebody else, and it runs inside Navidrome. %s" % (p["name"], by, "It may: %s." % may if may else "It asked for no special rights."),
            lambda: _send(api, p, {"enabled": True}) or "%s is on." % p["name"])


def scope(pid, people=None, libs=None, write=None, api=None):
    """Who and which libraries a plugin is for: "all" or a list of ids. -> (what to ask first or "", a function that saves it, or None)"""
    api = api or _api()
    p = _find(api, pid)
    new, asks = {}, []
    for got, now, known, every, some, conv in ((people, p["people"], lambda: {str(u["id"]) for u in api.users()}, "allUsers", "users", str),
                                               (libs, p["libs"], lambda: {int(x["id"]) for x in api.libraries()}, "allLibraries", "libraries", int)):
        if got is None or now is None:
            continue
        if got != "all" and not isinstance(got, list):
            raise Refused("Nothing picked.")
        try:
            ids = now["ids"] if got == "all" else sorted({conv(x) for x in got} & known())       # the picks are kept for when "all" goes off again
        except (TypeError, ValueError):
            raise Refused("Nothing picked.") from None
        if ((got == "all") != now["all"]) or set(ids) != set(now["ids"]):
            new.update({every: got == "all", some: json.dumps(ids)})
            now.update(all=got == "all", ids=ids)
    if isinstance(write, bool) and p["libs"] and p["libs"]["write"] is not None and write != p["libs"]["write"]:
        new["allowWriteAccess"] = write
        if write:
            asks.append("Let %s change and delete your music files?" % p["name"])
    if not new:
        return "", None
    if p["on"] and (_nobody(p) or _nothing(p)):
        asks.append("With nothing picked, Navidrome switches %s off. Save it?" % p["name"])
    return " ".join(asks), lambda: _send(api, p, new)
