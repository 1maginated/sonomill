r"""sonomill/settings/watch.py - other services on this server or network that System > Health looks after (24 Dec 2026, roadmap 78f).

config.json "health_services": [{"name", "port", "host"?, "level"}], read by dashboard/serverdata.py services(). Added and taken out
one at a time, never as a whole list: an admin who came through the listener page doesn't see the owner's own services
(dashboard/server.py scrub_owner_only), so saving the list they see would drop those.

config.json "watch_tasks" (30 Dec 2026): names of this server's own Windows scheduled tasks for the Scheduled tasks list
(dashboard/panels/tasks.py), such as a backup that has nothing to do with Sonomill. It is edited in the configuration file.
"""
import ast
import re
import subprocess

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


# ---- this server's own Windows tasks ----------------------------------------------------------------------------------
# Until this version the list in dashboard/panels/tasks.py also held a task of the server Sonomill was written on. The last version
# with that list:
OLD_LIST = "9043984213d70a1aca440a603808f8e6e03077e4:dashboard/panels/tasks.py"


def task_names(raw=None):
    """The names in "watch_tasks", or None when the file has no such list."""
    from sonomill.settings import storage
    rows = (storage._read(sonopaths.CONFIG_FILE) if raw is None else raw).get("watch_tasks")
    if not isinstance(rows, list):
        return None
    names = [str(x).strip() for x in rows if isinstance(x, str)]
    return list(dict.fromkeys(n for n in names if 0 < len(n) <= 100 and not any(ord(c) < 32 for c in n)))[:MOST]


def left_out(names, run=subprocess.run):
    """The tasks the old list had and `names` doesn't, read from this install's git history. [] without git or that version."""
    try:
        r = run(["git", "show", OLD_LIST], cwd=str(sonopaths.NAV), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        tree = ast.parse(r.stdout if r.returncode == 0 else "")
        old = next((ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "NAMES"), [])
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError):
        return []
    return [n for n in old if n not in names]


def keep_tasks(names):
    """Start "watch_tasks" with these names, so an update doesn't stop watching them. Never touches a list that is there, or a file
    that is empty or can't be read just now. True when they were written."""
    from sonomill.settings import storage

    def put(raw):
        if names and raw and "watch_tasks" not in raw:
            raw["watch_tasks"] = list(names)
    return storage._write(sonopaths.CONFIG_FILE, put, "watch")
