r"""funnelstat.py - is the public Navidrome link as it should be? (handoff 21 Nov 2026, item 2; read-only)

Tailscale Funnel publishes https://<this PC>.ts.net/ -> http://127.0.0.1:4533 (Navidrome) and nothing else
(docs/MULTI_USER_RUNBOOK.md A-bis). Since 24 Nov 2026 it points at the Caddy front site 127.0.0.1:4534 instead (MU-08: songs
redirected to the fast direct path, publicpath.py); then the Caddy service must run or listeners are offline. Used by feedhealth.py, morning-check.py, boot-check.ps1 and server-return.ps1.

  status()        {"on", "url", "target", "extra", "error", "listen"}   extra = anything else Funnel publishes (should be
                  empty); listen = the public listen-receiver URL if the owner published it under /listen (else None)
  failed_logins() {"web", "api", "lockouts", "since_h", "error"} counted in `docker logs navidrome` (info level)
  bind_ok()       True when Navidrome answers on 127.0.0.1:4533, the address Funnel forwards to

Behind Funnel every request reaches Navidrome from the same address (the Docker gateway), so Navidrome's login
limiter (5 tries per 20 s) is shared: a stranger guessing passwords can block the web login page for everyone for
about 20 s at a time, and the player login of the one account they target. Players already signed in keep working.
Verified on a throwaway 0.64.2 container on 21 Nov 2026; see docs/PUBLIC_ACCESS_SAFETY.md.

Prints counts only, never usernames, addresses or headers.
  python -m sonomill.ops.funnelstat
"""
import json
import re
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlsplit

ND_TARGET = "http://127.0.0.1:4533"
# 24 Nov 2026 (MU-08 stable address): Funnel may point at the Caddy front site instead, which serves Navidrome and sends
# songs to the direct path (C:\caddy\Caddyfile, http://:4534). Both count as "only Navidrome".
FRONT_TARGET = "http://127.0.0.1:4534"
NO_WIN = 0x08000000 if sys.platform == "win32" else 0


def _exe(rel, bare):
    """24 Nov 2026 (security review finding 9): start tools by full path. A bare name is looked up in the caller's current
    folder first (the dashboard imports this module), so a planted docker.exe there would run as the owner."""
    import os
    p = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), rel)
    return p if os.path.isfile(p) else bare


TAILSCALE = _exe(r"Tailscale\tailscale.exe", "tailscale")
DOCKER = _exe(r"Docker\Docker\resources\bin\docker.exe", "docker")
_WEB = re.compile(r'msg="Unsuccessful login"')
_API = re.compile(r'msg="API: Invalid login"')
_LOCK = re.compile(r'msg="API: Too many failed login attempts"|httpStatus=429')


LISTEN_PATH = "/listen"
try:
    from sonopaths import TAILSCALE_IP as _TS
except Exception:
    _TS = "127.0.0.1"
LISTEN_TARGETS = {"http://127.0.0.1:8766", "http://%s:8766" % _TS}


PAGE_PATH = "/sonomill"


def _page_target(tgt):
    """True when a Funnel target is the listener page (sonoweb) on this PC, at its configured port."""
    try:
        from sonoweb import settings as _S
        port = int(_S.web()["port"])
    except Exception:
        port = 4541
    t = str(tgt).rstrip("/")
    return any(t in ("http://%s:%d" % (h, port), "http://%s:%d%s" % (h, port, PAGE_PATH)) for h in ("127.0.0.1", "localhost", _TS))


def page_port(path=PAGE_PATH):
    """The port on this computer that Tailscale (Funnel or Serve) sends the listener page's address to, or None when it doesn't
    publish it or can't be asked."""
    try:
        p = subprocess.run([TAILSCALE, "funnel", "status", "--json"], capture_output=True, text=True, timeout=15, creationflags=NO_WIN)
        for site in (json.loads(p.stdout or "{}").get("Web") or {}).values():
            for at, h in (site.get("Handlers") or {}).items():
                if at.rstrip("/") == path.rstrip("/") and h.get("Proxy"):
                    return urlsplit(h["Proxy"]).port
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return None


def status():
    v = {"on": False, "url": None, "target": None, "extra": [], "error": None, "listen": None, "page": None}
    try:
        p = subprocess.run([TAILSCALE, "funnel", "status", "--json"], capture_output=True, text=True,
                           timeout=15, creationflags=NO_WIN)
        d = json.loads(p.stdout or "{}")
    except Exception as e:
        v["error"] = type(e).__name__
        return v
    for hostport, ok in (d.get("AllowFunnel") or {}).items():
        if not ok:
            continue
        handlers = ((d.get("Web") or {}).get(hostport) or {}).get("Handlers") or {}
        host, _, port = hostport.rpartition(":")
        base = "https://%s%s" % (host, "" if port == "443" else ":" + port)
        for path, h in handlers.items():
            tgt = h.get("Proxy") or h.get("Path") or h.get("Text") or "?"
            if path == "/" and tgt.rstrip("/") in (ND_TARGET, FRONT_TARGET):
                v.update(on=True, target=tgt, url=base + "/")
            elif path.rstrip("/") == PAGE_PATH and _page_target(tgt):
                v["page"] = base + PAGE_PATH + "/"         # 30 Nov 2026: the listener page (sonoweb), published on purpose
            elif path.rstrip("/") == LISTEN_PATH and tgt.rstrip("/") in LISTEN_TARGETS:
                v["listen"] = base + LISTEN_PATH + "/"     # the optional public listen receiver (docs/PUBLIC_LISTENS_PROPOSAL.md)
            else:
                v["extra"].append("%s%s -> %s" % (hostport, path, tgt))
    return v


_FL_CACHE = {}       # 24 Nov 2026: publicpath.py reads the same counts in the same feedhealth run; one docker logs call


def failed_logins(since_h=24):
    hit = _FL_CACHE.get(since_h)
    if hit and time.time() - hit[0] < 120:
        return dict(hit[1])
    v = _failed_logins(since_h)
    _FL_CACHE[since_h] = (time.time(), dict(v))
    return v


def _failed_logins(since_h):
    v = {"web": 0, "api": 0, "lockouts": 0, "since_h": since_h, "error": None}
    try:
        p = subprocess.run([DOCKER, "logs", "--since", "%dh" % since_h, "navidrome"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=NO_WIN)
        if p.returncode:
            v["error"] = "docker logs exit %d" % p.returncode
            return v
        for line in (p.stdout + p.stderr).splitlines():
            if _WEB.search(line):
                v["web"] += 1
            elif _API.search(line):
                v["api"] += 1
            elif _LOCK.search(line):
                v["lockouts"] += 1
    except Exception as e:
        v["error"] = type(e).__name__
    return v


def bind_ok(timeout=3.0, base=ND_TARGET):
    try:
        with urllib.request.urlopen(base + "/ping", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def front_ok(timeout=3.0):
    """24 Nov 2026 (DX check-back): True when the Caddy front site (127.0.0.1:4534) answers and reaches Navidrome. When Funnel
    points there, Caddy down = the public link is down for every listener, even with Navidrome fine on 4533."""
    return bind_ok(timeout, FRONT_TARGET)


ROLLBACK = "tailscale funnel --bg 4533"   # Funnel straight to Navidrome again (no song redirect)


FAILED_WARN = 20     # failed logins in 24 h worth a look (a typo or two is normal)


def health_row():
    """One feedhealth row: key feed:public."""
    s = status()
    row = {"key": "feed:public", "name": "public link"}
    if s["error"] == "FileNotFoundError":        # no tailscale program: most installs, and every container
        return dict(row, level="info", text="not set up: Tailscale isn't on this computer. Listeners use your home network address or your own domain")
    if s["error"]:
        return dict(row, level="info", text="could not read tailscale funnel status (%s)" % s["error"])
    if s["extra"]:
        return dict(row, level="bad", text="Funnel publishes more than Navidrome: %s" % "; ".join(s["extra"])[:160])
    if not s["on"]:
        return dict(row, level="info", text="Funnel is off: listeners need Tailscale")
    f = failed_logins()
    bound = bind_ok()
    bits = ["Funnel on, only / -> %s" % (s.get("target") or "?").replace("http://", "").rstrip("/")]
    level = "ok"
    if not bound:
        bits.append("but Navidrome does not answer on 127.0.0.1:4533"); level = "bad"
    elif (s.get("target") or "").rstrip("/") == FRONT_TARGET and not front_ok():
        bits.append("but the Caddy front site on 127.0.0.1:4534 does not answer: LISTENERS ARE OFFLINE. Start the Caddy "
                    "service (Start-Service Caddy, admin) or roll back: %s" % ROLLBACK)
        level = "bad"
    if f["error"]:
        bits.append("failed logins unknown (%s)" % f["error"])
    else:
        n = f["web"] + f["api"]
        # 23 Nov 2026 (MU-07): with no failed login, a 429 is our own tools signing in too often, not a stranger: say so, no alert
        lock = ""
        if f["lockouts"]:
            lock = (", %d blocked by the limiter" % f["lockouts"]) if n else \
                   ", %d limiter hit(s) with no failed login (our own admin sign-ins, not a stranger)" % f["lockouts"]
        bits.append("%d failed login(s) in 24 h%s" % (n, lock))
        if level == "ok" and (n >= FAILED_WARN or (f["lockouts"] and n)):
            level = "warn"
    return dict(row, level=level, text="; ".join(bits))


if __name__ == "__main__":
    if "--json" in sys.argv:          # for boot-check.ps1 and server-return.ps1: one line, no logins counted
        s = status()
        print(json.dumps({"funnel_on": s["on"], "only_navidrome": s["on"] and not s["extra"], "listen": bool(s["listen"]),
                          "nd_local": bind_ok(), "target": s["target"],
                          "front_ok": front_ok() if (s["target"] or "").rstrip("/") == FRONT_TARGET else None,
                          "error": s["error"]}))
        sys.exit(0)
    s, f = status(), failed_logins()
    print("funnel on: %s  url: %s  target: %s  extra: %s" % (s["on"], s["url"], s["target"], s["extra"] or "none"))
    print("navidrome on 127.0.0.1:4533: %s" % bind_ok())
    print("caddy front site on 127.0.0.1:4534: %s" % front_ok())
    print("failed logins (24 h): web %d, api %d, limiter %d%s" % (f["web"], f["api"], f["lockouts"],
                                                                  "  (%s)" % f["error"] if f["error"] else ""))
    r = health_row()
    print("%-5s %-20s %s" % (r["level"], r["name"], r["text"]))
