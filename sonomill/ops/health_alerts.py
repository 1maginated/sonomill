#!/usr/bin/env python3
r"""sonomill/ops/health_alerts.py, was health_alerts.py (2 Dec 2026) - tell the admin when something breaks, without them opening the dashboard.

Every run (the scheduler's "health-alerts" job, every 10 minutes):
  1. Calls the check-in address (Settings > Services and keys > "Check-in address", e.g. healthchecks.io or an Uptime Kuma push
     monitor). This is first and needs nothing else to work: when the machine, Docker or the scheduler is down, the calls stop
     and THAT service alerts you. Nothing running on a dead machine can.
  2. Runs the same health checks as the dashboard's System > Backups list (feedhealth.py: jobs, listen receiver, Navidrome's
     database backup, Sonomill's own backup, disk space ...).
  3. Sends one push per check that turns warn or bad, again when it changes or after "repeat_hours", and one "fixed" message
     when it recovers. Targets: ntfy (free phone app, Settings > Services and keys > "Phone alerts (ntfy)") and/or a Discord,
     Slack or other JSON webhook ("Alert webhook"). With neither set, only the check-in runs.

Settings (config.json "alerts", all optional): {"enabled": true, "min_level": "warn" | "bad", "repeat_hours": 24,
"quiet": ["feed:deps"], "checks": {"feed:deps": "off", "feed:tasks": "warn", "users:*": "bad"}} - "quiet" lists check keys
never sent (older setting, still read); "checks" (14 Dec 2026, roadmap item 39) sets each check on its own: "off", "warn"
(warnings and problems) or "bad" (problems only). A check left out follows "min_level". Settings > Alerts edits all of this.
  python -m sonomill.ops.health_alerts            one run (what the scheduler does)
  python -m sonomill.ops.health_alerts --test     send a test message to every target
  python -m sonomill.ops.health_alerts --dry-run  show what would be sent, send nothing, keep the state
State: digest/alerts-state.json (what was last sent, so nothing repeats every 10 minutes). Check text only: no song titles,
listener names or addresses leave this machine beyond what the check lines themselves say.
"""
import sonomill.ops  # noqa: F401,E402  (puts the app folder on the import path for sonopaths)
import sonopaths  # noqa: E402

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from sonomill.core.durable import replace_retry  # noqa: E402

HERE = Path(str(sonopaths.NAV))
STATE = HERE / "digest" / "alerts-state.json"
# 15 Dec 2026: what happened to the last message each target was sent, so the dashboard can say "the last alert reached ntfy
# 2 h ago" or "the last one failed" instead of only "an address is set". Its own file, because main() rewrites STATE whole.
DELIVERY = HERE / "digest" / "alerts-delivery.json"
DEFAULTS = {"enabled": True, "min_level": "warn", "repeat_hours": 24, "quiet": [], "checks": {}}
CHOICES = ("off", "warn", "bad")
# Every check that can send a push, for Settings > Alerts (key, name, what it watches). A key ending in "*" covers every
# check whose key starts with the part before it and that has no entry of its own (users:* = one row per listener).
CATALOG = [
    ("feed:tasks", "Scheduled jobs", "A job failed, or the scheduler stopped writing its heartbeat."),
    ("feed:backup", "Sonomill backup", "Sonomill's own nightly backup is missing, old or failed its check."),
    ("feed:nd-backup", "Navidrome database backup", "Navidrome's own database backup is older than 26 hours."),
    ("feed:cloud-backup", "Google Drive backup", "The copy to Google Drive hasn't run or is old."),
    ("feed:drive-upload", "Google Drive uploads", "Changes are waiting a long time to upload to Google Drive."),
    ("feed:system-disk", "System drive space", "The drive Windows or the system runs from is getting full."),
    ("disk:guard", "Storage guard", "A drive fell under its floor, so jobs that write there are held back."),
    ("feed:receiver", "Browser listens", "The listen receiver doesn't answer, so YouTube listens are lost."),
    ("feed:poller", "Player starts", "The Now Playing poll stopped, so song starts aren't recorded."),
    ("feed:plugin", "Navidrome plugin", "No song start from the Navidrome plugin for a while."),
    ("feed:alerts", "Alert delivery", "The last alert or check-in didn't go through, or the job that sends alerts isn't running."),
    ("feed:discovery", "Discovery", "The weekly Discovery run failed or found nothing."),
    ("feed:youtube", "YouTube downloads", "YouTube asks this connection to sign in, so new songs wait."),
    ("feed:taste", "Taste sources", "Last.fm, ListenBrainz, MyAnimeList or AniList of a listener isn't being read."),
    ("feed:old-copies", "Old script copies", "A task or the music folder uses an old copy of a Sonomill script, which updates don't reach."),
    ("feed:lost-files", "Missing job files", "A scheduled job on this computer needs a file that is gone."),
    ("better:copies", "Better copies", "Songs that got a better file by themselves overnight: a quiet message, nothing is wrong."),
    ("feed:deps", "Dependencies", "A program Sonomill needs is missing or not at the pinned version."),
    ("feed:public", "Public link", "The public Navidrome link (Tailscale Funnel) is down."),
    ("feed:direct", "Direct link", "The direct listener link (router, DuckDNS, Caddy) is down."),
    ("users:isolation", "Listener libraries", "Listeners' libraries are not kept apart as they should be."),
    ("users:dashboard", "Dashboard access", "Multi-user is on but no owner device is set."),
    ("users:space", "Listener downloads", "Listeners' download space is running out."),
    ("users:registry", "Listener list", "The listener list can't be read."),
    ("users:*", "Each listener", "A listener's own feeds or playlists stopped working."),
    ("alerts:checks", "The health checks themselves", "The health checks crashed, so nothing else could be checked."),
]
_NAMED = {k for k, _n, _w in CATALOG if not k.endswith("*")}
RANK = {"ok": 0, "info": 0, "warn": 1, "bad": 2}
UA = "Sonomill-alerts/0.1"


def settings():
    try:
        with open(sonopaths.CONFIG_FILE, encoding="utf-8-sig") as f:
            a = json.load(f).get("alerts") or {}
    except (OSError, ValueError, AttributeError):
        a = {}
    return dict(DEFAULTS, **{k: v for k, v in a.items() if k in DEFAULTS})


def choice(key, cfg):
    """What the owner chose for one check: "off", "warn" or "bad". Order: the check's own entry in "checks", then "quiet"
    (off), then a "prefix*" entry (only for checks with no catalog row of their own), then "min_level"."""
    checks = cfg.get("checks") if isinstance(cfg.get("checks"), dict) else {}
    own = checks.get(key)
    if own in CHOICES:
        return own
    if key in set(cfg.get("quiet") or []):
        return "off"
    if key not in _NAMED:
        best = None
        for pat, v in checks.items():
            if pat.endswith("*") and key.startswith(pat[:-1]) and v in CHOICES and (best is None or len(pat) > len(best[0])):
                best = (pat, v)
        if best:
            return best[1]
    return "bad" if cfg.get("min_level") == "bad" else "warn"


def allowed(key, level, cfg=None):
    """True when a push for check `key` at `level` should go out. An "ok" (fixed) message goes out whenever the check is on.
    For alerts sent outside the health-alerts run (the storage guard), so they follow the same choices."""
    cfg = settings() if cfg is None else cfg
    if not cfg.get("enabled", True):
        return False
    c = choice(key, cfg)
    if c == "off":
        return False
    return level == "ok" or RANK.get(level, 0) >= RANK[c]


def check_choices(changes):
    """(clean, checks, errors) for a Settings > Alerts change. changes may hold "enabled" (bool), "min_level" ("warn" or
    "bad"), "repeat_hours" (1 to 168) and "checks" ({key: "off" | "warn" | "bad" | "default"}); "default" removes the
    check's own entry (and takes it out of "quiet"). Writes nothing."""
    errors, clean = [], {}
    if "enabled" in changes:
        if not isinstance(changes["enabled"], bool):
            errors.append("enabled must be true or false.")
        clean["enabled"] = changes["enabled"]
    if "min_level" in changes:
        if changes["min_level"] not in ("warn", "bad"):
            errors.append("The usual level must be warn or bad.")
        clean["min_level"] = changes["min_level"]
    if "repeat_hours" in changes:
        try:
            h = float(changes["repeat_hours"])
            if not 1 <= h <= 168:
                raise ValueError
            clean["repeat_hours"] = int(h) if h == int(h) else h
        except (TypeError, ValueError):
            errors.append("Reminders must come every 1 to 168 hours.")
    checks = changes.get("checks") or {}
    if not isinstance(checks, dict):
        errors.append("checks must be a list of check choices.")
        checks = {}
    keys = {k for k, _n, _w in CATALOG}
    for k, v in checks.items():
        if k not in keys and not any(p.endswith("*") and k.startswith(p[:-1]) for p in keys):
            errors.append("%s is not a check." % k)
        elif v not in CHOICES + ("default",):
            errors.append("%s: choose off, warn, bad or default." % k)
    for k in changes:
        if k not in ("enabled", "min_level", "repeat_hours", "checks"):
            errors.append("%s can't be changed here." % k)
    return clean, checks, errors


def save_choices(changes, path=None):
    """Write a Settings > Alerts change into config.json "alerts" (see check_choices). Returns a list of errors; nothing is
    written when there are any."""
    clean, checks, errors = check_choices(changes)
    if errors:
        return errors
    from sonomill.core.config_lock import lock_config, read_text_retry
    path = Path(path or sonopaths.CONFIG_FILE)
    with lock_config(path):
        try:
            cfg = json.loads(read_text_retry(path) or "{}")
        except FileNotFoundError:
            cfg = {}
        a = cfg.get("alerts") if isinstance(cfg.get("alerts"), dict) else {}
        a.update(clean)
        own = a.get("checks") if isinstance(a.get("checks"), dict) else {}
        quiet = [q for q in (a.get("quiet") or []) if q not in checks]
        for k, v in checks.items():
            if v == "default":
                own.pop(k, None)
            else:
                own[k] = v
        a["checks"] = own
        if quiet or "quiet" in a:
            a["quiet"] = quiet
        cfg["alerts"] = a
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(str(tmp), str(path))
    return []


def targets():
    from sonomill.core import sonokeys
    return {"ntfy": sonokeys.get("ntfy_url"), "webhook": sonokeys.get("alert_webhook_url"),
            "heartbeat": sonokeys.get("heartbeat_url")}


def _post(url, data, headers, timeout=15):
    req = urllib.request.Request(url, data=data, headers=dict({"User-Agent": UA}, **headers), method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status


def host_is(url, *domains):
    """True when url's host is one of domains or a subdomain of one. 11 Dec 2026 (code scanning alerts 22-25): was a plain
    "contains" / "ends with" test, so evildiscord.com or https://example.com/?x=hc-ping.com matched too."""
    host = (urllib.parse.urlparse(url or "").hostname or "").lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in domains)


def heartbeat(url, fail=False):
    """GET the check-in address. healthchecks.io takes <url>/fail to mark a run failed; others just get the plain address."""
    if not url:
        return None
    u = url.rstrip("/") + "/fail" if fail and host_is(url, "hc-ping.com") else url
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=10) as r:
            status = r.status
    except Exception as e:
        print("check-in failed: %s" % type(e).__name__, file=sys.stderr)
        _record("heartbeat", e)
        return None
    _record("heartbeat")
    return status


def send(t, title, text, level="warn"):
    """Push one message to every configured target. Returns the number that took it."""
    ok = 0
    if t.get("ntfy"):
        prio = {"bad": "high", "warn": "default", "ok": "low"}.get(level, "default")
        tags = {"bad": "rotating_light", "warn": "warning", "ok": "white_check_mark"}.get(level, "")
        try:
            _post(t["ntfy"], text.encode("utf-8"), {"Title": title.encode("ascii", "replace").decode(), "Priority": prio, "Tags": tags})
            ok += 1
            _record("ntfy")
        except Exception as e:
            print("ntfy failed: %s" % type(e).__name__, file=sys.stderr)
            _record("ntfy", e)
    if t.get("webhook"):
        if host_is(t["webhook"], "discord.com", "discordapp.com"):
            body = {"content": ("**%s**\n%s" % (title, text))[:1900]}
        elif host_is(t["webhook"], "slack.com"):
            body = {"text": "*%s*\n%s" % (title, text)}
        else:
            body = {"title": title, "text": text, "level": level, "source": "sonomill"}
        try:
            _post(t["webhook"], json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
            ok += 1
            _record("webhook")
        except Exception as e:
            print("webhook failed: %s" % type(e).__name__, file=sys.stderr)
            _record("webhook", e)
    return ok


def _why(e):
    """A short, address-free reason for a failed send, for the dashboard."""
    code = getattr(e, "code", None)
    if isinstance(code, int):
        return {401: "it refused the sign-in", 403: "it refused the message", 404: "the address wasn't found",
                429: "it said too many messages were sent"}.get(code, "it answered with error %d" % code)
    if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
        return "it didn't answer in time"
    if isinstance(e, urllib.error.URLError):
        return "it couldn't be reached"
    return "sending failed (%s)" % type(e).__name__


def _record(kind, err=None, now=None):
    """Note whether the last message to one target (ntfy, webhook, heartbeat) went through. Never raises: a full disk or a
    locked file mustn't stop an alert from being sent."""
    try:
        d = delivery()
        r = d.get(kind) if isinstance(d.get(kind), dict) else {}
        t = int(now if now is not None else time.time())
        if err is None:
            r.update(ok_at=t)
        else:
            r.update(fail_at=t, why=_why(err))
        d[kind] = r
        DELIVERY.parent.mkdir(parents=True, exist_ok=True)
        tmp = DELIVERY.with_name(DELIVERY.name + ".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        replace_retry(str(tmp), str(DELIVERY))
    except Exception as e:  # noqa: BLE001
        print("couldn't note the delivery: %s" % type(e).__name__, file=sys.stderr)


def delivery():
    """{kind: {"ok_at": t, "fail_at": t, "why": "..."}} for ntfy, webhook and heartbeat; {} when nothing was sent yet."""
    try:
        d = json.loads(DELIVERY.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def failing(d=None, t=None):
    """The configured targets whose last message failed: [(kind, fail_at, why)]. A target that worked since doesn't count,
    nor does one that has no address any more."""
    d = delivery() if d is None else d
    t = targets() if t is None else t
    out = []
    for kind in ("ntfy", "webhook", "heartbeat"):
        r = d.get(kind)
        if not t.get(kind) or not isinstance(r, dict) or not r.get("fail_at"):
            continue
        if r["fail_at"] >= (r.get("ok_at") or 0):
            out.append((kind, r["fail_at"], r.get("why") or "sending failed"))
    return out


def _load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")
    replace_retry(str(tmp), str(STATE))


LATE_S = 3600           # the job runs every 10 minutes: nothing for this long means that it isn't running


def last_run():
    """When the alerts job last looked at the checks (every run writes STATE), or None when it never did."""
    try:
        return STATE.stat().st_mtime
    except OSError:
        return None


def not_running(t=None, ran=None, now=None, windows=None):
    """24 Dec 2026: "" while alerts work, else a sentence for the admin. Phone alerts were set up on a server run by Windows
    tasks, where no task started this job, and nothing said so for nine days. ran and windows are for tests."""
    t = targets() if t is None else t
    if not (t.get("ntfy") or t.get("webhook")) or not settings()["enabled"]:
        return ""
    ran = last_run() if ran is None else ran
    windows = sonopaths.SCHEDULER == "windows" if windows is None else windows
    late = (time.time() if now is None else now) - ran if ran else None
    if (late is None and not windows) or (late is not None and late < LATE_S):     # just set up: the scheduler gets to it
        return ""
    what = "The job that sends phone alerts has never run" if late is None else \
        "The job that sends phone alerts hasn't run for %s" % ("%d days" % (late // 86400) if late >= 2 * 86400 else "%d h" % (late // 3600))
    if windows:
        return what + ', so problems only show here. To add its Windows task, run once: powershell -ExecutionPolicy Bypass -File "%s"' % (
            HERE / "contrib" / "windows" / "Register-HealthAlertsTask.ps1")
    return what + ", so problems only show here. Check that the scheduler runs (Settings > System > Schedule)."


def _sig(lvl, r):
    """What makes a problem "the same problem". 14 Dec 2026: numbers are left out of the text, because a line such as
    "12 Drive changes still waiting to upload 13 h after the last backup" changes every run, which re-sent the same warning
    every 10 minutes. A check that names its own sig ("sig") keeps it as given."""
    if r.get("sig"):
        return "%s|%s" % (lvl, r["sig"])
    return "%s|%s" % (lvl, re.sub(r"\d+(?:[.,]\d+)?", "#", r.get("text", ""))[:80])


def plan(rows, state, cfg, now=None):
    """(messages, new_state). A message is (title, text, level). Pure: tests drive it with made-up rows.
    14 Dec 2026: a check that only shows up while something is wrong (Google Drive uploads, backup, dependencies...) used
    to vanish when it cleared, so no "Fixed" message was ever sent and its state was dropped; the next blip then alerted as
    brand new. Now a check that was alerted and is gone sends one "Fixed" message (unless it is in "quiet")."""
    now = time.time() if now is None else now
    repeat = float(cfg.get("repeat_hours") or 24) * 3600
    msgs, new, seen = [], {}, set()
    for r in rows:
        key = r.get("key") or r.get("name")
        if not key:
            continue
        c = choice(key, cfg)
        if c == "off":                                            # switched off: no message, and nothing remembered
            continue
        seen.add(key)
        lvl = r.get("level")
        if RANK.get(lvl, 0) < RANK[c]:
            # Alerted before and now fine: say it is fixed. A warning under a "problems only" choice isn't fixed, just quiet.
            if key in state and RANK.get(lvl, 0) == 0:
                msgs.append(("Fixed: %s" % r.get("name", key), r.get("text", ""), "ok"))
            continue
        sig = _sig(lvl, r)
        old = state.get(key) or {}
        if old.get("sig") != sig or now - float(old.get("sent", 0)) >= repeat:
            msgs.append(("%s: %s" % ("Problem" if lvl == "bad" else "Check", r.get("name", key)), r.get("text", ""), lvl))
            new[key] = {"sig": sig, "sent": now, "name": r.get("name", key)}
        else:
            new[key] = dict(old, name=r.get("name", key))
    for key, old in state.items():
        if key not in seen and choice(key, cfg) != "off":       # alerted before and no longer reported: it cleared
            msgs.append(("Fixed: %s" % (old.get("name") or key), "This check no longer reports a problem.", "ok"))
    return msgs, new


def checks():
    from sonomill.ops import feedhealth
    return feedhealth.check()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--test", action="store_true", help="send a test message to every target")
    ap.add_argument("--dry-run", action="store_true", help="show what would be sent")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cfg, t = settings(), targets()
    if a.test:
        hb = heartbeat(t["heartbeat"])
        n = send(t, "Sonomill: test alert", "If you can read this, Sonomill's alerts reach you.", "ok")
        print("sent to %d target(s); check-in %s" % (n, hb if hb else "not set or failed"))
        return 0 if (n or hb) else 1
    if not cfg["enabled"]:
        print("alerts are switched off (config.json \"alerts\": {\"enabled\": false})")
        return 0
    if not a.dry_run:
        heartbeat(t["heartbeat"])
    if not (t["ntfy"] or t["webhook"]):
        print("no alert target set (Settings > Services and keys: Phone alerts or Alert webhook); check-in only")
        return 0
    state = _load_state()
    if not a.dry_run:
        _save_state(state)                                        # notes that this ran, before the checks look at it
    try:
        rows = checks()
    except Exception as e:
        rows = [{"key": "alerts:checks", "name": "health checks", "level": "bad", "text": "the health checks crashed: %s" % str(e)[:200]}]
    msgs, new = plan(rows, state, cfg)
    for title, text, lvl in msgs:
        print("%-4s %s: %s" % (lvl, title, text))
    if a.dry_run:
        return 0
    if msgs:
        if len(msgs) > 4:                                         # a bad night: one message, not a flood
            worst = max((m[2] for m in msgs), key=lambda l: RANK.get(l, 0))
            send(t, "Sonomill: %d health changes" % len(msgs), "\n".join("%s - %s" % (m[0], m[1][:160]) for m in msgs), worst)
        else:
            for title, text, lvl in msgs:
                send(t, "Sonomill: " + title, text, lvl)
    _save_state(new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
