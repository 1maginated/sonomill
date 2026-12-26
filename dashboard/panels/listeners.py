r"""Listeners (21 Nov 2026, docs/MULTI_USER_RUNBOOK.md): the dashboard's control page for multi-user Sonomill.

Data for static/app/js/pages/users.js (Listeners page). Reads users.json, users.secrets.json (only whether a value is
there, never the value), the source membership files, a Navidrome snapshot and `tailscale status --json`.
Actions write users.json / users.secrets.json through users-admin.py's own _save (timestamped backup, atomic replace),
or run users-admin.py / sources.py as a child process. Every write needs confirmation. The dashboard gate (this PC or
the owner's devices, plus X-Dash) runs in server.py before act() is reached.

Never returned: playlist links, receiver tokens (except by the explicit "token" action), Navidrome ids, login e-mails.
"""
import copy
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import common as c

if str(c.NAV) not in sys.path:
    sys.path.append(str(c.NAV))

from sonomill.core import users as U  # noqa: E402
from sonomill.moved import module_for  # noqa: E402

ID = "listeners"
TITLE = "Listeners"
ORDER = 60
TTL = 20
PAGE, TAB, SLOT, ICON = "listeners", "people", "main", "users"

NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PY = str(Path(sys.executable).with_name("python.exe")) if Path(sys.executable).with_name("python.exe").exists() else sys.executable
YT_RE = re.compile(r"^https://(www\.|m\.|music\.)?youtube\.com/playlist\?list=[A-Za-z0-9_-]{10,64}(&[A-Za-z0-9_=&-]*)?$")
OWNER_ONLY = ("brain_radio", "dashboard")     # plan 7 q1; guarded in code as well


def _list_id(link):
    """The list= id of a YouTube playlist link (so two spellings of one playlist count as the same)."""
    m = re.search(r"[?&]list=([A-Za-z0-9_-]+)", str(link or ""))
    return m.group(1) if m else str(link or "")


def _file_name(name):
    """The file name sources.write_mirror() gives a list name (two names that give one file would overwrite each other)."""
    return re.sub(r'[\\/:*?"<>|]', "_", name)
FEATURE_INFO = {
    "mixes": ("Daily mixes", "Their own Daily mix lists, built from their songs only."),
    "brain": ("Brain lists", "Taste-based lists from the nightly brain and curator, named by the local model."),
    "discovery": ("Discovery", "New songs to try each week, judged by what they play and skip."),
    "recommend": ("Recommendations", "The nightly recommendation dry run for them."),
    "radio": ("Radio", "Radio draws from their plays."),
    "digest": ("Nightly digest", "Their listening digest, which the brain and curator read."),
    "receiver": ("Browser listens", "Web Scrobbler sends browser listens to the receiver on port 8766; each listener has a separate token."),
    "brain_radio": ("Brain Radio", "Owner only."),
    "dashboard": ("Dashboard", "Owner only."),
}
NEEDS_SOUND = ("brain", "recommend", "radio", "brain_radio")      # built from the sound vectors (sonomill/core/sounddata.py)


def feature_rows():
    """The features as the page lists them. One that has nothing to work with yet says so, instead of looking on and doing nothing."""
    from sonomill.core import sounddata
    why = sounddata.why()
    return [{"id": f, "label": FEATURE_INFO[f][0], "help": FEATURE_INFO[f][1] + (" " + why if why and f in NEEDS_SOUND else ""),
             "owner_only": f in OWNER_ONLY} for f in U.FEATURES]


BUDGET_INFO = {   # key: (label, help, min, max)
    "max_songs": ("Song cap", "Most songs they can hold; new downloads stop above it (health warns at 80%).", 0, 20000),
    "downloads_per_run": ("Downloads per sync run", "New songs fetched per 8-minute sync run that serves them.", 0, 30),
    "trial_per_week": ("Discovery songs a week", "Trial songs Discovery gives them each Monday.", 0, 40),
    "trial_days": ("Trial length (days)", "How long a Discovery song stays on trial.", 1, 60),
    "playlist_cap": ("Playlist cap", "Most brain playlists they can own.", 1, 60),
    "gym_per_run": ("Gym songs per run", "Owner's Gym source only.", 0, 30),
}
GRANT = ('"grants": [\n  { "src": ["autogroup:member"], "dst": ["*"], "ip": ["*"] },\n'
         '  { "src": ["autogroup:shared"], "dst": ["%s"], "ip": ["tcp:4533", "tcp:8766"] }\n]')

_admin = {"mt": None, "mod": None}
_ts = {"t": 0.0, "v": None}
_health = {"t": 0.0, "v": {}}


def _adm():
    """sonomill/accounts/admin.py as a module of this page's own, reloaded when it changes."""
    import sonomill.accounts
    f = Path(sonomill.accounts.__file__).with_name("admin.py")   # in the package: a pipx or Docker home folder has no sonomill/ of its own
    mt = f.stat().st_mtime
    if _admin["mt"] != mt:
        spec = importlib.util.spec_from_file_location("users_admin_dash", f)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _admin.update(mt=mt, mod=m)
    return _admin["mod"]


def _raw():
    try:
        return json.loads(U.CONFIG.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def _run(args, timeout=120):
    """A project script as a child process; returns (exit code, output lines). Never shells out."""
    mod = module_for(args[0])               # a script that moved into the package runs as its module, from the same folder
    try:
        p = subprocess.run([PY] + (["-m", mod] + args[1:] if mod else args), cwd=str(c.NAV), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=NO_WIN, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, [l for l in out.splitlines() if l.strip()][-60:]
    except subprocess.TimeoutExpired:
        return 124, ["timed out after %d s" % timeout]


def _local(s):
    """A Navidrome timestamp ('2026-11-22 14:46:48.9+00:00', '2026-12-22T23:33:00-04:00', ISO with T/Z) -> 'YYYY-MM-DD HH:MM' in
    local time. '' for empty; the first 16 characters unchanged if it does not parse. (22 Nov 2026, DX review)"""
    if not s:
        return ""
    from datetime import datetime
    from sonomill.core import ndread
    t = ndread.nd_time(s)
    return str(s)[:16] if t is None else datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


def _tailnet():
    """Devices from `tailscale status --json`, cached 60 s: ip, name, os, online, mine (same tailnet user as this PC)."""
    if _ts["v"] is not None and time.time() - _ts["t"] < 60:
        return _ts["v"]
    out = []
    try:
        p = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=15, creationflags=NO_WIN)
        d = json.loads(p.stdout)
        me = d.get("Self") or {}
        mine_uid = me.get("UserID")
        for n, is_self in [(me, True)] + [(v, False) for v in (d.get("Peer") or {}).values()]:
            ip = next((x for x in n.get("TailscaleIPs") or [] if "." in x), None)
            if not ip:
                continue
            # iOS reports HostName "localhost"; the MagicDNS label (ipad161, iphone172) is the name the owner knows
            out.append({"ip": ip, "name": (n.get("DNSName") or "").split(".")[0] or n.get("HostName") or ip, "os": n.get("OS") or "",
                        "online": bool(n.get("Online")) or is_self, "self": is_self, "mine": n.get("UserID") == mine_uid,
                        "last_seen": n.get("LastSeen") if not is_self else None})
    except Exception:
        out = []
    _ts.update(t=time.time(), v=out)
    return out


def _devices_check(devices, enforcing, has_tailscale):
    """The checklist row "Dashboard limited to your devices". 9 Dec 2026 (first-install rough edges): without Tailscale there is
    no tailnet to trust, so a new install no longer reads "every tailnet device is trusted"; the dashboard then only answers
    on this computer and through the Admin tab's Navidrome admin sign-in."""
    if devices:
        return {"id": "devices", "level": "ok" if enforcing else "warn", "name": "Dashboard limited to your devices",
                "text": "%d device(s); %s" % (len(devices), "enforced" if enforcing else "restart the dashboard to enforce")}
    if not has_tailscale:
        return {"id": "devices", "level": "info", "name": "Dashboard limited to your devices",
                "text": "not needed: Tailscale isn't set up, so only this computer and Navidrome admins (Admin tab) can open it"}
    return {"id": "devices", "level": "warn", "name": "Dashboard limited to your devices",
            "text": "every device on your tailnet can open it; add your own devices below"}


def _funnel_row(fun, has_tailscale):
    """The checklist row "Public Navidrome link". 10 Dec 2026: an install without Tailscale is told plainly that it has no
    Funnel link, instead of "guests need Tailscale" (it may well serve Navidrome on the LAN or its own domain)."""
    if fun.get("extra"):
        return {"id": "funnel", "level": "warn", "name": "Public Navidrome link",
                "text": "ALSO PUBLIC: %s (only Navidrome should be)" % "; ".join(fun["extra"])}
    if fun.get("on"):
        return {"id": "funnel", "level": "ok", "name": "Public Navidrome link",
                "text": "%s (Tailscale Funnel; only Navidrome is public%s)" % (fun.get("url"), ", plus browser listens at /listen/" if fun.get("listen") else "")}
    return {"id": "funnel", "level": "info", "name": "Public Navidrome link",
            "text": "off: guests need Tailscale" if has_tailscale
            else "no Tailscale Funnel on this PC; listeners use your LAN address or your own domain (docs/EXPOSURE.md)"}


def _navidrome():
    try:
        from sonomill.settings import ndserver
        return ndserver.place()
    except Exception:
        return None


def _listener_page():
    try:
        from sonomill.settings import exposure
        return exposure.page_address()
    except Exception:
        return None


def _setup(ts, fun, direct):
    """What this install actually has (10 Dec 2026, owner: settings shift with each install's needs), so Settings > Sign-in and security shows
    only the boxes that apply. grant: the Tailscale grant matters only with Tailscale, and only while guests have to come in
    over it (no public Funnel link) or someone from another tailnet is already shared in."""
    others = sum(1 for d in ts or [] if not d.get("mine"))
    has_ts, public = bool(ts), bool((fun or {}).get("on"))
    return {"tailscale": has_ts, "public_link": public, "shared_in": others,
            "fast_path": bool((direct or {}).get("configured")), "grant": has_ts and (not public or others > 0)}


def _for_setup(checks, setup):
    """Drop the checklist rows that cannot apply to this install: Tailscale sharing without a grant to make, and the fast song
    path where it was never set up (its own box is hidden then too)."""
    drop = set()
    if not setup["grant"]:
        drop.add("tailscale")
    if not setup["fast_path"]:
        drop.add("direct")
    return [c for c in checks if c.get("id") not in drop]


_fun = {"t": 0.0, "v": None}


def _funnel():
    """Public Navidrome link from `tailscale funnel status --json` (21 Nov 2026), cached 60 s.
    -> {"url", "on", "target", "extra"}: extra lists anything else Funnel publishes (it should be nothing)."""
    if _fun["v"] is not None and time.time() - _fun["t"] < 60:
        return _fun["v"]
    v = {"url": None, "on": False, "target": None, "extra": [], "listen": None}
    try:                                    # 21 Nov 2026 (handoff item 3): one parser, in C:\navidrome\funnelstat.py
        from sonomill.ops import funnelstat
        v.update(funnelstat.status())
    except Exception:
        pass
    _fun.update(t=time.time(), v=v)
    return v


def _plays_url():
    """Where a listener's browser sends its YouTube plays, and in plain words how far that address reaches. 23 Dec 2026
    (roadmap 81): the listener page passes plays on (sonoweb/listenweb.py), so its public address works for them too."""
    fun = _funnel()
    if fun.get("listen"):
        return fun["listen"], "Works anywhere."
    try:
        from sonomill.settings import exposure
        page = exposure.page_address()
    except Exception:
        page = {}
    pub = str(page.get("public_url") or "") if page.get("enabled") else ""
    if pub.startswith(("https://", "http://")):
        return pub.rstrip("/") + "/listen/", "Works wherever your listener page opens at its public address."
    if fun.get("page"):
        return fun["page"].rstrip("/") + "/listen/", "Works anywhere."
    ip = U.sonopaths.TAILSCALE_IP
    if ip.startswith("127.") or ip in ("localhost", "::1"):
        return "http://%s:8766/" % ip, ("This only works on the server's own computer. Their browser can't reach Sonomill yet: open the "
                                        "listener page to them first (Settings > Connections).")
    return "http://%s:8766/" % ip, "Works only where their computer can reach this address: your home network or your Tailscale network."


_dir = {"t": 0.0, "v": None}
_pp_mod = {"m": None, "mtime": 0.0}


def _pp():
    """sonomill.ops.publicpath, re-imported when the file changes, so a fix there shows without restarting the dashboard."""
    import importlib
    from sonomill.ops import publicpath
    mt = os.stat(publicpath.__file__).st_mtime
    if _pp_mod["m"] is None:                         # the dashboard may hold an older copy already (feedhealth imports it)
        _pp_mod.update(m=importlib.reload(publicpath), mtime=mt)
    elif mt != _pp_mod["mtime"]:
        _pp_mod.update(m=importlib.reload(_pp_mod["m"]), mtime=mt)
    return _pp_mod["m"]


def _direct():
    """24 Nov 2026 (MU-08): the fast song path (PCP mapping + DuckDNS + Caddy, songs redirected from the Funnel address),
    from C:\\navidrome\\publicpath.py, cached 120 s (a DNS lookup, an outside-IP lookup, one HTTPS request, one local probe).
    -> status() dict plus "front" (what the front site does with a song now) and "sync" (the last redirect sync)."""
    if _dir["v"] is not None and time.time() - _dir["t"] < 120:
        return _dir["v"]
    v = {"configured": False}
    try:
        pp = _pp()
        v.update(pp.status())
        v["front"] = pp.front_probe()
        v["sync"] = pp.flag_state()
    except Exception as e:
        v["error"] = type(e).__name__
    _dir.update(t=time.time(), v=v)
    return v


def _direct_row(d):
    name = "Fast song path"
    if not d.get("configured"):
        return {"id": "direct", "level": "info", "name": name, "text": "not set up on this PC"}
    p = d.get("port")
    if p is None or d.get("front") is None:
        return {"id": "direct", "level": "info", "name": name,
                "text": "check failed (%s); run python publicpath.py on the server" % (d.get("error") or "?")}
    if not d.get("service"):
        return {"id": "direct", "level": "bad", "name": name,
                "text": "Caddy service stopped: the Funnel address is down for listeners too. Start-Service Caddy (admin) or roll back: tailscale funnel --bg 4533"}
    bad = [w for ok, w in ((d.get("https_ok"), "outside port %s does not answer (%s): the ISP may have moved it; enter the router's "
                                               "External Port under Settings > Connections > Fast song path" % (p, d.get("error") or "?")),
                           (d.get("dns_ok") is not False, "DuckDNS name does not match the outside IP"),
                           (not (d.get("lan") or {}).get("why"), (d.get("lan") or {}).get("why"))) if not ok]
    if bad:
        return {"id": "direct", "level": "warn", "name": name,
                "text": "%s. Songs play through Funnel (slower) meanwhile; listeners need no change" % "; ".join(bad)}
    fr = d.get("front") or {}
    how = ("songs go direct on outside port %s" % p) if fr.get("redirect") and fr.get("to_port") == p else \
          "the check passes but songs are not redirected yet (next sync within a minute or ten)"
    return {"id": "direct", "level": "ok", "name": name,
            "text": "%s (certificate %s days). Listeners use the Funnel address only; never share the direct one, its port changes"
                    % (how, d.get("cert_days"))}


def _tail(path, max_bytes=400_000):
    """The last lines of a text file (at most max_bytes read), [] when missing."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            n = f.tell()
            f.seek(max(0, n - max_bytes))
            data = f.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    lines = data.splitlines()
    return lines[1:] if n > max_bytes else lines


def _logs(uid, owner):
    """{log id: (label, path, line filter or None)} a listener's card may show. Fixed list: nothing else can be read."""
    music = Path(str(U.sonopaths.MUSIC))
    state = Path(str(U.state_dir(uid)))
    tag = re.compile(r"\b%s\b" % re.escape(uid))
    if owner:
        return {"sync": ("8-minute sync (summaries)", music / "task-out.txt", re.compile(r"summary \|")),
                "mixes": ("Daily mixes", music / "daily-mixes.log", None),
                "digest": ("Nightly digest", c.NAV / "digest" / "digest-run.log", None),
                "discovery": ("Monday Discovery", state / "discovery" / "run.log", None)}
    return {"sync": ("8-minute sync (their lines)", music / "task-out.txt", tag),
            "mixes": ("Their Daily mixes", music / ("daily-mixes-%s.log" % uid), None),
            "digest": ("Nightly digest (their lines)", c.NAV / "digest" / "digest-run.log", tag),
            "discovery": ("Their Monday Discovery", state / "discovery" / "run.log", None)}


def _log_lines(uid, owner, log_id, n=40):
    lab, path, flt = _logs(uid, owner)[log_id]
    lines = [l for l in _tail(path) if l.strip() and (flt is None or flt.search(l))]
    return lab, path, lines[-n:]


_TS_RE = re.compile(r"^\[?(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})")


def _activity(r, owner, ndid, held, con):
    """Per-listener activity for the card (handoff item 7). Counts, list names and log result lines; never ids or links."""
    uid = r["uid"]
    out = {"added7": None, "lists": [], "lists_n": 0, "last": [], "logs": [], "nd": None}
    # songs added in 7 days: Navidrome's own created_at (file dates move whenever tags are written)
    if con is not None:
        try:
            since = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - 7 * 86400))
            from sonomill.core import ndread   # 21 Nov 2026 (listener isolation): count in this person's own library only
            lib, lib_args = ndread.lib_sql("", uid, con, own_only=True)   # shared collections are not songs they added
            paths = [str(p).replace("\\", "/") for (p,) in con.execute("select path from media_file where created_at > ? and" + lib,
                                                                         [since] + lib_args)]
            out["added7"] = sum(1 for p in paths if p.startswith(tuple(U.OWNER_FOLDERS))) if owner else len(paths)
        except Exception:
            pass
    if con is not None and ndid:
        try:
            rows = con.execute("select name, path from playlist where owner_id = ? order by name", (ndid,)).fetchall()
            out["lists_n"] = len(rows)
            if not owner:              # the owner's 30 lists are on their own phone already; a listener's are worth naming
                out["lists"] = [{"name": n, "kind": "mix" if (p or "") and "_playlists" in str(p) else "brain"} for n, p in rows][:40]
            u = con.execute("select last_login_at, last_access_at from user where id = ?", (ndid,)).fetchone()
            pl = con.execute("select client, max(last_seen) from player where user_id = ? group by client order by 2 desc limit 4", (ndid,)).fetchall()
            # 22 Nov 2026 (DX review): Navidrome's times carry their own offset (UTC without one); the rest of the dashboard shows this PC's local time
            out["nd"] = {"last_login": _local(u[0]) if u else None, "last_access": _local(u[1]) if u else None,
                         "players": [{"client": p[0] or "?", "last_seen": _local(p[1])} for p in pl]}
        except Exception:
            pass
    # last results, from the logs the wrappers already write
    want = ([("digest", re.compile(r"\] (digest|curator-apply)\[%s\]:" % re.escape(uid))),
             ("sync", re.compile(r"sources sync: %s\b|daily-mixes\.py \[%s\] exit" % (re.escape(uid), re.escape(uid))))]
            if not owner else [("digest", re.compile(r"\] curator-apply: |\] replaygain: ")), ("sync", re.compile(r"summary \|"))])
    for log_id, rx in want:
        _lab, path, _f = _logs(uid, owner)[log_id]
        hits = [l for l in _tail(path) if rx.search(l)][-2:]
        for h in hits:
            m = _TS_RE.search(h.lstrip("= "))
            out["last"].append({"log": log_id, "when": ("%s %s" % m.groups()) if m else "", "text": h.strip()[-200:]})
    out["logs"] = [{"id": k, "label": v[0], "exists": Path(v[1]).exists()} for k, v in _logs(uid, owner).items()]
    return out


_fl = {"t": 0.0, "v": None}


def _failed_row(fun):
    """Failed Navidrome logins in 24 h (handoff item 2), counts only, cached 5 min. funnelstat lives in C:\\navidrome."""
    if _fl["v"] is not None and time.time() - _fl["t"] < 300:
        f = _fl["v"]
    else:
        try:
            from sonomill.ops import funnelstat
            f = funnelstat.failed_logins()
        except Exception as e:
            f = {"error": type(e).__name__}
        _fl.update(t=time.time(), v=f)
    if f.get("error") == "FileNotFoundError":          # no docker command here: pipx, or Sonomill itself in a container
        return {"id": "logins", "level": "info", "name": "Failed logins (24 h)", "text": "not counted: Sonomill can't read Navidrome's log on this install"}
    if f.get("error"):
        return {"id": "logins", "level": "info", "name": "Failed logins (24 h)", "text": "unknown (%s)" % f["error"]}
    n = f["web"] + f["api"]
    warn = n >= 20 or f["lockouts"]
    return {"id": "logins", "level": "warn" if warn else "ok", "name": "Failed logins (24 h)",
            "text": "%d wrong password(s)%s%s" % (n, ", %d blocked by Navidrome's limiter" % f["lockouts"] if f["lockouts"] else "",
                                                ". If this keeps climbing, turn the public link off." if warn and fun.get("on") else "")}


def _nd(fresh=False):
    """Navidrome accounts and per-account play/playlist counts from a snapshot (ndread caches it; fresh: a new one)."""
    from sonomill.core import ndread
    con = ndread.connect(max_age=0, row_factory=None) if fresh else ndread.connect(row_factory=None)
    try:
        acc = {r[0]: {"login": r[1], "name": r[2], "admin": bool(r[3])} for r in con.execute("select id, user_name, name, is_admin from user")}
        from sonomill.listening import listenstats        # 30 Nov 2026: the same counts My music shows (C:\navidrome\listenstats.py)
        for uid_, n in listenstats.nd_counts(con).items():
            if uid_ in acc:
                acc[uid_].update(plays14=n["plays_14d"], plays7=n["plays_7d"], plays_all=n["plays_all"], last_play=n["last_play"])
        for uid_, n in con.execute("select owner_id, count(*) from playlist group by owner_id"):
            if uid_ in acc:
                acc[uid_]["playlists"] = n
        return acc
    finally:
        con.close()


def _health_lines():
    """feedhealth's per-listener rows (only produced while multi-user is on), cached 2 min."""
    if time.time() - _health["t"] < 120:
        return _health["v"]
    v = {}
    try:
        from sonomill.ops import feedhealth
        for r in feedhealth._user_checks():
            if str(r.get("key", "")).startswith("users:"):
                text = str(r.get("text") or "").removeprefix(r["key"][6:] + ": ")     # it stands on that person's own card
                v[r["key"][6:]] = {"level": r.get("level"), "text": text[:1].upper() + text[1:]}
    except Exception:
        pass
    _health.update(t=time.time(), v=v)
    return v


def _sharing_off():
    try:                                                    # 25 Dec 2026 (roadmap 78m): it can be changed in Settings, so ask Navidrome
        from sonomill.settings import ndserver
        v = ((ndserver._read() or {}).get("cfg") or {}).get("EnableSharing")
        if isinstance(v, bool):
            return not v
    except Exception:
        pass
    try:
        return bool(re.search(r'^\s*ND_ENABLESHARING:\s*"?(false|\$\{SONO_ND_ENABLESHARING:-false\})"?\s*$', (c.NAV / "docker-compose.yml").read_text(encoding="utf-8"), re.M))
    except OSError:
        return None


def _enforcing():
    """Is the running dashboard server new enough to enforce owner_device_ips (multi-user slice 8)?"""
    m = sys.modules.get("__main__")
    return bool(m and callable(getattr(m, "_owner_device_ips", None)))


def get():
    from sonomill.listening import listenstats
    raw = _raw()
    err = U.load_error()
    try:
        nd = _nd()
        nd_err = None
        # 21 Dec 2026 (onboarding testing, 17): an account linked or made a moment ago isn't in a 5-minute-old snapshot yet,
        # and People said "No Navidrome account" until the next one; take a fresh snapshot when a registered account is missing
        want = {r.get("nd_user_id") for r in (raw.get("users") or []) if isinstance(r, dict) and r.get("nd_user_id")}
        if want - set(nd):
            nd = _nd(fresh=True)
    except Exception as e:
        nd, nd_err = {}, str(e)[:160]
    try:
        from sonomill.fetch import sources as S
    except Exception:
        S = None
    health = _health_lines()
    try:
        from sonomill.core import ndread
        acon = ndread.connect(row_factory=None)
    except Exception:
        acon = None
    recs =[U._normalise(r, r.get("uid") == U.OWNER_UID) for r in (raw.get("users") or []) if isinstance(r, dict)] or [U.owner()]
    registered_nd = set()
    people = []
    try:
        from sonomill.fetch import ytwait
        youtube = ytwait.words()
    except Exception:
        youtube = ""
    for r in recs:
        uid, owner = r["uid"], r["uid"] == U.OWNER_UID
        try:
            ndid = U.nd_user_id(uid)
        except Exception:
            ndid = None
        registered_nd.add(ndid)
        a = nd.get(ndid) or {}
        srcs, held = [], set()
        for s in r.get("sources", []):
            m = S.meta(uid, s["id"]) if S else {}
            ids = S.membership(uid, s["id"]) if S else []
            held.update(ids)
            # 13 Dec 2026 (roadmap item 21): the owner's main and Gym counts come from the main sync, like the listener page;
            # a source never read shows no count instead of 0
            oc = S.owner_counts().get(s.get("role")) if S and owner and not S.managed(uid, s) and hasattr(S, "owner_counts") else None
            if oc:
                m = {"accepted": oc.get("read"), "count": oc.get("count")}
            srcs.append({"id": s["id"], "role": s.get("role"), "platform": s.get("platform"), "name": s.get("name") or "",
                         "has_link": bool(U.source_url(uid, s["id"])), "cookies": bool(s.get("cookies")) and owner,
                         "accepted": m.get("accepted"), "count": m.get("count", len(ids) or None),
                         # the owner's main and Gym are read by sync.ps1; everything else (owner extras too) by sources.py
                         "managed": (not S.managed(uid, s)) if S and hasattr(S, "managed") else owner})
        tokfile = U.dir(uid) / "receiver-token.txt" if not owner else None
        people.append({
            "uid": uid, "nd_id": ndid, "display": r.get("display") or uid, "role": r.get("role"), "owner": owner, "enabled": bool(r.get("enabled", True)),
            "features": r["features"], "budgets": r["budgets"], "delivery": r.get("delivery"), "sources": srcs,
            "songs": None if owner else len(held),
            # 23 Nov 2026 (UI-05): "held" counts playlist entries; this is how many of them are already downloaded
            "songs_on_disk": None if owner or not S else listenstats.on_disk(S, held),
            "account": {"found": bool(a), "login": a.get("login"), "admin": a.get("admin"), "plays14": a.get("plays14", 0), "plays7": a.get("plays7", 0), "plays_all": a.get("plays_all", 0),
                        "last_play": a.get("last_play"), "playlists": a.get("playlists", 0)},
            "token": None if owner else bool(U.secret(uid, "receiver_token")),
            "token_file": bool(tokfile and tokfile.exists()),
            "state_dir": str(U.state_dir(uid)) if (owner or U.multiuser()) else str(U.dir(uid)),
            "health": health.get(uid),
            "youtube": youtube if owner else "",      # 22 Dec 2026: why new songs wait, when YouTube asks for a sign-in
            "activity": _activity(r, owner, ndid, held, acon),
        })
    candidates = [{"login": v["login"], "name": v["name"]} for k, v in nd.items() if not v["admin"] and k not in registered_nd]
    devices = [str(x) for x in (raw.get("owner_device_ips") or [])]
    ts = _tailnet()
    others = [d for d in ts if not d["mine"]]
    on = U.multiuser()
    fun = _funnel()
    direct = _direct()
    checks = [
        _funnel_row(fun, has_tailscale=bool(ts)),
        _direct_row(direct),
        _failed_row(fun),
        {"id": "tailscale", "level": "info", "name": "Tailscale grant and share",
         "text": "Done in the Tailscale admin console (this PC cannot see it). %s" % (
             "%d device(s) from other tailnets can reach this PC." % len(others) if others else "No devices from other tailnets reach this PC yet.")},
        {"id": "sharing", "level": "ok" if _sharing_off() else "warn", "name": "Navidrome share links",
         "text": "off" if _sharing_off() else "on: anyone with a share link can play a song"},
        _devices_check(devices, _enforcing(), has_tailscale=bool(ts)),
        {"id": "pool", "level": "ok" if raw.get("owner_pool_rule") is True else "info", "name": "Your smart lists keep to your songs",
         "text": "on" if raw.get("owner_pool_rule") is True else "off"},
        {"id": "admins", "level": "ok" if sum(1 for v in nd.values() if v["admin"]) == 1 else "info", "name": "Admins",
         "text": "%d admin account(s) in Navidrome" % sum(1 for v in nd.values() if v["admin"])},
    ]
    setup = _setup(ts, fun, direct)
    checks = _for_setup(checks, setup)
    n_other = sum(1 for p in people if not p["owner"])
    status = "warn" if err or any(x["level"] in ("warn", "bad") for x in checks if x["id"] != "pool") and on else "ok"
    summary = ("multi-user ON, " if on else "multi-user off, ") + "%d other listener(s)" % n_other
    data = {
        "multiuser": on, "multiuser_raw": bool(raw.get("multiuser")), "env_override": os.environ.get("SONO_MULTIUSER") or None,
        "pool_rule": raw.get("owner_pool_rule") is True, "owner_state": raw.get("owner_state") or "legacy",
        "ramp": bool(raw.get("new_listener_ramp")), "hide_titles": raw.get("hide_listener_titles") is True,
        "devices": devices, "enforcing": _enforcing(), "tailnet": ts, "tailscale": bool(ts), "server_ip": U.sonopaths.TAILSCALE_IP,
        "people": people, "candidates": candidates, "nd_error": nd_err, "load_error": err,
        "features": feature_rows(),
        "budgets": [{"id": k, "label": v[0], "help": v[1], "min": v[2], "max": v[3]} for k, v in BUDGET_INFO.items()],
        "new_user": {"features": U.NEW_USER_FEATURES, "budgets": U.NEW_USER_BUDGETS},
        "checks": checks, "grant": GRANT % U.sonopaths.TAILSCALE_IP, "public_url": fun["url"], "setup": setup,
        "navidrome": _navidrome(),                     # 24 Dec 2026 (roadmap 78g): where Navidrome opens in a browser
        "listener_page": _listener_page(),             # 22 Dec 2026 (roadmap 65b): the link to the first sign-in's preview
        # 24 Nov 2026 (MU-08 DX check-back): the fast song path for the "Fast song path" box in Settings > Connections (port editable there).
        # No URL is sent: listeners use the Funnel address only.
        "direct": None if not direct.get("configured") else {
            "port": direct.get("port"), "local_port": direct.get("local_port"), "service": bool(direct.get("service")), "https_ok": bool(direct.get("https_ok")),
            "error": direct.get("error"), "cert_days": direct.get("cert_days"),
            "redirect": bool((direct.get("front") or {}).get("redirect")), "to_port": (direct.get("front") or {}).get("to_port"),
            "front_up": bool((direct.get("front") or {}).get("up")),
            "sync_age_min": round(direct["sync"]["age_min"], 1) if direct.get("sync") else None},
        # 22 Nov 2026 (one-step onboarding): the settings a listener turns on in their player app. The same app as in the
        # welcome message: config.json "players" "onboarding_player" (22 Dec 2026: this page always said AmpSonic)
        "player": _player(),
        "dash_port": _dash_port(),
        "min_password": getattr(_adm(), "MIN_PASSWORD", 12),
        # 14 Dec 2026 (item 27): waiting "Forgot password?" requests, approved or denied on Listeners > People
        "resets": _resets(),
        # 25 Dec 2026: requests nobody can approve (a mistyped name): the admin sees them, the browser that asked isn't told
        "resets_unmatched": _resets("unmatched_rows"),
    }
    alerts = [{"level": "warn", "text": "users.json was ignored: %s" % err}] if err else []
    alerts += reset_alerts(data["resets"], data["resets_unmatched"])
    return {"status": status, "summary": summary, "alerts": alerts, "data": data,
            "blocks": [{"type": "kv", "items": [["Multi-user", "on" if on else "off"], ["Other listeners", str(n_other)],
                                                 ["Dashboard devices", str(len(devices))]]}]}


def _player():
    """{app, rows} for the "Player app settings" table; app is "" when the welcome message names no app."""
    app, rows = _adm().player_setup()
    return {"app": "" if app.startswith("your ") else app,
            "rows": [{"setting": s, "value": v, "why": w, "must": m} for s, v, w, m in rows]}


def _dash_port():
    try:
        return int(os.environ.get("DASH_PORT") or 4540)
    except ValueError:
        return 4540


def reset_alerts(rows, unmatched=()):
    """18 Dec 2026: each waiting "Forgot password?" request is also a dashboard alert (the bell, Health and the search),
    so it shows even when no phone alerts (ntfy, webhook) are set up. It goes away once approved, denied or expired.
    25 Dec 2026: a request for a name without an account is listed too, until it is dismissed."""
    out = []
    for r in rows or []:
        if not r.get("id"):
            continue
        out.append({"key": "password-reset:%s" % r["id"], "level": "warn", "link": "#/listeners/people",
                    "text": "%s asked to reset their password from %s. Approve or deny it on Listeners > People.%s"
                            % (r.get("login") or "A listener", r.get("device") or "a device", " " + r["alert"] if r.get("alert") else "")})
    if unmatched:                                       # one line however many there are: a stranger can type names all day
        r = unmatched[0]
        out.append({"key": "password-reset:unmatched", "level": "info", "link": "#/listeners/people",
                    "text": "Someone asked for a password reset as \"%s\", but %s.%s" % (
                        r["login"], r["why"], " There are more like it on Listeners > People." if len(unmatched) > 1 else "")})
    return out


def _resets(rows="admin_rows"):
    try:
        import resetapi
        return getattr(resetapi, rows)()
    except Exception:
        return []


def _reset_act(action, body, ctx):
    """reset_approve / reset_deny {id}: a listener's "Forgot password?" request (item 27, dashboard/resetapi.py). Approving lets
    the browser that asked set a new password within 24 hours; nothing changes in Navidrome until it does."""
    import resetapi
    import resetreq as R
    rid = str(body.get("id") or "")
    if action == "reset_hide":                          # a name without an account: nothing to approve, only to take off the list
        R.hide(rid)
        return 200, {"ok": True, "message": "Taken off the list."}
    row = next((r for r in resetapi.admin_rows() if r["id"] == rid), None)
    if not row:
        raise _Bad("that request is no longer waiting")
    when = time.strftime("%a %d %b %H:%M", time.localtime(row["created"]))
    other = {"yes": " Their signed-in device said it was them.", "no": ""}.get(row.get("other_device") or "", "")
    if action == "reset_approve":
        ctx.need_confirm(body, "Approve the password reset for %s? It was asked on %s from %s.%s Only that browser can then set a "
                               "new password, within 24 hours; their other sessions on the listener page end when it does. "
                               "Approve only if you know it was them." % (row["login"], when, row["device"], other))
        R.approve(rid, ctx.user)
        ctx.log("users: password reset approved for %s by %s" % (row["login"], ctx.user))
        return 200, {"ok": True, "message": "Approved. %s can now set a new password on the browser they asked from." % row["login"]}
    ctx.need_confirm(body, "Deny the password reset for %s (asked on %s from %s)? Their password stays as it is." % (
        row["login"], when, row["device"]))
    R.deny(rid, ctx.user)
    ctx.log("users: password reset denied for %s by %s" % (row["login"], ctx.user))
    return 200, {"ok": True, "message": "Denied. Nothing changed for %s." % row["login"]}


# ------------------------------------------------------------------------------------------------------------ actions
class _Bad(Exception):
    pass


def _save_cfg(cfg, what):
    probs = U._problems([U._normalise(r, r.get("uid") == U.OWNER_UID) for r in cfg.get("users", [])])
    if probs:
        raise _Bad("; ".join(probs))
    _adm()._save(U.CONFIG, cfg, True, what)


def _find(cfg, uid):
    for r in cfg.get("users", []):
        if r.get("uid") == uid:
            return r
    raise _Bad("no listener %r" % uid)


def _empty_main(uid, rec, links):
    """21 Dec 2026 (onboarding testing, B): the owner's first playlist goes into the empty slot that library-sync reads (role
    "main"), whatever button added it, so it downloads from the next sync even with multi-user off. None when that slot already
    has a link, when this is not the owner, or on the original server's Windows tasks, where sync.ps1 reads its own link."""
    if uid != U.OWNER_UID or U.sonopaths.SCHEDULER == "windows":
        return None
    if "sources" not in rec:                     # a users.json without the owner's list: the built-in main and Gym slots
        rec["sources"] = [dict(x) for x in U._OWNER["sources"]]
    main = next((x for x in rec["sources"] if x.get("role") == "main"), None)
    return main if main is not None and not links.get(main.get("id")) else None


def _uid(body):
    uid = str(body.get("uid") or "")
    if not U.UID_RE.match(uid):
        raise _Bad("bad listener id")
    return uid


def _add_create(body, ctx):
    """Add someone in one step (22 Nov 2026): make their Navidrome account through the service admin, register them, and set
    up their own library, so the owner never opens Navidrome's Users page. The safety checks (users-admin.account_preflight)
    run before the confirmation and again just before the write; navidrome.db is backed up first. The password is generated
    here (or typed by the owner), passed to Navidrome in-process (never on a command line), returned once and never stored."""
    A = _adm()
    uid = _uid(body)
    if uid == U.OWNER_UID:
        raise _Bad("that id is yours; pick another short id")
    disp = str(body.get("display") or "").strip()[:40]
    login = str(body.get("nd_login") or "").strip().lower()
    link = str(body.get("youtube") or "").strip()
    name = str(body.get("name") or "").strip()[:80]
    pw_in = str(body.get("password") or "")
    if not disp or not login:
        raise _Bad("a display name and a login for them are needed")
    if not YT_RE.match(link):
        raise _Bad("use a YouTube playlist link like https://www.youtube.com/playlist?list=...")
    if pw_in and len(pw_in) < A.MIN_PASSWORD:
        raise _Bad("a password you choose needs at least %d characters (the login page is public); leave it empty to "
                   "generate one" % A.MIN_PASSWORD)
    if any(r.get("uid") == uid for r in _raw().get("users", [])):
        raise _Bad("%s is already a listener id; pick another short id" % uid)

    def ready():
        rows, api = A.account_preflight(login)
        bad = A.blocking(rows)
        if bad:
            raise _Bad("Not ready: " + "; ".join(r["text"] for r in bad))
        return api

    ready()
    ctx.need_confirm(body, "Create a Navidrome account for %s and add them as %s? 1) navidrome.db is backed up. 2) Account "
                           "'%s' is made as a normal user (not admin) with %s; it sees no music yet. 3) They are registered: "
                           "their YouTube playlist (read without your cookies), Daily mixes, Brain lists, Discovery, browser "
                           "listens and a receiver token. 4) Library %s (/listeners/%s) is created and granted to them alone; "
                           "your own account is reset to only your library if it has any other. The password is shown once on "
                           "the next screen. Nothing runs for them until multi-user is on."
                     % (disp, uid, login, "the password you typed" if pw_in else "a generated password", uid, uid))
    api = ready()                                     # again: Navidrome may have changed while the question was open
    try:
        bk = A.backup_ndb("add-%s" % uid)
    except Exception as e:
        raise _Bad("navidrome.db could not be backed up (%s); nothing was changed" % e)
    pw = pw_in or A.gen_password()
    try:
        nd, libs = A.create_account(api, login, disp, pw)
    except SystemExit as e:
        raise _Bad(str(e))
    except Exception as e:
        raise _Bad("Navidrome did not create the account (%s); nothing else changed" % e)
    ctx.log("users: created Navidrome account for %s (backup %s)" % (uid, Path(bk).name))     # never the password
    extra = {"password": pw, "login": login, "url": A.public_url(), "welcome": A.welcome_text(disp, login, pw), "uid": uid}
    args = ["users-admin.py", "add", "--uid", uid, "--display", disp, "--nd-id", nd, "--youtube", link] + (["--name", name] if name else [])
    code, lines = _run(args + ["--apply"], 60)
    ctx.log("users: add %s -> %s" % (uid, code))
    if code:
        return 200, dict(extra, ok=False, lines=lines, message=(
            "The Navidrome account '%s' was made, but registering %s failed (%s). Copy the password below first, then "
            "use 'They already have an account' and pick '%s' to finish.%s" % (login, disp, " ".join(lines[-1:]) or "see below", login,
            "" if not libs else " WARNING: Navidrome granted it library %s, so it can see that music until you finish." % libs)))
    lcode, llines = _run(["listener_library.py", "setup", uid, "--apply"], 90)
    ctx.log("users: library for %s -> %s" % (uid, lcode))
    if lcode:
        return 200, dict(extra, ok=False, lines=lines + llines, message=(
            "Added %s, but their own library is not set up yet (until it is, they see no music). Copy the password below, "
            "then press Set up their library on their card." % disp))
    return 200, dict(extra, ok=True, lines=lines + llines, message=(
        "Added %s: Navidrome account, registration and their own library are done%s. Send them the message below." % (
            disp, "" if not libs else " (Navidrome had granted the new account library %s; setup replaced that)" % libs)))


def _make_service(body, ctx):
    """26 Dec 2026: "Make it for me" beside the Service admin line of Add someone's safety checks (admin.make_service_admin)."""
    A = _adm()
    ctx.need_confirm(body, "Make an admin account for Sonomill in Navidrome? It's called sonomill-service, and Sonomill uses it to make accounts "
                           "and libraries for the people you add. Its password is generated and kept only in navidrome-service.key on "
                           "this server. Your own account stays as it is.")
    try:
        name = A.make_service_admin()
    except SystemExit as e:
        raise _Bad(str(e))
    except Exception as e:
        raise _Bad("Navidrome couldn't make the account (%s), so nothing changed. Check that it is running and try again." % type(e).__name__)
    ctx.log("users: service admin %s made in Navidrome" % name)
    return 200, {"ok": True, "message": "Done. Sonomill now has its own account, %s." % name}


def _link_me(body, ctx):
    """15 Dec 2026 (roadmap 44b, Get started step 1 "This is me"): link the Navidrome admin who is signed in to Owner (u1) and
    save that login for Sonomill's own jobs (navidrome-login.key), what set-nd-login.py does from a terminal. Through the
    Admin tab the account is always the signed-in one; only the dashboard on the server PC itself may name another. The
    password is checked against Navidrome first, never logged and never sent back. An Owner already linked to a different
    account is refused, so a second admin can't take Owner over."""
    from sonomill.accounts import login as N
    login = ctx.user if getattr(ctx, "proxied", False) else str(body.get("username") or "").strip()
    password = body.get("password")
    if not login or not isinstance(password, str) or not password:
        raise _Bad("type the password of your Navidrome account" if login else "type your Navidrome user name and password")
    url = U.sonopaths.NAVIDROME_URL
    state, acct = N.sign_in(url, login, password)
    if state == "down":
        raise _Bad("couldn't reach Navidrome at %s, so nothing was saved. Check that it is running." % url)
    if state != "ok":
        raise _Bad("Navidrome refused that password for %s, so nothing was saved." % login)
    nd = str(acct.get("id") or "")
    if not acct.get("isAdmin"):
        raise _Bad("%s isn't a Navidrome admin. Owner has to be the admin account you made first." % login)
    cfg = _raw()
    if not cfg:
        raise _Bad("users.json is missing or can't be read. Run `sonomill setup` again (or restart the Docker containers).")
    rec = _find(cfg, U.OWNER_UID)
    cur = str(rec.get("nd_user_id") or "")
    if cur and not cur.startswith("PASTE-") and cur != nd:
        raise _Bad("Owner is already linked to another Navidrome account, so nothing changed. Sign in with that account "
                   "to update the jobs' login.")
    other = next((r.get("uid") for r in cfg.get("users", []) if r.get("uid") != U.OWNER_UID and r.get("nd_user_id") == nd), None)
    if other:
        raise _Bad("%s is already the Navidrome account of listener %s, so it can't also be Owner." % (login, other))
    ctx.need_confirm(body, "Make %s the Owner and save its login for Sonomill's own jobs (syncing, playlists and the nightly "
                           "run)? The password is kept only in navidrome-login.key on this server." % login)
    N.save_key(login, password)
    if cur != nd:
        rec["nd_user_id"] = nd
        _save_cfg(cfg, "owner linked to %s (dashboard)" % login)
    ctx.log("users: owner linked to the Navidrome admin %s" % login)
    return 200, {"ok": True, "linked": True, "jobs_login": True,
                 "message": "Done. %s is the Owner, and Sonomill's jobs now sign in as %s." % (login, login)}


def _open_resets(nd_id):
    """This account's reset requests that are still open, or [] when they can't be read (a new password must work anyway)."""
    try:
        import resetreq as R
        return R.open_for(nd_id)
    except Exception:
        return []


def _asked(rows):
    """What the "New password" confirmation says when the person already asked for a reset (25 Dec 2026)."""
    if not rows:
        return ""
    r = rows[-1]
    when = time.strftime("%a %d %b %H:%M", time.localtime(r["created"]))
    if r["state"] == "waiting":
        return ("They asked for a reset themselves on %s, and it is still waiting. To let them pick their own password, go back and "
                "press Approve under Password resets instead. This closes their request. " % when)
    return "You approved the reset they asked for on %s, and they haven't used it yet. This closes it. " % when


def _close_resets(nd_id, ctx):
    try:
        import resetreq as R
        return R.close_for(nd_id, ctx.user)
    except Exception as e:
        ctx.log("users: the open reset request could not be closed (%s)" % type(e).__name__)
        return 0


def _act(action, body, ctx):
    if action == "make_service":
        return _make_service(body, ctx)
    if action == "link_me":
        return _link_me(body, ctx)
    if action in ("reset_approve", "reset_deny", "reset_hide"):
        import resetreq as R
        try:
            return _reset_act(action, body, ctx)
        except R.ResetError:
            raise _Bad("that request is no longer waiting")
        except ImportError:
            raise _Bad("forgot password isn't available on this dashboard")
    if action == "switch":
        key, on = body.get("key"), bool(body.get("on"))
        if key not in ("multiuser", "owner_pool_rule", "new_listener_ramp", "hide_listener_titles"):
            raise _Bad("unknown switch")
        cfg = _raw()
        if key == "multiuser" and on:
            # 21 Dec 2026 (onboarding testing, 5): only a tailnet has other devices to keep out; without Tailscale the dashboard
            # answers only on this computer and through the Admin tab's sign-in (the checklist row says "not needed")
            if not cfg.get("owner_device_ips") and _tailnet():
                raise _Bad("Set your own devices under Settings > Sign-in and security first, so only you can use the dashboard once others are on.")
            if not cfg.get("owner_pool_rule"):
                raise _Bad("Turn on 'Keep my music separate' first, so other listeners' songs stay out of your smart lists.")
        sentence = {("multiuser", True): "Switch multi-user ON? From the next runs, the sync, nightly digest and Monday Discovery also work for every enabled listener.",
                    ("multiuser", False): "Switch multi-user OFF? Every loop for other listeners stops at once; their songs stay protected and nothing is deleted.",
                    ("owner_pool_rule", True): "Keep your music separate? Your generated Mood lists get the 'only my folders' rule on their next run.",
                    ("owner_pool_rule", False): "Stop keeping your music separate? Your 8 hand-made smart lists keep their rule until you run nsp-pool.py --undo --apply.",
                    ("new_listener_ramp", True): "Start new listeners gently? For their first 3 days, at most 3 of their songs download per 8-minute run instead of 6.",
                    ("new_listener_ramp", False): "Stop the gentle start? New listeners download up to their normal number of songs per run from day one.",
                    # 20 Dec 2026 (roadmap 67)
                    ("hide_listener_titles", True): "Hide other listeners' song titles from admin pages? Library > Talk then shows only a count of their songs, and they can't be corrected there.",
                    ("hide_listener_titles", False): "Show other listeners' song titles on admin pages? Library > Talk lists and corrects every song on the server; listeners are told that admins can see their titles."}[(key, on)]
        ctx.need_confirm(body, sentence)
        cfg[key] = on
        _save_cfg(cfg, "%s %s (dashboard)" % (key, "on" if on else "off"))
        ctx.log("users: %s -> %s" % (key, on))
        label = {"multiuser": "Multi-user", "owner_pool_rule": "Keep my music separate", "new_listener_ramp": "Gentle start",
                 "hide_listener_titles": "Hide listeners' titles"}[key]
        return 200, {"ok": True, "message": "%s is now %s" % (label, "on" if on else "off")}

    if action == "set_port":
        # 24 Nov 2026 (MU-08 DX check-back): the outside port the ISP granted (router, PCP row, External Port). Runs
        # publicpath.py --set-port in a child process (always the current code): it rewrites C:\caddy\public-port.txt in place
        # (keeps Caddy's read access), checks the port from outside, re-syncs the redirect and reports in one sentence.
        try:
            n = int(str(body.get("port", "")).strip())
        except ValueError:
            raise _Bad("Type the External Port number from the router's PCP row (digits only).")
        if not 1024 <= n <= 65535:
            raise _Bad("Port %d is outside 1024-65535; read External Port again in the router's PCP row." % n)
        cur = _pp().port()
        if n == cur:
            raise _Bad("Port %d is already saved. If songs still do not go direct, check the Fast song path line above." % n)
        ctx.need_confirm(body, "Save outside port %d (was %d)? Songs are redirected to it at once if it answers from outside; "
                               "until then they keep playing through Funnel. Listeners need no change." % (n, cur))
        code, lines = _run(["publicpath.py", "--set-port", str(n), "--json"], timeout=60)
        try:
            r = json.loads(lines[-1])
        except (IndexError, ValueError):
            raise _Bad("the port check gave no answer: %s" % " ".join(lines[-2:])[:300])
        _dir.update(t=0.0, v=None)                       # show the new state on the next refresh
        ctx.log("direct path: outside port %s -> %d (%s)" % (cur, n, "ok" if r.get("ok") else "saved, checks failing"))
        if not r.get("saved"):
            raise _Bad(r.get("message") or "not saved")
        return 200, {"ok": bool(r.get("ok")), "message": r.get("message") or "saved"}

    if action == "devices":
        ips = [str(x).strip() for x in (body.get("ips") or []) if str(x).strip()]
        A = _adm()
        bad = [ip for ip in ips if not A.IP_RE.match(ip)]
        if bad:
            raise _Bad("not tailnet addresses: %s" % ", ".join(bad))
        if ips and ctx.is_tailnet and not ctx.is_local and ctx.client not in ips:
            raise _Bad("The device you are using (%s) is not in the list; saving would lock you out of the dashboard." % ctx.client)
        ctx.need_confirm(body, ("Allow only these %d device(s) to use the dashboard? This PC always works." % len(ips))
                         if ips else "Trust every device on the tailnet again (anyone you share this PC with included, unless Tailscale blocks the port)?")
        cfg = _raw()
        cfg["owner_device_ips"] = ips
        _save_cfg(cfg, "%d owner device(s) (dashboard)" % len(ips))
        ctx.log("users: owner_device_ips -> %d" % len(ips))
        return 200, {"ok": True, "message": "Saved %d device(s). The dashboard applies it within a minute%s." % (
            len(ips), "" if _enforcing() else " after its next restart")}

    if action == "update":
        uid = _uid(body)
        cfg = _raw()
        rec = _find(cfg, uid)
        owner = uid == U.OWNER_UID
        changes = []
        if "display" in body:
            d = str(body["display"]).strip()[:40]
            if not d:
                raise _Bad("the display name cannot be empty")
            if d != rec.get("display"):
                rec["display"] = d; changes.append("name")
        if owner and any(k in body for k in ("enabled", "features", "budgets")):
            raise _Bad("Your own record keeps today's features and budgets; change them in users.py if you ever need to.")
        if "enabled" in body and bool(body["enabled"]) != rec.get("enabled", True):
            rec["enabled"] = bool(body["enabled"]); changes.append("enabled" if rec["enabled"] else "paused")
        if isinstance(body.get("features"), dict):
            feats = dict(U.NEW_USER_FEATURES, **(rec.get("features") or {}))
            for f, v in body["features"].items():
                if f not in U.FEATURES:
                    raise _Bad("unknown feature %s" % f)
                if f in OWNER_ONLY and v:
                    raise _Bad("%s is owner only" % FEATURE_INFO[f][0])
                if bool(v) != bool(feats.get(f)):
                    feats[f] = bool(v); changes.append(f)
            rec["features"] = feats
        if isinstance(body.get("budgets"), dict):
            b = dict(U.NEW_USER_BUDGETS, **(rec.get("budgets") or {}))
            for k, v in body["budgets"].items():
                if k not in BUDGET_INFO:
                    raise _Bad("unknown budget %s" % k)
                if v in (None, ""):
                    v = None
                else:
                    try:
                        v = int(v)
                    except (TypeError, ValueError):
                        raise _Bad("%s must be a whole number" % BUDGET_INFO[k][0])
                    lo, hi = BUDGET_INFO[k][2], BUDGET_INFO[k][3]
                    if not lo <= v <= hi:
                        raise _Bad("%s must be between %d and %d" % (BUDGET_INFO[k][0], lo, hi))
                if v != b.get(k):
                    b[k] = v; changes.append(k)
            rec["budgets"] = b
        if not changes:
            return 200, {"ok": True, "message": "Nothing changed."}
        ctx.need_confirm(body, "Save %s for %s (%s)?" % (", ".join(changes), rec.get("display") or uid, uid))
        _save_cfg(cfg, "update %s: %s (dashboard)" % (uid, ", ".join(changes)))
        ctx.log("users: update %s %s" % (uid, ",".join(changes)))
        return 200, {"ok": True, "message": "Saved for %s; the next runs use it." % (rec.get("display") or uid)}

    if action == "preflight":
        # 22 Nov 2026 (one-step onboarding): read-only safety checks for Add someone (users-admin.account_preflight)
        login = body.get("nd_login")
        login = str(login).strip().lower() if login else None
        try:
            rows, _api = _adm().account_preflight(login)
        except Exception as e:
            rows = [{"ok": False, "code": "SERVICE_LOGIN", "text": "checks could not run (%s)" % type(e).__name__, "block": True}]
        return 200, {"ok": not _adm().blocking(rows), "rows": rows,
                     "message": "Ready to create an account" if not _adm().blocking(rows) else "Fix the red lines first"}

    if action == "add" and body.get("create"):
        return _add_create(body, ctx)

    if action in ("password", "welcome"):
        uid = _uid(body)
        if uid == U.OWNER_UID:
            raise _Bad("this is for listeners; change your own password in Navidrome")
        try:
            rec = U.get(uid)
        except KeyError:
            raise _Bad("no listener %r" % uid)
        A = _adm()
        rows, api = A.account_preflight(None)
        if A.blocking(rows):
            raise _Bad("; ".join(r["text"] for r in A.blocking(rows)))
        login = next((x.get("userName") for x in api.users() if x.get("id") == rec.get("nd_user_id")), None)
        if not login:
            raise _Bad("their Navidrome account was not found")
        disp = rec.get("display") or uid
        if action == "welcome":                     # read-only: the setup message again, without a password
            return 200, {"ok": True, "message": "Setup message for %s" % disp, "welcome": A.welcome_text(disp, login),
                         "login": login, "url": A.public_url()}
        ctx.need_confirm(body, _asked(_open_resets(rec["nd_user_id"])) +
                               "Give %s (%s) a new Navidrome password? The old one stops working at once, so their apps "
                               "need the new one. navidrome.db is backed up first; the password is shown once, here." % (disp, login))
        try:
            bk = A.backup_ndb("password-%s" % uid)
            pw = A.gen_password()
            A.set_password(api, rec["nd_user_id"], pw)
        except SystemExit as e:
            raise _Bad(str(e))
        except Exception as e:
            raise _Bad("could not set the password (%s); nothing else changed" % e)
        closed = _close_resets(rec["nd_user_id"], ctx)      # 25 Dec 2026: else their sign-in page kept waiting for an approval
        ctx.log("users: new password for %s (backup %s)%s" % (uid, Path(bk).name,     # the password itself is never logged
                                                             "; their reset request was closed" if closed else ""))
        return 200, {"ok": True, "message": "New password set for %s. Copy it now: it is not stored anywhere.%s" % (
                         disp, " Their reset request is closed, and their sign-in page asks for this password." if closed else ""),
                     "password": pw, "login": login, "url": A.public_url(), "welcome": A.welcome_text(disp, login, pw)}

    if action == "add":
        uid = _uid(body)
        disp = str(body.get("display") or "").strip()[:40]
        login = str(body.get("nd_login") or "").strip()
        link = str(body.get("youtube") or "").strip()
        name = str(body.get("name") or "").strip()[:80]
        if not disp or not login:
            raise _Bad("a display name and their Navidrome login are needed")
        if not YT_RE.match(link):
            raise _Bad("use a YouTube playlist link like https://www.youtube.com/playlist?list=...")
        args = ["users-admin.py", "add", "--uid", uid, "--display", disp, "--nd-login", login, "--youtube", link] + (["--name", name] if name else [])
        if body.get("confirmed") is not True:
            code, lines = _run(args, 60)
            if code:
                raise _Bad(" ".join(lines[-2:]) or "adding them failed")
            # 22 Nov 2026 (review fix): name the Navidrome changes the library step makes (listener_library.py setup)
            ctx.need_confirm(body, "Add %s as %s? Their playlist is read without your cookies, they get Daily mixes, Brain lists, "
                                   "Discovery and browser listens, and a receiver token is made for them. In Navidrome this also "
                                   "creates library %s (/listeners/%s), grants their account only that library, and resets your "
                                   "own account to only your library if it has any other. Nothing runs for them until multi-user "
                                   "is on." % (disp, uid, uid, uid))
        code, lines = _run(args + ["--apply"], 60)
        ctx.log("users: add %s -> %s" % (uid, code))
        if code:
            raise _Bad(" ".join(lines[-2:]) or "adding them failed")
        # 21 Nov 2026 (listener isolation): their own Navidrome library, granted to them alone, so they never see yours
        lcode, llines = _run(["listener_library.py", "setup", uid, "--apply"], 90)
        ctx.log("users: library for %s -> %s" % (uid, lcode))
        if lcode:
            return 200, {"ok": False, "lines": lines + llines,
                         "message": "Added %s, but their own library could not be set up yet: press Set up their library on their "
                                    "card (or run python listener_library.py setup %s --apply) before they sign in." % (disp, uid)}
        return 200, {"ok": True, "message": "Added %s with their own library. Next: Check, then pass on their token." % disp,
                     "lines": lines + llines}

    if action == "add_source":
        # 21 Nov 2026: a listener can have several YouTube playlists (sources.py reads each one, writes each as its own list
        # under library\_playlists\<uid>\, and listener_library.py mirrors it into their own library).
        # 25 Nov 2026: the owner can add extras too (role "extra", read by sources.py with the owner's cookies, songs into
        # FULL PLAYLIST V2, list file "YouTube - <name>.m3u8" in the library root). Main and Gym stay sync.ps1's.
        uid = _uid(body)
        owner = uid == U.OWNER_UID
        import sonopaths
        from sonomill.fetch import sources as S
        if not hasattr(S, "mirror_name"):           # the server still holds the sources.py from before 25 Nov 2026
            raise _Bad("restart the Navidrome Dashboard task first: it still runs the old sources.py")
        link = str(body.get("youtube") or "").strip()
        if not YT_RE.match(link):
            if re.match(r"^https://open\.spotify\.com/", link):      # 23 Dec 2026 (roadmap 52 step 2)
                raise _Bad("a Spotify link can't be read directly. Copy the playlist to YouTube Music for free, then add the "
                           "copy's link. The steps are on the listener page: You > Your source playlists > Spotify")
            raise _Bad("use a YouTube playlist link like https://www.youtube.com/playlist?list=...")
        cfg = _raw()
        rec = _find(cfg, uid)
        A = _adm()
        sec = A._load(U.SECRETS)
        links = (sec.get(uid) or {}).get("sources") or {}
        if _list_id(link) in {_list_id(v) for v in links.values()}:
            raise _Bad("%s already has this playlist" % (rec.get("display") or uid))
        name = re.sub(r"\s+", " ", str(body.get("name") or "").strip())[:60]
        slot = _empty_main(uid, rec, links)
        if slot is not None:
            name = name or slot.get("name") or "My playlist"
            ctx.need_confirm(body, "Add the playlist '%s'? From the next 8-minute sync its songs download into your library, "
                                   "and it shows up in your app as '%s'." % (name, S.list_name(uid, dict(slot, name=name))))
            sec.setdefault(uid, {}).setdefault("sources", {})[slot["id"]] = link
            A._save(U.SECRETS, sec, True, "source %s for %s (dashboard)" % (slot["id"], uid))
            slot["name"] = name
            _save_cfg(cfg, "first playlist for %s (dashboard)" % uid)
            ctx.log("users: first playlist %s/%s" % (uid, slot["id"]))
            return 200, {"ok": True, "message": "Added '%s'. Its songs start arriving with the next sync." % name}
        srcs = rec.setdefault("sources", [])
        if not name:
            name = "YouTube %d" % (len(srcs) + 1)
        fname = S.mirror_name(uid, name).lower()
        if fname in {S.mirror_name(uid, s.get("name") or "YouTube - %s" % s["id"]).lower() for s in srcs}:
            raise _Bad("%s already has a list called %s; pick another name" % (rec.get("display") or uid, name))
        used = {s.get("id") for s in srcs}
        n = 2
        while "p%d" % n in used:
            n += 1
        sid = "p%d" % n
        shown = S.mirror_name(uid, name, sid)
        if owner and any(f.stem.lower() == shown.lower() for f in sonopaths.LIB.glob("*.m3u8")):
            raise _Bad("a list file called %s already exists in your library; pick another name" % shown)
        if owner:
            ctx.need_confirm(body, "Add the playlist '%s' to your sources? From the next 8-minute syncs it is read with your cookies "
                                   "(a few songs per run), its songs download into %s, and it shows up in your app as "
                                   "'%s'. Prune keeps its songs." % (name, sonopaths.MAIN_NAME, shown))
        else:
            ctx.need_confirm(body, "Add the playlist '%s' to %s? From the next 8-minute sync it is read without your cookies, "
                                   "its songs download into their library (sharing their download budget and song cap), and it shows "
                                   "up for them as its own list. It must be public or unlisted, with at least one song in it."
                             % (name, rec.get("display") or uid))
        sec.setdefault(uid, {}).setdefault("sources", {})[sid] = link     # the link first, so a source never exists without one
        A._save(U.SECRETS, sec, True, "source %s for %s (dashboard)" % (sid, uid))
        srcs.append({"platform": "youtube", "id": sid, "role": "extra", "cookies": owner, "name": name})
        _save_cfg(cfg, "add source %s for %s (dashboard)" % (sid, uid))
        ctx.log("users: add source %s/%s" % (uid, sid))
        if owner:
            return 200, {"ok": True, "message": "Added '%s'. Its songs arrive over the next syncs." % name}
        return 200, {"ok": True, "message": "Added '%s' for %s. Press Preview playlist read to see what the next sync will take."
                     % (name, rec.get("display") or uid)}

    if action == "remove_source":
        uid = _uid(body)
        sid = str(body.get("sid") or "")
        cfg = _raw()
        rec = _find(cfg, uid)
        src = next((s for s in rec.get("sources", []) if s.get("id") == sid), None)
        if not src:
            raise _Bad("no playlist %r for %s" % (sid, uid))
        if uid == U.OWNER_UID and src.get("role") in ("main", "gym") and U.sonopaths.SCHEDULER == "windows":
            # 30 Nov 2026: removable too. sync.ps1 asks sources.py owner-roles each run and stops reading a removed one.
            from sonoweb import mydash
            ctx.need_confirm(body, mydash.remove_question(uid, src))
        else:
            ctx.need_confirm(body, "Stop reading '%s' for %s? Its list stays in their app as it is now. Songs that only this "
                                   "playlist held become prune candidates, removed only if you later approve a prune dry run."
                             % (src.get("name") or sid, rec.get("display") or uid))
        rec["sources"] = [s for s in rec["sources"] if s.get("id") != sid]
        _save_cfg(cfg, "remove source %s for %s (dashboard)" % (sid, uid))
        A = _adm()
        sec = A._load(U.SECRETS)
        (sec.get(uid) or {}).get("sources", {}).pop(sid, None)
        A._save(U.SECRETS, sec, True, "drop source %s for %s (dashboard)" % (sid, uid))
        ctx.log("users: remove source %s/%s" % (uid, sid))
        return 200, {"ok": True, "message": "Stopped reading '%s'." % (src.get("name") or sid)}

    if action == "link":
        uid = _uid(body)
        link = str(body.get("youtube") or "").strip()
        if not YT_RE.match(link):
            raise _Bad("use a YouTube playlist link like https://www.youtube.com/playlist?list=...")
        cfg = _raw()
        rec = _find(cfg, uid)
        sid = str(body.get("sid") or "") or (rec.get("sources") or [{"id": "main"}])[0]["id"]
        if sid not in {s.get("id") for s in rec.get("sources", [])}:
            raise _Bad("no playlist %r for %s" % (sid, uid))
        src = next(s for s in rec["sources"] if s.get("id") == sid)
        if uid == U.OWNER_UID and src.get("role") in ("main", "gym") and U.sonopaths.SCHEDULER == "windows":
            # BUG-08 (7 Dec 2026): with the Windows scheduled tasks, sync.ps1 reads the owner's main and Gym links from its own
            # $Playlist / $GymPlaylist lines, so a link saved here would report success and change nothing.
            raise _Bad("this server's main and Gym links are read by sync.ps1 (Windows scheduled tasks): change $Playlist or "
                       "$GymPlaylist at the top of sync.ps1. With the built-in scheduler they are set here.")
        A = _adm()
        sec = A._load(U.SECRETS)
        shown = src.get("name") or rec.get("display") or uid
        if ((sec.get(uid) or {}).get("sources") or {}).get(sid):
            ctx.need_confirm(body, "Replace the '%s' playlist link? If the new playlist is much shorter than the old one, Sonomill "
                                   "waits for a second read with the same songs before it uses it. That stops a bad read from emptying "
                                   "your list." % shown)
        else:                                    # 21 Dec 2026 (onboarding testing, 13): nothing to replace yet
            ctx.need_confirm(body, "Use this playlist for '%s'? Its songs start downloading with the next sync." % shown)
        sec.setdefault(uid, {}).setdefault("sources", {})[sid] = link
        A._save(U.SECRETS, sec, True, "link for %s (dashboard)" % uid)
        ctx.log("users: link %s" % uid)
        return 200, {"ok": True, "message": "Link saved for %s." % (rec.get("display") or uid)}

    if action == "check":
        uid = _uid(body)
        code, lines = _run(["users-admin.py", "check", uid] + (["--read"] if body.get("read") else []), 150)
        return 200, {"ok": code == 0, "message": "All checks passed" if code == 0 else "Some checks failed", "lines": lines}

    if action == "library":
        # 22 Nov 2026 (review fix): retry the library step of Add (listener_library.py setup), which is safe to repeat:
        # an existing library and correct grants are left as they are. Dry run first; its plan is the confirm sentence.
        uid = _uid(body)
        if uid == U.OWNER_UID:
            raise _Bad("your own library is /music; setup is for listeners")
        args = ["listener_library.py", "setup", uid]
        if body.get("confirmed") is not True:
            code, lines = _run(args, 90)
            if code:
                raise _Bad(" ".join(lines[-2:]) or "listener_library.py setup dry run failed")
            ctx.need_confirm(body, "Set up %s's own Navidrome library? Plan: %s." % (uid, "; ".join(lines[-4:]) or "no change"))
        code, lines = _run(args + ["--apply"], 90)
        ctx.log("users: library for %s -> %s" % (uid, code))
        if code:
            raise _Bad(" ".join(lines[-2:]) or "listener_library.py setup failed")
        return 200, {"ok": True, "message": "Library set up for %s. Next: Check setup." % uid, "lines": lines}

    if action == "preview":
        uid = _uid(body)
        if uid == U.OWNER_UID:
            raise _Bad("your own playlists are read by the main playlist sync, not this preview")
        code, lines = _run(["sources.py", "refresh", "--uid", uid, "--dry-run"], 150)
        return 200, {"ok": code == 0, "message": "Dry run of their playlist read (nothing saved)", "lines": lines}

    if action == "token":
        uid = _uid(body)
        if uid == U.OWNER_UID:
            raise _Bad("your own steps are on your listener page, under You")
        tok = U.secret(uid, "receiver_token")
        if not tok:
            raise _Bad("%s has no token for browser plays" % uid)
        ctx.need_confirm(body, "Show %s's own token on this screen? It works like a password for their plays, so send it to them privately." % uid)
        ctx.log("users: token shown for %s" % uid)          # the token itself is never logged
        # the public URL only once the owner has published the receiver under /listen (docs/PUBLIC_LISTENS_PROPOSAL.md)
        url, note = _plays_url()
        return 200, {"ok": True, "message": "Setup steps ready", "token": tok, "url": url, "url_note": note}

    if action == "log":                     # read-only: the last lines of one of the fixed logs in _logs()
        uid = _uid(body)
        try:
            U.get(uid)
        except KeyError:
            raise _Bad("no listener %r" % uid)
        lid = str(body.get("log") or "")
        if lid not in _logs(uid, uid == U.OWNER_UID):
            raise _Bad("unknown log")
        lab, path, lines = _log_lines(uid, uid == U.OWNER_UID, lid)
        return 200, {"ok": True, "message": "%s: last %d line(s) of %s" % (lab, len(lines), Path(path).name) if lines
                     else "%s: nothing yet (%s)" % (lab, Path(path).name), "lines": lines}

    if action == "forget_token_file":
        uid = _uid(body)
        f = U.dir(uid) / "receiver-token.txt"
        if not f.exists():
            return 200, {"ok": True, "message": "No token file to remove."}
        ctx.need_confirm(body, "Delete %s? The token keeps working; it stays only in users.secrets.json." % f)
        f.unlink()
        ctx.log("users: token file removed for %s" % uid)
        return 200, {"ok": True, "message": "Token file removed."}

    if action == "remove":
        uid = _uid(body)
        if uid == U.OWNER_UID:
            raise _Bad("the owner cannot be removed")
        ctx.need_confirm(body, "Remove %s from Sonomill? Their link and token are dropped. Their songs stay until you approve a prune "
                               "dry run, and their Navidrome account and Tailscale share are yours to remove." % uid)
        code, lines = _run(["users-admin.py", "remove", uid, "--apply"], 60)
        ctx.log("users: remove %s -> %s" % (uid, code))
        if code:
            raise _Bad(" ".join(lines[-2:]) or "remove failed")
        return 200, {"ok": True, "message": "Removed %s." % uid, "lines": lines}

    return 404, {"error": "unknown action"}


def act(action, body, ctx):
    try:
        return _act(action, body, ctx)
    except _Bad as e:
        return 400, {"error": str(e)}
    except SystemExit as e:
        return 400, {"error": str(e)}
