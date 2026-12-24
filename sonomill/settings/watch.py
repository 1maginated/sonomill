r"""sonomill/settings/watch.py - other services on this server or network that System > Health looks after (24 Dec 2026, roadmap 78f).

config.json "health_services": [{"name", "port", "host"?, "level"}], read by dashboard/serverdata.py services(). Added and taken out
one at a time, never as a whole list: an admin who came through the listener page doesn't see the owner's own services
(dashboard/server.py scrub_owner_only), so saving the list they see would drop those.
"""
import re

import sonopaths

HOME = "127.0.0.1"
LEVELS = {"bad": "a problem", "warn": "a warning", "": "only shown"}
MOST = 30
_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.:_-]{0,251}[A-Za-z0-9])?$")


def _rows(raw):
    rows = raw.get("health_services")
    return rows if isinstance(rows, list) else []


def _seen(x):
    """One row as the page and the checks see it, or None for one that isn't usable."""
    if not isinstance(x, dict) or not str(x.get("name") or "").strip():
        return None
    try:
        port = int(x.get("port"))
    except (TypeError, ValueError):
        return None
    if not 0 < port < 65536:
        return None
    return {"name": str(x["name"]).strip()[:40], "host": str(x.get("host") or HOME), "port": port, "level": x.get("level") if x.get("level") in ("bad", "warn") else ""}


def _same(x, name, host, port):
    r = _seen(x)
    return bool(r) and (r["name"], r["host"], r["port"]) == (name, host, port)


def load():
    from sonomill.settings import storage
    return [r for r in map(_seen, _rows(storage._read(sonopaths.CONFIG_FILE))) if r]


def clean(body):
    name, host, level = (str(body.get(k) or "").strip() for k in ("name", "host", "level"))
    if not name or len(name) > 40 or any(ord(c) < 32 or c in "<>" for c in name):
        raise ValueError("Give it a name of up to 40 ordinary characters.")
    if host and not _HOST.match(host):
        raise ValueError("The computer is a name or an address, without http:// and without a port.")
    if level not in LEVELS:
        raise ValueError("Pick one of the choices for when it stops.")
    try:
        port = int(str(body.get("port") or "").strip())
    except ValueError:
        port = 0
    if not 0 < port < 65536:
        raise ValueError("The port is a number from 1 to 65535.")
    return {"name": name, "host": host or HOME, "port": port, "level": level}


def add(row):
    from sonomill.settings import storage
    now = load()
    if any((r["host"], r["port"]) == (row["host"], row["port"]) for r in now):
        raise ValueError("That port is watched already.")
    if len(now) >= MOST:
        raise ValueError("%d services are the most it watches." % MOST)

    def put(raw):
        new = {"name": row["name"], "port": row["port"], "level": row["level"] or None}
        if row["host"] != HOME:
            new["host"] = row["host"]
        raw["health_services"] = _rows(raw) + [new]
    return storage._write(sonopaths.CONFIG_FILE, put, "watch")


def remove(name, host, port):
    """True when it was there."""
    from sonomill.settings import storage

    def put(raw):
        raw["health_services"] = [x for x in _rows(raw) if not _same(x, name, host, port)]
    if not any(_same(r, name, host, port) for r in load()):
        return False
    return storage._write(sonopaths.CONFIG_FILE, put, "watch")
