r"""bridge.py - put the Sonomill Bridge plugin into Navidrome and connect it (roadmap 51 step 2, 21 Dec 2026). Standard library.

The Bridge (navidrome-plugin/, built file navidrome-plugin/dist/sonomill.ndp) sends every player's plays, pauses and skips
to Sonomill's receiver on /plugin and lets Sonomill answer Navidrome's similar-songs requests on /similar. Before this, an
admin copied the file by hand and typed two addresses and a token into Navidrome's Settings > Plugins. Now one Connect does
the same, through Navidrome's own admin interface, with no restart of Navidrome:

  1. copy sonomill.ndp into <Navidrome data folder>/plugins, unless the same file (same SHA-256) is already there
  2. POST /api/plugin/rescan, so Navidrome finds it                      (checked against Navidrome 0.65.0, 21 Dec 2026)
  3. PUT /api/plugin/sonomill {"config": "<JSON text>", "allUsers": true}  event_url, similar_url and auth_token are set;
     any other setting the admin already chose (skip threshold, timeout, ...) is kept. allUsers is only set when no
     listener is ticked at all, so an admin's own choice of listeners stays.
  4. PUT /api/plugin/sonomill {"enabled": true}

Navidrome 0.64 or newer is needed, with plugins on (ND_PLUGINS_ENABLED, on by default). Older versions, and plugins
switched off, answer /api/plugin with 404; /rest/ping's serverVersion tells the two apart.

Docker mounts Navidrome's data folder read-only into Sonomill, so there step 1 is the admin's (the page says how) and steps
2 to 4 still run. The receiver's address: SONO_RECEIVER_URL (Docker: http://receiver:8766), else the address the running
receiver says it listens on, else SONO_LISTEN_BIND, else config's tailscale_ip. The token is the receiver's own plugin
token (listen-receiver-plugin.token); it goes only to Navidrome.

    status(api=None)        -> {"state", "title", "sentence", ...}   reads only
    connect(api=None, log)  -> (ok, message)                          copies, rescans, configures, switches on
    python -m sonomill.ops.bridge [status|connect]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import sonomill.tags  # noqa: F401  (puts the app folder, where sonopaths.py lives, on the import path)
from sonomill.core.durable import replace_retry

PLUGIN_ID = "sonomill"
FILE_NAME = "sonomill.ndp"
SHIPPED_REL = ("navidrome-plugin", "dist", FILE_NAME)
TOKEN_NAME = "listen-receiver-plugin.token"
STATUS_REL = ("digest", "listen-receiver-status.json")
RECEIVER_PORT = 8766
MIN_VERSION = (0, 64)
OURS = ("event_url", "similar_url", "auth_token")
AGENTS = "sonomill,deezer,lastfm,listenbrainz"        # docker-compose.yml sets the same (SONO_ND_AGENTS)
AGENTS_LINE = 'Agents = "%s"' % AGENTS
INSTANT_MIX_REL = ("digest", "instant-mix.json")       # written by listen_receiver.py
FRESH_S = 30 * 86400
RECREATE = "docker compose up -d --no-deps navidrome"  # a restart keeps the old environment


def _paths():
    import sonopaths
    return sonopaths


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def shipped_file(nav) -> Path | None:
    p = Path(nav).joinpath(*SHIPPED_REL)
    return p if p.is_file() else None


def plugins_folder(nd_data) -> Path:
    return Path(nd_data) / "plugins"


def in_docker() -> bool:
    return bool(os.path.exists("/.dockerenv") or os.environ.get("SONO_IN_DOCKER"))


def split_bind(bind):
    """The receiver's status "bind" ("100.64.0.19:8766", "[::1]:8766", or an address alone) -> (host, port or None).
    21 Dec 2026 testing (finding D): the receiver writes host:port, and Connect used to wrap the whole thing in brackets
    and add the port again (http://[100.64.0.19:8766]:8766)."""
    import ipaddress
    b = str(bind or "").strip()
    if not b:
        return "", None
    if b.startswith("["):                                   # [v6]:port or [v6]
        host, _, rest = b[1:].partition("]")
        port = rest[1:] if rest.startswith(":") else ""
        return host, int(port) if port.isdigit() else None
    try:
        ipaddress.ip_address(b)                             # a bare address, v4 or v6, no port
        return b, None
    except ValueError:
        pass
    host, sep, port = b.rpartition(":")
    if sep and port.isdigit():
        return host, int(port)
    return b, None                                          # a host name without a port


def receiver_base(nav, env=None, tailscale_ip="127.0.0.1") -> str:
    """http://host:port the plugin should post to (no trailing slash)."""
    env = os.environ if env is None else env
    if env.get("SONO_RECEIVER_URL"):
        return env["SONO_RECEIVER_URL"].rstrip("/")
    host, port = "", None
    try:
        st = json.loads(Path(nav).joinpath(*STATUS_REL).read_text(encoding="utf-8"))
        host, port = split_bind(st.get("bind"))
    except (OSError, ValueError, AttributeError):
        pass
    if not host:
        host, port = split_bind(env.get("SONO_LISTEN_BIND") or tailscale_ip or "127.0.0.1")
    if host in ("0.0.0.0", "::", ""):
        host = "127.0.0.1"                      # listening everywhere: Navidrome on the same computer reaches it here
    if ":" in host:
        host = "[%s]" % host
    return "http://%s:%d" % (host, port or RECEIVER_PORT)


def plugin_token(nav, create=True) -> str:
    """The receiver's plugin token, made the same way the receiver makes it when it is missing."""
    p = Path(nav) / TOKEN_NAME
    if not p.exists():
        if not create:
            return ""
        p.write_text(secrets.token_hex(16), encoding="ascii")
    return p.read_text(encoding="ascii").strip()


def wanted(nav, token, env=None, tailscale_ip="127.0.0.1") -> dict:
    base = receiver_base(nav, env, tailscale_ip)
    return {"event_url": base + "/plugin", "similar_url": base + "/similar", "auth_token": token}


def _version(text):
    m = re.match(r"\s*(\d+)\.(\d+)", str(text or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def navidrome_version(url, timeout=10) -> str:
    """serverVersion from /rest/ping, which answers without a login ("" when Navidrome can't be reached)."""
    q = urllib.parse.urlencode({"v": "1.16.1", "c": "sonomill", "f": "json"})
    try:
        with urllib.request.urlopen("%s/rest/ping?%s" % (url.rstrip("/"), q), timeout=timeout) as r:
            return str(json.loads(r.read()).get("subsonic-response", {}).get("serverVersion") or "")
    except Exception:
        return ""


def _record(api):
    """Navidrome's record for the plugin, None when Navidrome doesn't list it. Raises LookupError on 404 (no plugins)."""
    try:
        items = api.plugins()
    except RuntimeError as e:
        if str(e).endswith("HTTP 404"):
            raise LookupError("no plugins") from None
        raise
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and it.get("id") == PLUGIN_ID:
            return it
    return None


def _rescan(api):
    try:
        return api.rescan_plugins()
    except RuntimeError as e:
        if str(e).endswith("HTTP 404"):
            raise LookupError("no plugins") from None
        raise


def _config_of(rec) -> dict:
    raw = (rec or {}).get("config") or ""
    try:
        d = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except (ValueError, TypeError):
        d = {}
    return d if isinstance(d, dict) else {}


def _connect_api():
    from sonomill.accounts import navidrome as nd_admin
    return nd_admin.connect(_paths().NAVIDROME_URL)


def _events_on():
    try:
        return bool(_paths().player_switch("plugin_events"))
    except Exception:
        return True


def has_sound_data() -> bool:
    """Are there sound vectors (sonomill/audio/embed_songs.py)? Nothing on a new install makes them yet, and Sonomill's similar songs
    need them. Without them the receiver answers nothing and Navidrome asks its next source."""
    try:
        cache = Path(_paths().AI) / "embed-cache"
        return any((cache / f).is_file() for f in ("full-clap_general.npz", "full-mert95m.npz"))
    except Exception:
        return True


def instant_mix(nav, docker, now=None, sound=None) -> dict:
    """Does Sonomill really answer Instant Mix? {"works", "sentence", "how": [step, ...], "code"}. Navidrome only asks when
    "sonomill" is in its agents, and it says nothing when it isn't, so this goes by the last time it asked."""
    now = time.time() if now is None else now
    try:
        d = json.loads(Path(nav).joinpath(*INSTANT_MIX_REL).read_text(encoding="utf-8"))
        asked, answered = float(d.get("asked") or 0), float(d.get("answered") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        asked = answered = 0.0
    if answered and now - answered <= FRESH_S:
        return {"works": True, "how": "", "code": "",
                "sentence": "Instant Mix uses Sonomill's picks. Navidrome last got some %s." % _ago(now - answered)}
    if not (has_sound_data() if sound is None else sound):
        return {"works": False, "how": "", "code": "",
                "sentence": "Instant Mix uses Navidrome's other sources here. Sonomill's own picks need sound data of your songs, and a new "
                            "install can't make that yet."}
    if asked and now - asked <= FRESH_S:
        return {"works": False, "how": "", "code": "",
                "sentence": "Navidrome asks Sonomill for Instant Mix songs (last %s), but Sonomill had none to give. It can "
                            "only answer for songs whose sound it has analysed." % _ago(now - asked)}
    sentence = "Navidrome hasn't asked Sonomill for Instant Mix songs%s. Start an Instant Mix in your player, then look here again." % (
        " in the last month" if asked else " yet")
    if docker:
        return {"works": False, "sentence": sentence, "code": RECREATE,
                "how": "If this doesn't change, Navidrome's container was made before Sonomill was one of its sources. Make it again from "
                       "the folder that holds docker-compose.yml; your music and accounts stay. If .env has SONO_ND_AGENTS, sonomill "
                       "has to be first in it. A Navidrome with a compose file of its own needs ND_AGENTS=%s there." % AGENTS}
    return {"works": False, "sentence": sentence, "code": AGENTS_LINE,
            "how": "If this doesn't change, put the line below in navidrome.toml and restart Navidrome. If only Navidrome runs in Docker, with "
                   "Sonomill's docker-compose.yml, run  %s  in its folder instead. With a compose file of your own, first add "
                   "ND_AGENTS=%s to it." % (RECREATE, AGENTS)}


def _ago(s) -> str:
    for n, word in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if s >= n:
            return "%d %s%s ago" % (s // n, word, "" if s // n == 1 else "s")
    return "just now"


def status(api=None, nav=None, nd_data=None, env=None, version=None) -> dict:
    """What the Bridge looks like right now. Reads only (the token file is not made here)."""
    sp = _paths()
    nav = Path(nav or sp.NAV)
    nd_data = Path(nd_data or sp.ND_DATA)
    docker = in_docker() if env is None else bool(env.get("SONO_IN_DOCKER"))
    ship = shipped_file(nav)
    out = {"state": "unknown", "docker": docker, "shipped": bool(ship), "copied": False, "listed": False, "enabled": False,
           "connected": False, "all_users": False, "events_on": _events_on(), "plugins_folder": str(plugins_folder(nd_data)),
           "instant_mix": instant_mix(nav, docker), "version": "", "event_url": "", "similar_url": ""}
    want = wanted(nav, plugin_token(nav, create=False), env, getattr(sp, "TAILSCALE_IP", "127.0.0.1"))
    out["event_url"], out["similar_url"] = want["event_url"], want["similar_url"]
    ship_sha = sha256(ship) if ship else ""
    dest = plugins_folder(nd_data) / FILE_NAME
    try:
        out["copied"] = bool(ship_sha) and dest.is_file() and sha256(dest) == ship_sha
    except OSError:
        out["copied"] = False

    def done(state, title, sentence):
        out.update(state=state, title=title, sentence=sentence)
        return out

    if not ship:
        return done("missing", "Not in this install",
                    "This Sonomill has no built plugin (navidrome-plugin/dist/sonomill.ndp), so there is nothing to put "
                    "into Navidrome. An update brings it back.")
    if api is None:
        try:
            api = _connect_api()
        except Exception:
            return done("no_login", "Can't sign in to Navidrome",
                        "Sonomill needs its Navidrome admin login to set up the plugin. Finish \"This is me\" in Get "
                        "started first.")
    try:
        rec = _record(api)
    except LookupError:
        ver = version if version is not None else navidrome_version(sp.NAVIDROME_URL)
        out["version"] = ver
        v = _version(ver)
        if v and v < MIN_VERSION:
            return done("too_old", "Navidrome %s is too old" % ver.split()[0],
                        "The plugin needs Navidrome 0.64 or newer. Update Navidrome, then come back here.")
        return done("plugins_off", "Plugins are off in Navidrome",
                    "Navidrome has plugins switched off. Turn them back on (Plugins.Enabled = true in navidrome.toml, or "
                    "ND_PLUGINS_ENABLED=true for Docker), restart Navidrome, then come back here.")
    except Exception as e:
        return done("unreachable", "Can't reach Navidrome", "Navidrome didn't answer (%s). Try again in a minute." %
                    type(e).__name__)
    cfg = _config_of(rec)
    out["listed"] = bool(rec)
    if rec:
        out["copied"] = out["copied"] or (str(rec.get("sha256") or "") == ship_sha)
        out["enabled"] = bool(rec.get("enabled"))
        out["all_users"] = bool(rec.get("allUsers"))
        out["connected"] = all(cfg.get(k) == want[k] for k in OURS) and bool(want["auth_token"])
        out["outdated"] = bool(rec.get("sha256")) and str(rec.get("sha256")) != ship_sha
    if not rec:
        if docker:
            return done("needs_copy", "Not in Navidrome yet",
                        "Copy sonomill.ndp from navidrome-plugin/dist in Sonomill's home folder into the plugins folder "
                        "of Navidrome's data folder (SONO_ND_DATA in .env), then press Connect.")
        return done("off", "Not in Navidrome yet",
                    "Connect puts the plugin into Navidrome and points it at Sonomill. Then every player's plays and "
                    "skips reach Sonomill, and Instant Mix can use Sonomill's picks.")
    if out.get("outdated"):
        return done("outdated", "A newer plugin is ready",
                    "Navidrome runs an older copy of the plugin. Update plugin replaces it with the one that came with this "
                    "Sonomill, and points it at Sonomill.")
    if not out["connected"] or not out["enabled"]:
        return done("needs_setup", "In Navidrome, not connected yet",
                    "Navidrome has the plugin but it isn't switched on or doesn't point at Sonomill yet. Connect sets it "
                    "up.")
    if not out["events_on"]:
        return done("events_off", "Connected, but Sonomill ignores it",
                    "The plugin is on, but the Navidrome plugin switch in Server config > players is off, so the receiver "
                    "turns its plays away.")
    return done("on", "Connected",
                "Every player's plays and skips reach Sonomill, and Song Path and sonic matches use Sonomill's picks.")


def connect(api=None, nav=None, nd_data=None, env=None, log=print) -> tuple[bool, str]:
    """Copy, rescan, configure and switch on. Returns (ok, message for the admin)."""
    sp = _paths()
    nav = Path(nav or sp.NAV)
    nd_data = Path(nd_data or sp.ND_DATA)
    ship = shipped_file(nav)
    if not ship:
        return False, "This Sonomill has no built plugin to put into Navidrome."
    if api is None:
        try:
            api = _connect_api()
        except Exception:
            return False, "Sonomill can't sign in to Navidrome as an admin yet."
    dest = plugins_folder(nd_data) / FILE_NAME
    copied = False
    try:
        if not (dest.is_file() and sha256(dest) == sha256(ship)):
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(FILE_NAME + ".tmp")
            shutil.copyfile(ship, tmp)
            replace_retry(tmp, dest)
            copied = True
            log("bridge: copied %s into Navidrome's plugins folder" % FILE_NAME)
    except OSError as e:
        log("bridge: could not copy the plugin (%s)" % type(e).__name__)   # Docker: read-only; the admin copies it
    try:
        if copied or _record(api) is None:
            _rescan(api)
        rec = _record(api)
    except LookupError:
        return False, "Navidrome has plugins switched off, or is older than 0.64."
    except Exception as e:
        return False, "Navidrome didn't answer (%s)." % type(e).__name__
    if not rec:
        if not dest.is_file():
            return False, ("Sonomill can't write to Navidrome's plugins folder. Copy sonomill.ndp from navidrome-plugin/dist "
                           "into %s yourself, then press Connect again." % plugins_folder(nd_data))
        return False, ("Navidrome didn't find the plugin. If you set your own plugins folder in Navidrome, copy "
                       "sonomill.ndp there, then press Connect again.")
    cfg = _config_of(rec)
    want = wanted(nav, plugin_token(nav), env, getattr(sp, "TAILSCALE_IP", "127.0.0.1"))
    if (rec.get("enabled") and all(cfg.get(k) == want[k] for k in OURS)
            and (rec.get("allUsers") or rec.get("users")) and str(rec.get("sha256") or "") == sha256(ship)):
        return True, "Already connected. Nothing changed."      # a settings change makes Navidrome reload the plugin
    cfg.update(want)
    body = {"config": json.dumps(cfg, separators=(",", ":"))}
    if not rec.get("allUsers") and not rec.get("users"):
        body["allUsers"] = True               # nobody ticked: every listener's plays count; an admin's own pick stays
    try:
        api.update_plugin(PLUGIN_ID, body)
        if not rec.get("enabled"):
            api.update_plugin(PLUGIN_ID, {"enabled": True})
        after = _record(api) or {}
    except Exception as e:
        return False, "Navidrome refused the plugin settings (%s)." % (str(e) or type(e).__name__)
    if not after.get("enabled"):
        return False, "Navidrome has the plugin but didn't switch it on. Its log says why."
    log("bridge: connected (%s)" % ("all listeners" if after.get("allUsers") else "the listeners ticked in Navidrome"))
    return True, "Connected. Plays from every player now reach Sonomill."


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Put the Sonomill Bridge plugin into Navidrome and connect it.")
    ap.add_argument("action", nargs="?", default="status", choices=["status", "connect"])
    a = ap.parse_args(argv)
    if a.action == "status":
        s = status()
        print("%s: %s" % (s["title"], s["sentence"]))
        return 0 if s["state"] == "on" else 1
    ok, msg = connect()
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
