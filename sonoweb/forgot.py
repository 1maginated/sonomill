"""Forgot password on the listener page (13 Dec 2026, roadmap item 27; design in docs/designs/review-2026-12.md section 4).

This page never holds Navidrome admin rights. It only carries the request to the dashboard (dashboard/pwreset.py) over the
local channel: 127.0.0.1, the dashboard port, X-Sonomill-Internal: <the proxy token>. The device secret lives in this
browser's HttpOnly cookie and is sent on to the dashboard, which keeps only its hash. Nothing here is logged except that a
request was made (never the username's existence, the secret or a password).
"""
import http.client
import ipaddress
import json
import re

from sonoweb import settings as S

COOKIE = "sonomill_reset"
MAX_AGE = 7 * 86400            # the request's own lifetime; the dashboard decides what is still valid


class Unavailable(Exception):
    pass


def call(op, body, port=None, timeout=25):
    """POST /internal/pwreset/<op> to the dashboard. -> (status, dict). Raises Unavailable when it isn't running."""
    from sonoweb import adminproxy
    port = int(port or S.admin()["dashboard_port"])
    data = json.dumps(body).encode("utf-8")
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        con.request("POST", "/internal/pwreset/" + op, body=data,
                    headers={"Host": "127.0.0.1:%d" % port, "Content-Type": "application/json",
                             "X-Sonomill-Internal": adminproxy.token()})
        r = con.getresponse()
        raw = r.read()
    except OSError:
        raise Unavailable()
    finally:
        con.close()
    try:
        d = json.loads(raw or b"{}")
    except ValueError:
        d = {}
    return r.status, d if isinstance(d, dict) else {}


def device(ua):
    """A short, human description of the browser for the admin's card: "Firefox on Windows". Never the whole string."""
    ua = ua or ""
    browser = next((n for p, n in ((r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"Firefox/", "Firefox"),
                                   (r"Chrome/|CriOS/", "Chrome"), (r"Safari/", "Safari")) if re.search(p, ua)), "a browser")
    system = next((n for p, n in ((r"iPhone|iPad|iOS", "iPhone or iPad"), (r"Android", "Android"), (r"Windows", "Windows"),
                                  (r"Mac OS X|Macintosh", "a Mac"), (r"CrOS", "a Chromebook"), (r"Linux", "Linux"))
                   if re.search(p, ua)), "")
    return browser + (" on " + system if system else "")


def net_kind(ip, headers):
    """tailnet, home or internet, for the admin's card. Tailscale Serve's own headers first (it deletes client copies)."""
    if headers.get("Tailscale-Funnel-Request"):
        return "internet"
    if headers.get("Tailscale-User-Login"):
        return "tailnet"
    try:
        a = ipaddress.ip_address(str(ip).split("%", 1)[0])
    except ValueError:
        return ""
    if a.version == 4 and a in ipaddress.ip_network("100.64.0.0/10"):
        return "tailnet"
    if a.is_private or a.is_loopback:
        return "home"
    return "internet"


def cookie(secret, secure, max_age=MAX_AGE):
    return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict%s" % (COOKIE, secret, max_age, "; Secure" if secure else "")


def clear_cookie(secure):
    return cookie("", secure, 0)
