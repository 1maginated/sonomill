r"""sonomill/settings/exposure.py, was exposure_settings.py - how people reach this server, editable in the Admin dashboard (10 Dec 2026).

One place for every option that decides how listeners connect and who may open the Admin tab, so an installer never has
to edit config.json by hand for it (owner rule, 9 Dec 2026: every config option is editable in the Admin dashboard).
Settings > Connections (dashboard/panels/exposure.py, pages/exposuresettings.js) reads and writes it through load() and save().

The options live where the programs already read them, so nothing else changes:
  listener_web  setup, public_url, base_path, host, port, trusted_proxies, blocked_logins, session_hours, keep_days,
                two_step_days, login_fails_per_10min, direct_page      (sonoweb/settings.py)
  admin_web     access, allow_ranges, require_two_step                             (sonoweb/settings.py)
  fast_path     enabled, host, caddy_dir, local_port                   (publicpath.py)
Keys are spelled "block.key". An environment variable (Docker: .env) wins over the file: SONO_WEB_<KEY>, SONO_ADMIN_<KEY>,
SONO_FAST_<KEY>; such a key is shown as locked, with the variable's name, and save() refuses it.
Only keys this module knows are written; every other key in those blocks is kept. Standard library only.

    python -m sonomill.settings.exposure      print the settings in force
"""
import ipaddress
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import sonomill.settings  # noqa: F401,E402  (puts the app folder on the import path)
from sonomill.core.config_lock import lock_config  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

ENV_PREFIX = {"listener_web": "SONO_WEB_", "admin_web": "SONO_ADMIN_", "fast_path": "SONO_FAST_"}
SETUPS = ("", "local", "lan", "tailscale", "funnel", "domain")
PROXY_WORDS = ("none", "loopback", "local", "private")

# "block.key" -> how the dashboard shows and checks it. "restart": the listener page reads it only when it starts.
EDITABLE = {
    "listener_web.setup": {"kind": "choice", "choices": SETUPS, "default": "", "label": "How people reach this server",
                           "help": "Only changes the guidance and checks on this page; the settings below do the work."},
    "listener_web.public_url": {"kind": "url", "default": "", "label": "Public address",
                                "help": "The listener page address people are given, e.g. https://music.example.com/sonomill/. "
                                        "Empty = not published yet."},
    "listener_web.base_path": {"kind": "path", "default": "/sonomill", "label": "Path of the listener page",
                               "help": "/sonomill when it shares a host name with Navidrome; / when it has its own."},
    "listener_web.host": {"kind": "bind", "default": "127.0.0.1", "label": "Listen on", "restart": True,
                          "help": "127.0.0.1 = only this computer (Tailscale and a reverse proxy on this computer still work). "
                                  "0.0.0.0 = every network, for LAN only setups."},
    "listener_web.port": {"kind": "int", "range": (1024, 65535), "default": 4541, "label": "The listener page's own port", "restart": True,
                          "help": "The port the page uses on this computer, not one your router shows."},
    "listener_web.trusted_proxies": {"kind": "proxies", "default": ["loopback"], "label": "Trusted proxies",
                                     "help": "Proxies whose X-Forwarded-For is believed: loopback, local, private, none, "
                                             "or addresses and ranges."},
    "listener_web.blocked_logins": {"kind": "names", "default": [], "label": "Logins that may never sign in here",
                                    "help": "Navidrome usernames. The scripts' service account is always refused."},
    "listener_web.session_hours": {"kind": "int", "range": (1, 720), "default": 72, "label": "Stay signed in for (hours)"},
    "listener_web.keep_days": {"kind": "int", "range": (0, 90), "default": 30, "label": "Keep a device signed in while it's used every (days)",
                               "help": "For people who tick \"Keep me signed in on this device\". It ends when the device wasn't used for this long, "
                                       "and after 180 days at the latest. The Admin tab still asks for the password. 0 = nobody can tick it."},
    "listener_web.two_step_days": {"kind": "int", "range": (0, 365), "default": 30, "label": "Remember where a two-step code worked for (days)",
                                   "help": "People with two-step sign-in type a code only when both their browser and their network are new. "
                                           "0 = a code at every sign-in."},
    "listener_web.login_fails_per_10min": {"kind": "int", "range": (3, 100), "default": 8,
                                           "label": "Wrong passwords allowed per address in 10 minutes"},
    "listener_web.player": {"kind": "bool", "default": False, "label": "Play music on the listener page",
                            "help": "Sonomill's own player, still being tried out. On: each listener can switch it on for themselves under You. "
                                    "Songs are sent as they are, through this page."},
    "listener_web.direct_page": {"kind": "bool", "default": True, "label": "Move visitors to the fast song path when it is up",
                                 "help": "Only for Tailscale Funnel addresses with the fast song path set up."},
    "admin_web.access": {"kind": "choice", "choices": ("any", "tailnet", "local"), "default": "any",
                         "label": "Who can open the Admin tab"},
    "admin_web.allow_ranges": {"kind": "ranges", "default": [], "label": "Always allowed addresses",
                               "help": "Addresses or ranges that may always open the Admin tab, e.g. 192.168.1.0/24."},
    "admin_web.require_two_step": {"kind": "bool", "default": False, "label": "Two-step sign-in for admins",
                                   "help": "On: the Admin tab opens only for admins who have two-step sign-in on "
                                           "(Settings > Sign-in and security)."},
    "fast_path.enabled": {"kind": "bool", "default": True, "label": "Fast song path",
                          "help": "Off: songs always go through the listener address (Funnel), and the redirect is removed "
                                  "within a minute."},
    "fast_path.host": {"kind": "dns", "default": "", "label": "Public host name",
                       "help": "The dynamic DNS name that points at this server, e.g. myname.duckdns.org. "
                               "Empty = read duckdns.domain in the Caddy folder."},
    "fast_path.caddy_dir": {"kind": "dir", "default": "", "label": "Caddy folder",
                            "help": "Where Caddy, its Caddyfile and certificates live. Empty = C:\\caddy."},
    "fast_path.local_port": {"kind": "int", "range": (1024, 65535), "default": 8443, "label": "Caddy's port on this computer",
                             "help": "The internal port the router's port mapping points at."},
}
DEFAULTS = {k: v["default"] for k, v in EDITABLE.items()}
_DNS = re.compile(r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$")
_NAME = re.compile(r"^[^\s,]{1,64}$")
_PATH = re.compile(r"[A-Za-z0-9._~-]+(/[A-Za-z0-9._~-]+)*")


def _config_path(path=None):
    if path:
        return Path(path)
    import sonopaths
    return Path(sonopaths.CONFIG_FILE)


def _read(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def env_name(key):
    block, name = key.split(".", 1)
    return ENV_PREFIX[block] + name.upper()


def locked():
    """{key: env var name} for the keys an environment variable sets (they win over the file)."""
    out = {}
    for k in EDITABLE:
        v = os.environ.get(env_name(k))
        if v is not None and v.strip() != "":
            out[k] = env_name(k)
    return out


def _list(value):
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = re.split(r"[,\n]", value)
    else:
        return None
    return [str(x).strip() for x in items if str(x).strip()]


def _network(s):
    try:
        return ipaddress.ip_network(s, strict=False)
    except ValueError:
        return None


def _check(key, value):
    """-> (ok, cleaned value or error text)."""
    spec = EDITABLE.get(key)
    if spec is None:
        return False, "%s is not a connection setting" % key
    kind, label = spec["kind"], spec["label"]
    if kind == "bool":
        if isinstance(value, bool):
            return True, value
        s = str(value).strip().lower()
        if s in ("1", "true", "on", "yes", "0", "false", "off", "no"):
            return True, s in ("1", "true", "on", "yes")
        return False, "%s must be on or off" % label
    if kind == "choice":
        v = "" if value is None else str(value).strip()
        if v in spec["choices"]:
            return True, v
        return False, "%s must be one of %s" % (label, ", ".join(c or "(not chosen)" for c in spec["choices"]))
    if kind == "int":
        if isinstance(value, bool):
            return False, "%s must be a whole number" % label
        try:
            x = float(value)
        except (TypeError, ValueError):
            return False, "%s must be a whole number" % label
        lo, hi = spec["range"]
        if x != int(x) or not lo <= x <= hi:
            return False, "%s must be a whole number from %d to %d" % (label, lo, hi)
        return True, int(x)
    if kind in ("proxies", "ranges", "names"):
        items = _list(value)
        if items is None or len(items) > 50:
            return False, "%s must be a list of at most 50 entries" % label
        for it in items:
            if kind == "names" and not _NAME.match(it):
                return False, "%s: %r is not a username" % (label, it[:40])
            if kind == "proxies" and it.lower() not in PROXY_WORDS and _network(it) is None:
                return False, "%s: %r is not loopback, local, private, none, an address or a range" % (label, it[:40])
            if kind == "ranges" and _network(it) is None:
                return False, "%s: %r is not an address or a range like 192.168.1.0/24" % (label, it[:40])
        if kind == "proxies":
            items = [it.lower() if it.lower() in PROXY_WORDS else it for it in items]
            if "none" in items and len(items) > 1:
                return False, "%s: none cannot be mixed with other entries" % label
        if kind == "ranges":
            wide = [it for it in items if _network(it).num_addresses >= 2 ** 24 and not _network(it).is_private]
            if wide:
                return False, "%s: %s would let much of the internet in; use your LAN or tailnet range" % (label, wide[0])
        return True, items
    s = "" if value is None else str(value).strip()
    if len(s) > 300 or "\n" in s or "\r" in s:
        return False, "%s is too long" % label
    if kind == "url":
        if not s:
            return True, ""
        try:
            u = urlsplit(s)
            u.port                                   # raises on a bad port
        except ValueError:
            return False, "%s is not a web address" % label
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query or u.fragment:
            return False, "%s must be a plain http:// or https:// address, e.g. https://music.example.com/sonomill/" % label
        return True, s
    if kind == "path":
        p = s.strip("/")
        if not p:
            return True, "/"
        if not _PATH.fullmatch(p) or any(x in (".", "..") for x in p.split("/")):
            return False, "%s must be a plain path like /sonomill (letters, digits, - _ . ~)" % label
        return True, "/" + p
    if kind == "bind":
        if s == "localhost":
            return True, "127.0.0.1"
        try:
            ipaddress.ip_address(s)
        except ValueError:
            return False, "%s must be an IP address such as 127.0.0.1, 0.0.0.0 or this computer's LAN address" % label
        return True, s
    if kind == "dns":
        if not s:
            return True, ""
        if not _DNS.match(s):
            return False, "%s must be a host name like myname.duckdns.org (no https://, no port)" % label
        return True, s.lower()
    if kind == "dir":
        if s and (any(c in s for c in '<>"|?*') or ".." in Path(s).parts):
            return False, "%s is not a folder path" % label
        return True, s
    return False, "%s has an unknown type" % label


def validate(changes):
    """-> (clean {key: value} of the good changes, [error texts for the rest])."""
    clean, errors = {}, []
    lock = locked()
    for k, v in (changes or {}).items():
        if k in lock:
            errors.append("%s is set by %s in the environment (Docker: .env); change it there" % (EDITABLE[k]["label"], lock[k]))
            continue
        ok, out = _check(k, v)
        if ok:
            clean[k] = out
        else:
            errors.append(out)
    return clean, errors


def load(path=None):
    """The settings in force: defaults, overlaid by the stored blocks and then the environment (bad values ignored)."""
    raw = _read(_config_path(path))
    out = dict(DEFAULTS)
    for k in EDITABLE:
        block, name = k.split(".", 1)
        blk = raw.get(block) if isinstance(raw.get(block), dict) else {}
        env = os.environ.get(env_name(k))
        for v in (blk.get(name), env if env is not None and env.strip() else None):   # an empty env var never overrides
            if v is None:
                continue
            ok, val = _check(k, v)
            if ok:
                out[k] = val
            elif k == "admin_web.access":
                out[k] = "local"                     # a typo fails closed, as in sonoweb/settings.py
    return out


def save(changes, path=None):
    """Store admin changes in their blocks (timestamped backup, atomic replace). Nothing is written when any change is bad.
    -> (settings in force, [errors])."""
    path = _config_path(path)
    clean, errors = validate(changes)
    if errors:
        return load(path), errors
    if not clean:
        return load(path), []
    with lock_config(path):
        raw = _read(path)
        for k, v in clean.items():
            block, name = k.split(".", 1)
            blk = raw.get(block) if isinstance(raw.get(block), dict) else {}
            blk = dict(blk)
            blk[name] = v
            raw[block] = blk
        if path.exists():
            bak = path.with_name(path.name + ".bak-connections-" + time.strftime("%Y%m%d-%H%M%S"))
            bak.write_bytes(path.read_bytes())
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, path)
    try:
        from sonoweb import settings as _sw         # the listener page in this process (tests) sees the change at once
        _sw.reset()
    except Exception:
        pass
    return load(path), []


def page_address(path=None):
    """What the dashboard needs to link to the listener page (22 Dec 2026, roadmap 65b): is it on, where it
    listens, and its public address, if any. The dashboard's ui/previewlink.js makes the link from where it is open."""
    s = load(path)
    from sonoweb import settings as S
    return {"enabled": bool(S.web()["enabled"]), "host": s["listener_web.host"], "port": s["listener_web.port"],
            "public_url": s["listener_web.public_url"], "player": bool(S.web().get("player"))}


def needs_restart(keys):
    return sorted(k for k in keys if EDITABLE.get(k, {}).get("restart"))


if __name__ == "__main__":
    for k, v in load().items():
        print("%-40s %s%s" % (k, json.dumps(v), "   (from %s)" % locked()[k] if k in locked() else ""))
