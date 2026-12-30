"""Settings > Connections (10 Dec 2026): how listeners reach this server, who may open the Admin tab, and the fast song path.

Every option is editable here, on the Admin tab too (owner rule, 9 Dec 2026), through sonomill/settings/exposure.py; the options
stay in the blocks the programs read (listener_web, admin_web, fast_path in config.json). Values an environment variable
sets (Docker: .env) are shown as locked with the variable's name. Guide: docs/EXPOSURE.md.
Actions: save {changes} (asks first; warns when the change can close the Admin tab for the person saving);
check_ip (this server's internet address, to compare with the router's, for the CGNAT question);
test_url (asks the public address from this server and says whether the sign-in page answers).
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import ipaddress
import os
import ssl
import sys
import urllib.error
import urllib.request

import admin_alert
from pathlib import Path

from sonomill.settings import exposure as X

ID = "exposure"
TITLE = "Connections"
ORDER = 15
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "connect", "main", "network"

CGNAT = ipaddress.ip_network("100.64.0.0/10")


def _docker():
    return Path("/.dockerenv").exists() or os.environ.get("SONO_HOME") == "/sonomill"


def _fields():
    out = []
    for key, spec in X.EDITABLE.items():
        f = {"key": key, "kind": spec["kind"], "label": spec["label"], "help": spec.get("help", ""),
             "default": spec["default"], "restart": bool(spec.get("restart"))}
        if "choices" in spec:
            f["choices"] = list(spec["choices"])
        if "range" in spec:
            f["min"], f["max"] = spec["range"]
        out.append(f)
    return out


def _fast(s):
    """Cheap facts about the fast song path (no network): its full checks are the listeners panel's."""
    v = {"enabled": s["fast_path.enabled"], "windows": sys.platform == "win32", "host": None, "caddy_found": False,
         "port": None, "redirect_on": False}
    try:
        from sonomill.ops import publicpath
        v["host"] = publicpath._host()
        v["caddy_found"] = (publicpath.CADDY / "Caddyfile").exists()
        v["port"] = publicpath.port()
        v["redirect_on"] = publicpath.FLAG.exists()
    except Exception as e:
        v["error"] = type(e).__name__
    v["set_up"] = bool(v["enabled"] and v["host"] and v["caddy_found"])
    return v


def get():
    s = X.load()
    setup = s["listener_web.setup"]
    fast = _fast(s)
    summary = {"": "Route not chosen yet", "local": "Only this computer", "lan": "Home network (LAN)",
               "tailscale": "Tailscale, your own devices", "funnel": "Tailscale Funnel, public link",
               "domain": "Your own domain"}[setup]
    if s["listener_web.public_url"]:
        summary += "; listeners use " + s["listener_web.public_url"]
    return {"status": "info" if setup else "idle", "summary": summary, "blocks": [], "alerts": [],
            "data": {"settings": s, "fields": _fields(), "locked": X.locked(), "docker": _docker(), "fast": fast,
                     "dash_port": _dash_port()}}


def _dash_port():
    """The port this dashboard runs on (server.py: DASH_PORT, else 4540), so the page names the real one."""
    try:
        return int(os.environ.get("DASH_PORT") or 4540)
    except ValueError:
        return 4540


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def _outside_ip():
    with urllib.request.urlopen("https://api.ipify.org", timeout=8) as r:
        return r.read(64).decode("ascii", "replace").strip()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _probe(url):
    """GET url once, no redirects followed. -> (answered, text)."""
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    req = urllib.request.Request(url, headers={"User-Agent": "Sonomill connection check"})
    try:
        with opener.open(req, timeout=8) as r:
            return True, "answered (HTTP %d)" % r.status
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            return True, "answered with a redirect (HTTP %d)" % e.code
        return False, "answered HTTP %d: the proxy or route reaches something, but not the listener page" % e.code
    except urllib.error.URLError as e:
        r = e.reason
        if isinstance(r, ssl.SSLCertVerificationError):
            return False, "the certificate is not valid for this name"
        return False, "did not answer (%s)" % (type(r).__name__ if not isinstance(r, str) else r)[:80]
    except Exception as e:
        return False, "did not answer (%s)" % type(e).__name__


def _port_words(new, cur):
    """What a new port for the listener page breaks. 29 Dec 2026: the router's outside port was typed there, and the public address
    answered with an error for an hour, because it still sent people to the old port."""
    from sonomill.ops import funnelstat
    at = funnelstat.page_port(cur["listener_web.base_path"])
    msg = ""
    if at and at != new:
        msg = (" Your public address sends people to port %d on this computer. After the restart the listener page stops opening for "
               "them, until you change that address to port %d too." % (at, new))
    elif not at and cur["listener_web.public_url"]:
        msg = " If a proxy or tunnel sends people to port %d, change it there too, or the page stops opening for them." % cur["listener_web.port"]
    if _fast(cur)["set_up"]:
        msg += " The port your router shows doesn't go here: it goes under Fast song path, in Outside port."
    return msg


def act(action, body, ctx):
    if not _allowed(ctx):
        return 403, {"error": "Connection settings can only be changed from the server, its tailnet or the listener page's Admin tab."}
    if action == "save":
        changes = body.get("changes")
        if not isinstance(changes, dict):
            return 400, {"error": "bad changes"}
        clean, errors = X.validate(changes)
        if errors:
            return 400, {"error": "; ".join(errors)}
        cur = X.load()
        diff = sorted(k for k, v in clean.items() if cur.get(k) != v)
        if not diff:
            return 200, {"ok": True, "message": "Nothing changed."}
        names = ", ".join(X.EDITABLE[k]["label"].lower() for k in diff)
        msg = "Save the connection settings (%s)?" % names
        if "admin_web.access" in diff and clean["admin_web.access"] != "any" and getattr(ctx, "proxied", False):
            msg += (" If you opened this page through a public address (Funnel or your own domain), the Admin tab closes for "
                    "you once this applies; open it again %s." %
                    ("over Tailscale" if clean["admin_web.access"] == "tailnet" else "on the server itself"))
        restart = X.needs_restart(diff)
        if restart:
            msg += " %s appl%s after Sonomill restarts." % (" and ".join(X.EDITABLE[k]["label"] for k in restart), "ies" if len(restart) == 1 else "y")
        if "listener_web.port" in diff and not body.get("confirmed"):
            msg += _port_words(clean["listener_web.port"], cur)
        ctx.need_confirm(body, msg)
        _s, errors = X.save({k: clean[k] for k in diff})
        if errors:
            return 400, {"error": "; ".join(errors)}
        ctx.log("connection settings: %s" % ", ".join(diff))
        guard = [k for k in diff if admin_alert.is_guard(k)]
        if guard:                      # roadmap 66 A1 (20 Dec 2026): the same alert as Settings > Server config sends
            admin_alert.notify(ctx, ", ".join(guard))
        return 200, {"ok": True, "restart": restart,
                     "message": "Saved. Restart Sonomill for the new address or port." if restart else "Saved. It applies within a minute."}
    if action == "check_ip":
        try:
            ip = _outside_ip()
            a = ipaddress.ip_address(ip)
        except Exception as e:
            return 200, {"ok": False, "message": "Could not ask for this server's internet address (%s)." % type(e).__name__}
        if a in CGNAT or a.is_private:
            text = ("This server's internet address is %s, a shared carrier address (CGNAT). Port forwarding cannot reach you: "
                    "use Tailscale or Tailscale Funnel." % ip)
        else:
            text = ("This server goes out to the internet as %s. Open your router's status page: if its WAN or internet "
                    "address is the same, you are not behind CGNAT and can forward ports (Your own domain). If it is "
                    "different, or starts with 100.64 to 100.127, your carrier shares one address among customers: use "
                    "Tailscale or Tailscale Funnel." % ip)
        return 200, {"ok": True, "ip": ip, "message": text}
    if action == "test_url":
        url = X.load()["listener_web.public_url"]
        if not url:
            return 200, {"ok": False, "message": "Set the public address first, then test it."}
        ok, text = _probe(url)
        hint = "" if ok else (" A test from this server can fail when the router does not loop traffic back to itself; try the "
                              "address on a phone with Wi-Fi off before changing anything.")
        return 200, {"ok": ok, "message": "%s %s.%s" % (url, text, hint)}
    return 400, {"error": "unknown action"}
