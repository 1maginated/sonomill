#!/usr/bin/env python3
r"""health_alerts.py (2 Dec 2026) - tell the admin when something breaks, without them opening the dashboard.

Every run (the scheduler's "health-alerts" job, every 10 minutes):
  1. Calls the check-in address (Settings > Services & keys > "Check-in address", e.g. healthchecks.io or an Uptime Kuma push
     monitor). This is first and needs nothing else to work: when the machine, Docker or the scheduler is down, the calls stop
     and THAT service alerts you. Nothing running on a dead machine can.
  2. Runs the same health checks as the dashboard's System > Backups list (feedhealth.py: jobs, listen receiver, Navidrome's
     database backup, Sonomill's own backup, disk space ...).
  3. Sends one push per check that turns warn or bad, again when it changes or after "repeat_hours", and one "fixed" message
     when it recovers. Targets: ntfy (free phone app, Settings > Services & keys > "Phone alerts (ntfy)") and/or a Discord,
     Slack or other JSON webhook ("Alert webhook"). With neither set, only the check-in runs.

Settings (config.json "alerts", all optional): {"enabled": true, "min_level": "warn" | "bad", "repeat_hours": 24,
"quiet": ["feed:deps"]} - "quiet" lists check keys never sent.
  python health_alerts.py            one run (what the scheduler does)
  python health_alerts.py --test     send a test message to every target
  python health_alerts.py --dry-run  show what would be sent, send nothing, keep the state
State: digest/alerts-state.json (what was last sent, so nothing repeats every 10 minutes). Check text only: no song titles,
listener names or addresses leave this machine beyond what the check lines themselves say.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths  # noqa: E402

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(str(sonopaths.NAV))
STATE = HERE / "digest" / "alerts-state.json"
DEFAULTS = {"enabled": True, "min_level": "warn", "repeat_hours": 24, "quiet": []}
RANK = {"ok": 0, "info": 0, "warn": 1, "bad": 2}
UA = "Sonomill-alerts/0.1"


def settings():
    try:
        with open(sonopaths.CONFIG_FILE, encoding="utf-8-sig") as f:
            a = json.load(f).get("alerts") or {}
    except (OSError, ValueError, AttributeError):
        a = {}
    return dict(DEFAULTS, **{k: v for k, v in a.items() if k in DEFAULTS})


def targets():
    import sonokeys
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
            return r.status
    except Exception as e:
        print("check-in failed: %s" % type(e).__name__, file=sys.stderr)
        return None


def send(t, title, text, level="warn"):
    """Push one message to every configured target. Returns the number that took it."""
    ok = 0
    if t.get("ntfy"):
        prio = {"bad": "high", "warn": "default", "ok": "low"}.get(level, "default")
        tags = {"bad": "rotating_light", "warn": "warning", "ok": "white_check_mark"}.get(level, "")
        try:
            _post(t["ntfy"], text.encode("utf-8"), {"Title": title.encode("ascii", "replace").decode(), "Priority": prio, "Tags": tags})
            ok += 1
        except Exception as e:
            print("ntfy failed: %s" % type(e).__name__, file=sys.stderr)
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
        except Exception as e:
            print("webhook failed: %s" % type(e).__name__, file=sys.stderr)
    return ok


def _load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(str(tmp), str(STATE))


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
    floor = RANK.get(cfg.get("min_level"), 1)
    quiet = set(cfg.get("quiet") or [])
    repeat = float(cfg.get("repeat_hours") or 24) * 3600
    msgs, new, seen = [], {}, set()
    for r in rows:
        key = r.get("key") or r.get("name")
        if not key or key in quiet:
            continue
        seen.add(key)
        lvl = r.get("level")
        if RANK.get(lvl, 0) < floor:
            if key in state:                                      # it was alerted before: say it is fixed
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
        if key not in seen and key not in quiet:                 # alerted before and no longer reported: it cleared
            msgs.append(("Fixed: %s" % (old.get("name") or key), "This check no longer reports a problem.", "ok"))
    return msgs, new


def checks():
    import feedhealth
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
        print("no alert target set (Settings > Services & keys: Phone alerts or Alert webhook); check-in only")
        return 0
    try:
        rows = checks()
    except Exception as e:
        rows = [{"key": "alerts:checks", "name": "health checks", "level": "bad", "text": "the health checks crashed: %s" % str(e)[:200]}]
    state = _load_state()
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
