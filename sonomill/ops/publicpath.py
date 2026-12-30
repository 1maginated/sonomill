r"""publicpath.py - the direct listener path and the song redirect (24 Nov 2026, MU-08)

Listeners use one fixed address, the Tailscale Funnel link. Funnel points at a Caddy front site (127.0.0.1:4534,
C:\caddy\Caddyfile) that serves Navidrome and sends songs, downloads and covers (307) to the fast direct path:
  phone -> <name>.duckdns.org:<outside port> -> the ISP CGNAT (PCP mapping) -> ONT -> 192.168.x.y:8443
        -> Caddy service (C:\caddy, TLS by DNS-01) -> Navidrome on 127.0.0.1:4533
the ISP picks the outside port (it ignores the requested 8443); it lives in C:\caddy\public-port.txt. Listeners never see
it, so a port change needs no listener change. Design: docs/designs/public-access-without-funnel.md.

10 Dec 2026: optional and switchable for other installs. config.json "fast_path" (Admin dashboard: Settings > Connections)
sets enabled, host (any dynamic DNS name), caddy_dir and local_port; the defaults are the layout above. It needs Windows,
the Caddy service and a port the router forwards (or maps through CGNAT) to this PC. docs/EXPOSURE.md, "Fast song path".

  status()       dict of every check: configured, service, ddns_task, dns_ok, https_ok, cert_days, error, lan
  health_row()   one feedhealth row, key feed:direct (health-notify.py turns warn/bad into a phone alert, hourly)
  sync_flag()    turn the song redirect on/off (C:\caddy\direct-on.flag) from a quick public HTTPS check
  set_port(n)    save a new outside port (in place, keeping Caddy's read access), check it, re-sync the redirect
  front_probe()  ask the Caddy front site what it does with a song request right now (no credentials sent)

The HTTPS check connects from this PC to the public name. the ISP's CGNAT hairpins that through the PCP mapping (checked
24 Nov 2026), so a pass means the mapping, the firewall rule, Caddy and Navidrome all answer. Prints no address, name,
token or username: the row text can leave this PC as a phone alert.
  python publicpath.py                     the health row
  python publicpath.py --json              every check, machine-readable
  python publicpath.py --sync-flag         turn the redirect on/off now (task Direct Flag Sync every minute, and DuckDNS Update)
  python publicpath.py --sync-flag --dry-run   say what it would do, change nothing
  python publicpath.py --set-port 59917 [--dry-run] [--json]   after the ISP moves the port (the dashboard does the same:
                                           Settings, Connections, Fast song path)
"""
import http.client
import base64
import json
import os
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import sonomill.ops  # noqa: F401,E402  (puts the app folder on the import path for sonopaths)
import sonopaths

# 10 Dec 2026 (connections settings): the folder, host name, local port and an on/off switch come from config.json
# "fast_path" (Admin dashboard: Settings > Connections; sonomill/settings/exposure.py), env SONO_FAST_<KEY> winning. Empty values
# keep the original layout: C:\caddy, the name in C:\caddy\duckdns.domain, port 8443, on. _configure() sets the paths
# below from it; _refresh() re-reads it when config.json changes, so a long-running importer follows an edit.
DEFAULT_CADDY = r"C:\caddy"
CONFIG = Path(str(sonopaths.CONFIG_FILE))
_cfg_seen = {"mtime": "never read"}


def _fast_cfg():
    try:
        raw = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        blk = raw.get("fast_path") if isinstance(raw, dict) and isinstance(raw.get("fast_path"), dict) else {}
    except (OSError, ValueError):
        blk = {}
    out = {}
    for k in ("enabled", "host", "caddy_dir", "local_port"):
        e = os.environ.get("SONO_FAST_" + k.upper())
        out[k] = e if e is not None and e.strip() else blk.get(k)
    en = out["enabled"]
    out["enabled"] = not (en is False or str(en).strip().lower() in ("0", "false", "off", "no"))
    try:
        out["local_port"] = int(out["local_port"]) if out["local_port"] not in (None, "") else 8443
    except (TypeError, ValueError):
        out["local_port"] = 8443
    out["host"] = str(out["host"] or "").strip().lower()
    out["caddy_dir"] = str(out["caddy_dir"] or "").strip() or DEFAULT_CADDY
    return out


def _configure():
    global CADDY, DOMAIN_FILE, DDNS_STATUS, LOCAL_PORT, PORT_FILE, FAILOVER_STATE, CERT_DIR, FLAG, FLAG_OFF, FLAG_LOG, \
        FLAG_STATE, ENABLED, HOST_NAME
    f = _fast_cfg()
    ENABLED, HOST_NAME = f["enabled"], f["host"]
    CADDY = Path(f["caddy_dir"])
    DOMAIN_FILE = CADDY / "duckdns.domain"
    DDNS_STATUS = CADDY / "logs" / "duckdns-status.json"
    LOCAL_PORT = f["local_port"]     # Caddy listens here; the PCP row's internal port
    # 24 Nov 2026: the ISP's CGNAT stopped granting external 8443 (each re-request got a random port: 24589, 54029, 54075,
    # 59917) while the mapping itself worked. The outside port the router shows lives in <Caddy folder>\public-port.txt.
    PORT_FILE = CADDY / "public-port.txt"
    FAILOVER_STATE = CADDY / "logs" / "lan-failover.json"   # 24 Nov 2026: lan-failover.ps1 (SYSTEM task "LAN Failover")
    # 24 Nov 2026 (security review): the public HTTPS check only passes when the name answers with Caddy's OWN certificate
    # (the leaf in Caddy's storage). A valid certificate alone is not enough: anyone holding the DNS token can point the
    # name at their server and get one, and the song redirect would then hand that server every listener's Subsonic u/t/s.
    CERT_DIR = CADDY / "data" / "certificates"
    FLAG = CADDY / "direct-on.flag"
    FLAG_OFF = CADDY / "direct-off.flag"
    FLAG_LOG = CADDY / "logs" / "direct-flag.log"
    FLAG_STATE = CADDY / "logs" / "direct-flag.json"    # every sync run: {t, on, port, error}; health_row reads its age


def _refresh():
    """Re-read config.json's "fast_path" block when the file changed since the last look."""
    try:
        mt = CONFIG.stat().st_mtime
    except OSError:
        mt = None
    if mt != _cfg_seen["mtime"]:
        _cfg_seen["mtime"] = mt
        _configure()


_refresh()

FRONT = ("127.0.0.1", 4534)  # the Caddy front site Funnel points at
CERT_WARN_DAYS = 14          # Caddy renews 30 days before expiry, so under 14 means renewals are failing
DDNS_STALE_MIN = 40          # the DuckDNS Update task runs every 10 min
DDNS_QUIET_MIN = 24 * 60     # DuckDNS failing while the name still matches the outside IP: no warning for this long
FAILOVER_STALE_MIN = 10      # that task runs every minute
SYNC_STALE_MIN = 15          # the redirect sync runs every minute (Direct Flag Sync) and every 10 min (DuckDNS Update)
NO_WIN = 0x08000000 if sys.platform == "win32" else 0
# 24 Nov 2026 (security review): system tools by full path. A bare "sc.exe" is looked up in the caller's current folder
# first, and the dashboard imports this module.
_SYS32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
SC = str(_SYS32 / "sc.exe")
ICACLS = str(_SYS32 / "icacls.exe")
CERT_MISMATCH = "not this server's certificate"
SET_PORT_HOW = "dashboard Settings > Connections > Fast song path, or python publicpath.py --set-port <port>"


def port():
    """The outside port from C:\\caddy\\public-port.txt, read on every call (a long-running importer such as the dashboard
    sees a change at once). LOCAL_PORT when the file is missing or not a number."""
    try:
        return int(PORT_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return LOCAL_PORT


PORT = port()                # old name, read once at import; new code calls port()


def _host():
    """The public name: config.json fast_path.host, else <Caddy folder>\\duckdns.domain + ".duckdns.org". None when the
    fast path is switched off (fast_path.enabled false) or no name is set."""
    _refresh()
    if not ENABLED:
        return None
    if HOST_NAME:
        return HOST_NAME
    try:
        sub = DOMAIN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return (sub + ".duckdns.org") if sub else None


def _service_running():
    try:
        p = subprocess.run([SC, "query", "Caddy"], capture_output=True, text=True, timeout=10, creationflags=NO_WIN)
        return "RUNNING" in p.stdout
    except Exception:
        return False


def _ddns_task():
    if HOST_NAME and not HOST_NAME.endswith(".duckdns.org") and not DDNS_STATUS.exists():
        return None                          # 10 Dec 2026: another dynamic DNS service keeps the name; nothing to watch here
    try:
        d = json.loads(DDNS_STATUS.read_text(encoding="utf-8-sig"))
        age_min = (time.time() - DDNS_STATUS.stat().st_mtime) / 60
    except (OSError, ValueError):
        return {"ok": False, "why": "no DuckDNS status yet"}
    if age_min > DDNS_STALE_MIN:
        return {"ok": False, "why": "DuckDNS updater last ran %d min ago" % age_min}
    if not d.get("ok"):                      # one failed call is normal for DuckDNS; warn only when no success for a while
        try:
            ok_age = (time.time() - time.mktime(time.strptime(d.get("last_ok") or "", "%Y-%m-%dT%H:%M:%S"))) / 60
        except ValueError:
            ok_age = 1e9
        if ok_age > DDNS_STALE_MIN:
            return {"ok": False, "why": "DuckDNS update failing (%s)" % (d.get("error") or d.get("result") or "?"),
                    "fail_min": ok_age}
    return {"ok": True, "why": ""}


def _failover():
    """Which adapter holds 192.168.x.y (the PCP mapping's target): ethernet, wifi (Ethernet down), wifi-hold, none."""
    try:
        d = json.loads(FAILOVER_STATE.read_text(encoding="utf-8-sig"))
        age_min = (time.time() - FAILOVER_STATE.stat().st_mtime) / 60
    except (OSError, ValueError):
        return {"mode": None, "why": None}          # task not installed: say nothing
    if age_min > FAILOVER_STALE_MIN:
        return {"mode": d.get("mode"), "why": "LAN Failover task last ran %d min ago" % age_min}
    why = {"wifi": "Ethernet is down: running on the Wi-Fi fallback (check the cable/port)",
           "wifi-hold": "Ethernet is up but could not get .152: Wi-Fi holds it",
           "none": "no adapter holds .152"}.get(d.get("mode"))
    if d.get("error"):
        why = "LAN Failover error: %s" % str(d["error"])[:80]
    return {"mode": d.get("mode"), "why": why}


def _outside_ip():
    try:
        with urllib.request.urlopen("https://api.ipify.org", timeout=8) as r:
            return r.read().decode("ascii").strip()
    except Exception:
        return None


def _own_certs(host):
    """The leaf certificate(s) Caddy holds for `host` (DER bytes), from C:\\caddy\\data\\certificates\\<issuer>\\<host>\\<host>.crt.
    Caddy rewrites that file when it renews, so the pin follows renewals by itself."""
    out = set()
    for f in CERT_DIR.glob("*/%s/%s.crt" % (host, host)):
        try:
            pem = f.read_text(encoding="ascii", errors="replace")
            body = pem.split("-----BEGIN CERTIFICATE-----", 1)[1].split("-----END CERTIFICATE-----", 1)[0]
            out.add(base64.b64decode("".join(body.split())))
        except (OSError, IndexError, ValueError):
            continue
    return out


def _https(host, timeout=10.0, p=None):
    """GET /ping over the public name; returns (ok, cert_days_left, error). Passes only when the certificate presented is
    Caddy's own (CERT_MISMATCH otherwise); nothing is sent to a server that fails that test."""
    p = p or port()
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2   # 11 Dec 2026 (code scanning alert 54): stated, not left to the Python default
    own = _own_certs(host)
    if not own:
        return False, None, "Caddy's certificate not found under C:\\caddy\\data"
    try:
        with socket.create_connection((host, p), timeout=timeout) as s:
            with ctx.wrap_socket(s, server_hostname=host) as t:
                if t.getpeercert(binary_form=True) not in own:
                    return False, None, CERT_MISMATCH
                cert = t.getpeercert()
                days = int((ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) // 86400)
                t.sendall(("GET /ping HTTP/1.1\r\nHost: %s:%d\r\nConnection: close\r\n\r\n" % (host, p)).encode())
                head = t.recv(64).decode("latin-1", "replace")
        return head.startswith("HTTP/1.1 200"), days, None if head.startswith("HTTP/1.1 200") else head[:20].strip()
    except ssl.SSLCertVerificationError:
        return False, None, "certificate not valid"
    except Exception as e:
        return False, None, type(e).__name__


def front_probe(timeout=5.0):
    """What the Caddy front site does with a song request now: {"up", "redirect", "to_port", "error"}. Sends a bare
    /rest/stream.view with no id and no credentials: with the redirect on Caddy answers 307 before Navidrome sees it;
    with it off Navidrome answers a Subsonic error (HTTP 200), which is not a failed login."""
    v = {"up": False, "redirect": False, "to_port": None, "error": None}
    try:
        c = http.client.HTTPConnection(FRONT[0], FRONT[1], timeout=timeout)
        c.request("GET", "/rest/stream.view", headers={"Connection": "close"})
        r = c.getresponse()
        r.read(256)
        loc = r.getheader("Location") or ""
        c.close()
        v["up"] = True
        if r.status == 307 and loc.startswith("https://"):
            v["redirect"] = True
            hostport = loc[len("https://"):].split("/", 1)[0]
            try:
                v["to_port"] = int(hostport.rsplit(":", 1)[1])
            except (IndexError, ValueError):
                v["to_port"] = None            # Caddy could not read public-port.txt: the Location has no port
    except Exception as e:
        v["error"] = type(e).__name__
    return v


def status():
    _refresh()
    v = {"configured": False, "service": False, "ddns_task": None, "dns_ok": None, "https_ok": False,
         "cert_days": None, "error": None, "port": port(), "local_port": LOCAL_PORT, "enabled": ENABLED}
    host = _host()
    if not host or not (CADDY / "Caddyfile").exists():
        return v
    v["configured"] = True
    v["service"] = _service_running()
    v["ddns_task"] = _ddns_task()
    try:
        names = {a[4][0] for a in socket.getaddrinfo(host, v["port"], socket.AF_INET, socket.SOCK_STREAM)}
    except OSError:
        names = set()
    out = _outside_ip()
    v["dns_ok"] = None if out is None else (out in names)
    v["https_ok"], v["cert_days"], v["error"] = _https(host, p=v["port"])
    v["lan"] = _failover()
    return v




def _flag_log(line):
    try:
        with open(FLAG_LOG, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), line))
    except OSError:
        pass


def flag_state():
    """The last sync run: dict(t, on, port, error, age_min) or None when no run has reported yet."""
    try:
        d = json.loads(FLAG_STATE.read_text(encoding="utf-8"))
        d["age_min"] = (time.time() - FLAG_STATE.stat().st_mtime) / 60
        return d
    except (OSError, ValueError):
        return None


def sync_flag(dry=False):
    """24 Nov 2026 (MU-08 stable address): the front site sends songs to the direct path only while FLAG exists. Turn it on
    when the Caddy service runs and the public HTTPS check passes, off otherwise, so listeners fall back to Funnel (slow but
    working) when the direct path is down. Quick check only (no outside-IP or DNS lookups): about 0.1 s when up, 10 s when
    down. Run every minute by the task Direct Flag Sync (Register-DirectFlagTask.ps1) and every 10 min by duckdns-update.ps1.
    Returns {"on", "was", "port", "error", "changed"}; with dry=True nothing is written."""
    p = port()
    host = _host()
    configured = bool(host and (CADDY / "Caddyfile").exists())
    service = configured and _service_running()
    ok, _, err = _https(host, p=p) if service else (False, None, None)
    on = bool(configured and service and ok)
    err = None if on else (err or ("Caddy down" if configured else "not configured" if ENABLED else "switched off"))
    was = FLAG.exists()
    res = {"on": on, "was": was, "port": p, "error": err, "changed": on != was}
    if dry:
        return res
    # The Caddy service (Local Service) may only read files that grant it access, so the flag is renamed, never deleted
    # and recreated: a rename keeps its ACL (a new file would be invisible to Caddy and the redirect would stay off).
    if on and not was:
        if FLAG_OFF.exists():
            FLAG_OFF.rename(FLAG)
        else:
            FLAG.write_text(time.strftime("%Y-%m-%dT%H:%M:%S"), encoding="ascii")
            g = subprocess.run([ICACLS, str(FLAG), "/grant", "NT AUTHORITY\\LOCAL SERVICE:(R)"], capture_output=True,
                               creationflags=NO_WIN)
            if g.returncode:
                _flag_log("WARNING: could not grant LOCAL SERVICE read on direct-on.flag; Caddy will not see it")
    elif was and not on:
        FLAG.replace(FLAG_OFF)
    if on != was:
        _flag_log("redirect %s (port %d%s)" % ("ON" if on else "OFF", p, "" if on else ", " + err))
    try:
        FLAG_STATE.write_text(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "on": on, "port": p, "error": err}),
                              encoding="utf-8")
    except OSError:
        pass
    return res


def _acl_ok(path):
    """True when LOCAL SERVICE (the Caddy service account) can read `path`."""
    try:
        out = subprocess.run([ICACLS, str(path)], capture_output=True, text=True, timeout=10, creationflags=NO_WIN).stdout
    except Exception:
        return False
    return any("LOCAL SERVICE" in l and any(x in l for x in ("(R)", "(RX)", "(M)", "(F)")) for l in out.splitlines())


def set_port(new, dry=False):
    """Save a new outside port after the ISP moves the mapping (read External Port in the router's PCP row). Writes
    public-port.txt IN PLACE (a rewrite keeps the LOCAL SERVICE read grant Caddy needs), checks that grant, tries the
    public HTTPS check on the new port, re-syncs the redirect and asks the front site where it now sends songs.
    Returns {"ok", "port", "old", "saved", "acl_ok", "https_ok", "redirect_on", "front_port", "message"}."""
    try:
        n = int(str(new).strip())
    except ValueError:
        return {"ok": False, "message": "not a port number: %r (use the External Port from the router's PCP row)" % new}
    if not 1024 <= n <= 65535:
        return {"ok": False, "message": "port %d is outside 1024-65535 (use the External Port from the router's PCP row)" % n}
    old = port() if PORT_FILE.exists() else None
    host = _host()
    if not host:
        if not ENABLED:
            return {"ok": False, "message": "the fast song path is switched off (Settings > Connections)"}
        return {"ok": False, "message": "direct path not set up on this PC (no host name in Settings > Connections and no "
                                        "duckdns.domain in %s)" % CADDY}
    if dry:
        ok, _, err = _https(host, p=n)
        return {"ok": True, "port": n, "old": old, "saved": False, "https_ok": ok,
                "message": "dry run: would change %s -> %d; public HTTPS on %d %s" % (old, n, n, "ok" if ok else "FAILS (%s)" % err)}
    created = not PORT_FILE.exists()
    if created:
        PORT_FILE.write_text("%d\n" % n, encoding="ascii")
        subprocess.run([ICACLS, str(PORT_FILE), "/grant", "NT AUTHORITY\\LOCAL SERVICE:(R)"], capture_output=True,
                       creationflags=NO_WIN)
    else:
        with open(PORT_FILE, "r+", encoding="ascii", newline="\n") as f:   # in place: same file, same ACL
            f.seek(0)
            f.write("%d\n" % n)
            f.truncate()
    _flag_log("port set %s -> %d (set_port)" % (old, n))
    acl = _acl_ok(PORT_FILE)
    ok, _, err = _https(host, p=n)
    s = sync_flag()
    fp = front_probe()
    res = {"ok": acl and ok and s["on"] and fp.get("to_port") == n, "port": n, "old": old, "saved": True, "acl_ok": acl,
           "https_ok": ok, "redirect_on": s["on"], "front_port": fp.get("to_port")}
    if not acl:
        res["message"] = ("saved %d, but Caddy (LOCAL SERVICE) cannot read public-port.txt: songs will not redirect. Fix as admin: "
                          "icacls C:\\caddy\\public-port.txt /grant \"NT AUTHORITY\\LOCAL SERVICE:(R)\"" % n)
    elif not ok:
        res["message"] = ("saved %d, but the public HTTPS check fails on it (%s): check the External Port in the router's PCP row. "
                          "Songs go through Funnel (slower) until it passes; listeners need no change." % (n, err))
    elif not res["ok"]:
        res["message"] = ("saved %d and public HTTPS is ok, but the front site does not redirect to it yet (%s). "
                          "Check that the Caddy service runs: python -m sonomill.ops.feedhealth" % (n, fp.get("error") or "port %s" % fp.get("to_port")))
    else:
        res["message"] = "port %d saved: public HTTPS ok, songs redirect there now. Listeners need no change." % n
    return res


def health_row():
    """One feedhealth row, key feed:direct; None when the direct path is not set up on this PC. 30 Dec 2026: "text" says what to do in
    a line that fits a list (it ran to 400 characters and the fix was cut off); "detail" holds the cause and the technical part."""
    s = status()
    if not s["configured"]:
        return None
    p = s["port"]
    row = {"key": "feed:direct", "name": "direct link", "link": "#/settings/connect"}
    bad, warn, bits = [], [], []                 # bad and warn: (what to do, what is behind it)
    fp = front_probe()
    if not s["service"]:
        bad.append(("Start the Caddy service: listeners can't reach this server without it.",
                    "The Funnel address goes through Caddy, and its service isn't running. In PowerShell as admin: Start-Service Caddy. "
                    "To go around Caddy: tailscale funnel --bg 4533."))
    port_moved = None
    if not s["https_ok"]:
        if s["error"] == CERT_MISMATCH:
            # 24 Nov 2026 (security review): the name answers, but not with Caddy's certificate. Songs stay on Funnel.
            bad.append(("Change the DuckDNS token today: the public name answers as another server.",
                        "The certificate it shows is NOT this server's, so someone may have pointed the DuckDNS name elsewhere. Songs stay on "
                        "Funnel (safe). Get a new token at duckdns.org, then run C:\\caddy\\save-duckdns-token.ps1."))
        elif (s["error"] or "").startswith("Caddy's certificate not found"):
            bad.append(("Check why Caddy has no certificate: songs can't go direct without one.",
                        "%s. Its logs are in C:\\caddy\\logs. Songs use Funnel." % s["error"]))
        elif s["service"]:
            # 24 Nov 2026: Caddy up + timeout = the carrier side. the ISP moves the mapping to another outside port and the
            # router row still says Success. Listeners are on the Funnel address and need nothing.
            port_moved = ("Port %d doesn't answer from outside (%s) while Caddy runs, so the internet provider has probably moved it. The new "
                          "number is External Port in the router's PCP row (%s)." % (p, s["error"] or "?", SET_PORT_HOW))
            if s["dns_ok"] is not False:
                bad.append(("Enter your router's new outside port in Settings > Connections.", port_moved))
        else:
            bits.append("public HTTPS check failed (%s)" % (s["error"] or "?"))
    if s["dns_ok"] is False:                     # first things first: at the wrong address no port can answer
        bad.append(("Check the DuckDNS updates: the public name points to another address.",
                    "The DuckDNS name does not match the outside IP (task DuckDNS Update)."
                    + (" If it still fails with the right address: %s" % port_moved if port_moved else "")))
    elif s["dns_ok"] is None:
        warn.append(("The outside address couldn't be read, so the public name wasn't checked.", ""))
    # 24 Nov 2026 (DX check-back): is the song redirect doing what the check says? Caddy cannot see a flag or port file
    # without the LOCAL SERVICE grant, and a failed sync used to leave no trace.
    if s["service"] and fp["up"] and FLAG.exists() and fp["to_port"] != p:
        f = "public-port.txt" if fp["redirect"] else "direct-on.flag"
        bad.append(("Let Caddy read %s again: songs don't take the direct link." % f,
                    "The redirect is on but Caddy sends songs to %s, not port %d. In PowerShell as admin: icacls C:\\caddy\\%s /grant "
                    "\"NT AUTHORITY\\LOCAL SERVICE:(R)\"." % ("no port" if fp["redirect"] else "Navidrome", p, f)))
    fs = flag_state()
    if fs is not None and fs["age_min"] > SYNC_STALE_MIN:
        warn.append(("The direct link was last checked %d min ago: see if the task Direct Flag Sync runs." % fs["age_min"],
                     "The task DuckDNS Update checks it too. Log: C:\\caddy\\logs\\direct-flag.log."))
    # 9 Dec 2026: DuckDNS often fails its update call for 30-60 min. The record only matters when the outside IP changes,
    # and dns_ok already compares the name with it, so stay quiet while the name matches (for up to a day). A stale
    # updater (task not running) has no fail_min and always warns.
    dd = s["ddns_task"]
    if dd and not dd["ok"] and not (s["dns_ok"] is True and dd.get("fail_min", 1e9) < DDNS_QUIET_MIN):
        warn.append((dd["why"] + ".", ""))
    if (s.get("lan") or {}).get("why"):
        warn.append((s["lan"]["why"] + ".", ""))
    if s["cert_days"] is not None and s["cert_days"] < CERT_WARN_DAYS:
        warn.append(("Certificate expires in %d days (renewal failing?)." % s["cert_days"], ""))
    # 30 Dec 2026: with the redirect off, the front site plays every song through Funnel: slower, but nobody has to do anything. So a
    # fast path that doesn't work is then a warning. A certificate that isn't this server's stays a problem: that may be an attack.
    level, told = "bad" if bad else "warn" if warn else "ok", bad + warn
    if bad and s["service"] and fp["up"] and not fp["redirect"] and s["error"] != CERT_MISMATCH:
        level = "warn"
        told = [("%s Songs use the slower link until then." % bad[0][0], bad[0][1])] + bad[1:] + warn
        bits.append("the fast song path is off and songs use Funnel, so listeners need no change")
    elif fp["redirect"] and fp["to_port"] == p and not s["https_ok"]:
        bits.append("songs are still sent to port %d until the next sync turns the redirect off" % p)
    elif fp["redirect"] and fp["to_port"] == p:
        bits.append("songs go direct (port %d)" % p)
    elif fp["up"] and not fp["redirect"]:
        bits.append("songs go through Funnel (redirect off)")
    if level == "ok":
        bits.append("HTTPS ok, name matches, certificate %d days left" % (s["cert_days"] or 0))
    try:
        from sonomill.ops import funnelstat
        f = funnelstat.failed_logins()
        if not f["error"]:
            bits.append("%d failed login(s) in 24 h (all paths)" % (f["web"] + f["api"]))
    except Exception:
        pass
    now = "; ".join(bits)
    if level == "ok":
        return dict(row, level=level, text=now[:400])
    now = now[:1].upper() + now[1:] + "." if now else ""
    return dict(row, level=level, text=" ".join(do for do, _why in told), detail=" ".join(x for x in [why for _do, why in told] + [now] if x))


def _main(argv):
    dry = "--dry-run" in argv
    as_json = "--json" in argv
    if "--set-port" in argv:
        i = argv.index("--set-port")
        r = set_port(argv[i + 1] if i + 1 < len(argv) else "", dry=dry)
        print(json.dumps(r) if as_json else r["message"])
        return 0 if r["ok"] else 1
    if "--sync-flag" in argv:
        try:
            r = sync_flag(dry=dry)
        except Exception as e:                 # never silent: duckdns-update.ps1 and the task discard stdout
            _flag_log("sync FAILED: %s: %s" % (type(e).__name__, str(e)[:160]))
            print("sync failed: %s: %s" % (type(e).__name__, e))
            return 1
        if dry:
            print("dry run: redirect would be %s (now %s; port %d%s)" % ("ON" if r["on"] else "OFF", "on" if r["was"] else "off",
                                                                         r["port"], "" if r["on"] else ", " + r["error"]))
        else:
            print("redirect %s (port %d%s)" % ("on" if r["on"] else "off", r["port"], "" if r["on"] else ", " + r["error"]))
        return 0
    if as_json:
        s = status()
        out = {k: s[k] for k in ("configured", "service", "dns_ok", "https_ok", "cert_days", "error", "port")}
        out.update(ddns_task=s.get("ddns_task"), lan=s.get("lan"), redirect_flag=FLAG.exists(), sync=flag_state(),
                   front=front_probe())
        print(json.dumps(out))
        return 0
    r = health_row()
    print("not configured" if r is None else "%-5s %-20s %s" % (r["level"], r["name"], r["text"]))
    if r and r.get("detail"):
        print(r["detail"])
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
