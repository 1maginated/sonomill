#!/usr/bin/env python3
r"""feedhealth.py - is every data feed the project depends on still alive? (21 Nov 2026; read-only)

Why: on 20 Nov three things failed with no warning anywhere. The YouTube Listen Receiver was down for a day after a
boot race, Navidrome skipped its nightly DB backup, and a playlist rebuild could have emptied FULL PLAYLIST V2. Each
check below has an expected freshness. A service that is down is "bad". A missing backup is "warn". Data that is only
quiet (no listening) is "info", because silence alone does not prove a fault.

Used by dashboard/panels/serverhealth.py (feed alerts on the Server health card) and morning-check.py.
Writes nothing. Never reads or prints the receiver token or any Subsonic login.
  python -m sonomill.ops.feedhealth         print every check
  python -m sonomill.ops.feedhealth --json  the same rows as JSON: [{"key", "name", "level", "text"}]; `key` is a stable code
                               (feed:tasks, users:u2, users:isolation ...). Exit 1 when any row is "bad".
"""
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

import sonomill.ops  # noqa: F401,E402  (puts the app folder on the import path for sonopaths)
import sonopaths   # 27 Nov 2026 (REL-01)
ROOT = sonopaths.NAV
DIGEST = ROOT / "digest"
from sonopaths import TAILSCALE_IP as TS_IP   # 21 Nov 2026: was a literal (review item 3)
ND_BACKUPS = sonopaths.ND_BACKUPS
BACKUP_MAX_H = 26          # Navidrome writes one at 06:00 UTC (ND_BACKUP_SCHEDULE); 2 h of slack
QUIET_INFO_H = 72          # no browser listen or AmpSonic start for 3 days: shown as info, never an alert
SYS_FREE_WARN_GB = 20      # 23 Nov 2026 (OPS-09): C: holds Docker, the DB snapshots, git and every nightly job; warn under this
SYS_FREE_BAD_GB = 8        # ... and alert under this (on 22 Nov leaked snapshot copies took C: from 62 to 35 GB in a day)
SNAP_COPIES_WARN = 10      # more private ndread copies than this, each older than SNAP_OLD_S, means the leak is back
SNAP_OLD_S = 3600          # a younger copy is in use or about to be cleared away (ndread sweeps closed ones after 10 minutes)


def _age_h(path):
    try:
        return (time.time() - Path(path).stat().st_mtime) / 3600
    except OSError:
        return None


def _last_t(path, key):
    """Time of the last row in a JSONL file (reads only the tail)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 8192))
            tail = f.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(tail):
        try:
            v = json.loads(line).get(key)
            if isinstance(v, (int, float)):
                return float(v)
        except ValueError:
            continue
    return None


def _fmt_h(h):
    if h is None:
        return "never"
    return "%.0f min" % (h * 60) if h < 1 else ("%.0f h" % h if h < 48 else "%.1f days" % (h / 24))


def _http_ok(url, timeout=2.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _proc_running(fragment):
    try:
        import psutil
    except ImportError:
        return None
    for p in psutil.process_iter(["cmdline"]):
        try:
            if any(fragment in (a or "") for a in (p.info["cmdline"] or [])):
                return True
        except Exception:
            continue
    return False


def _service_running(name, max_beat_s=300):
    """9 Dec 2026 (G3a): True when scheduler.py's status file says the service runs and its heartbeat is fresh. With Docker
    the scheduler and its services live in another container than the dashboard, where a process check cannot see them.
    None when there is no readable status file or the heartbeat is stale."""
    try:
        st = json.loads((DIGEST / "scheduler-status.json").read_text(encoding="utf-8"))
        jobs = st.get("jobs") or {}
        import datetime as _dt
        beat = _dt.datetime.fromisoformat(jobs["_scheduler"]["heartbeat"])
        if (_dt.datetime.now() - beat).total_seconds() > max_beat_s:
            return None
        return (jobs.get(name) or {}).get("state") == "running"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def check():
    """List of {key, name, level (ok/info/warn/bad), text}."""
    out = []

    # 1. YouTube Listen Receiver (browser listens; Discovery and LST-03 read them)
    rx = os.environ.get("SONO_RECEIVER_URL") or "http://%s:8766" % TS_IP     # 30 Nov 2026: Docker sets http://receiver:8766
    up = _http_ok(rx + "/health")
    last = _last_t(DIGEST / "youtube-listens.jsonl", "received")
    age = (time.time() - last) / 3600 if last else None
    st = {}
    try:
        st = json.loads((DIGEST / "listen-receiver-status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if up:
        lvl = "info" if age is None or age > QUIET_INFO_H else "ok"
        out.append({"key": "feed:receiver", "name": "browser listens", "level": lvl,
                    # 9 Dec 2026 (G3a fresh install): a new install has none yet; "never ago" read as a glitch
                    "text": "Listen receiver up; " + ("no browser listen yet" if age is None else "last browser listen %s ago" % _fmt_h(age))})
    else:
        why = " (waiting for the Tailscale address)" if st.get("state") == "waiting_for_address" else ""
        out.append({"key": "feed:receiver", "name": "browser listens", "level": "bad",
                    "text": "YouTube Listen Receiver does not answer on %s%s; browser listens are being lost" % (rx.split("//", 1)[-1], why)})

    # 2. Now Playing poll (AmpSonic starts; every skip statistic reads them)
    # 30 Nov 2026 (section C): the poll can be switched off ("nowplaying_poll" player switch) once the Navidrome plugin feeds
    # starts; then it is reported as off, never as broken.
    sw = sonopaths.players()
    label = sw.get("player_label") or "AmpSonic"
    pname = "AmpSonic starts" if label == "AmpSonic" else "%s starts" % label
    run = _proc_running("nowplaying_poll.py") or _proc_running("sonomill.listening.nowplaying_poll")   # by path or as a module (19 Dec 2026)
    if run is not True and _service_running("nowplaying-poll"):
        run = True                      # Docker: the scheduler container runs it
    last = _last_t(DIGEST / "nowplaying-api.jsonl", "t")
    age = (time.time() - last) / 3600 if last else None
    if not sw.get("nowplaying_poll", True):
        out.append({"key": "feed:poller", "name": pname, "level": "info",
                    "text": "Now Playing poll switched off (players.nowplaying_poll in dashboard config.json)"})
    elif run is False:
        out.append({"key": "feed:poller", "name": pname, "level": "bad",
                    "text": "Now Playing poll is not running; %s starts are not recorded" % label})
    else:
        lvl = "info" if age is None or age > QUIET_INFO_H else "ok"
        out.append({"key": "feed:poller", "name": pname, "level": lvl,
                    # 23 Nov 2026 (UI-05): "last song start seen", not "last start", which read as the poll's own start
                    "text": "Now Playing poll %s; %s" % ("running" if run else "state unknown",
                                                         "no song start seen yet" if age is None else "last song start seen %s ago" % _fmt_h(age))})

    # 2b. Navidrome plugin (Sonomill Bridge): exact starts and skips from every player, via listen_receiver.py /plugin
    if sw.get("plugin_events", True):
        plast = _last_t(DIGEST / "nowplaying-plugin.jsonl", "t")
        page = (time.time() - plast) / 3600 if plast else None
        out.append({"key": "feed:plugin", "name": "plugin starts", "level": "ok" if page is not None and page <= QUIET_INFO_H else "info",
                    "text": ("Navidrome plugin: last song start %s ago" % _fmt_h(page)) if plast else
                            "Navidrome plugin: no song start received yet (is Sonomill Bridge installed and enabled?)"})

    # 3. Navidrome's own nightly DB backup
    out.append(_nd_backup_row())

    # 4-6 (21 Nov 2026, review item 6): scheduled-task results, the Google Drive backup, and the dependency check
    out += _task_checks()
    cb = DIGEST / "cloud-backup-status.json"
    try:
        st = json.loads(cb.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        st = None
    age = _age_h(cb)
    # 30 Nov 2026 (packaging): the Google Drive backup is the original server's own setup; other installs see these rows only
    # once they write cloud-backup-status.json themselves.
    personal = getattr(sonopaths, "SCHEDULER", "windows") == "windows" or st is not None
    if not personal:
        pass
    elif not st:
        out.append({"key": "feed:cloud-backup", "name": "Google Drive backup", "level": "warn", "text": "No cloud backup has run yet"})
    elif not st.get("ok") or age is None or age > CLOUD_MAX_H:
        out.append({"key": "feed:cloud-backup", "name": "Google Drive backup", "level": "warn",
                    "text": "Cloud backup %s, %s ago: %s" % ("FAILED" if not st.get("ok") else "is stale", _fmt_h(age), str(st.get("message"))[:160])})
    else:
        out.append({"key": "feed:cloud-backup", "name": "Google Drive backup", "level": "ok",
                    "text": "Cloud backup %s ago: %s" % (_fmt_h(age), re.sub(r"^snapshot [0-9a-f]{12,}:\s*", "", str(st.get("message")))[:120])})   # 21 Nov 2026: the 64-character id filled the line
    try:
        dc = json.loads((DIGEST / "deps-check.json").read_text(encoding="utf-8"))
        if dc.get("problems"):
            badn = [r["name"] for r in dc.get("rows", []) if not r.get("ok")]
            out.append({"key": "feed:deps", "name": "dependencies", "level": "warn",
                        "text": "deps-check.py: %s missing or not at the pinned version" % ", ".join(badn)[:160]})
    except (OSError, ValueError):
        pass
    try:                                         # 2 Dec 2026: Sonomill's own backup (backup.py, docs/BACKUPS.md)
        from sonomill.ops import backup
        row = backup.health_row()
        if row:
            out.append(row)
    except Exception as e:
        out.append({"key": "feed:backup", "name": "Sonomill backup", "level": "warn", "text": "could not read the backup status: %s" % str(e)[:100]})
    out.append(_system_disk_row())
    try:                                     # 15 Dec 2026: did the last alert / check-in actually go through
        r = _alerts_row()
        if r:
            out.append(r)
    except Exception as e:
        out.append({"key": "feed:alerts", "name": "phone alerts", "level": "info", "text": "check failed: %s" % type(e).__name__})
    out += _user_checks()
    try:                                     # 21 Nov 2026: listeners' own libraries; nothing shared between people
        from sonomill.core import users as _u
        if _u.multiuser() and len(_u.all()) > 1:
            from sonomill.accounts import library as listener_library
            out.append(listener_library.health_row())
    except Exception as e:
        out.append({"key": "users:isolation", "name": "listener isolation", "level": "warn", "text": "check failed: %s" % type(e).__name__})
    try:                                     # 21 Nov 2026 (handoff item 2): the public Navidrome link (Tailscale Funnel)
        from sonomill.ops import funnelstat
        out.append(funnelstat.health_row())
    except Exception as e:
        out.append({"key": "feed:public", "name": "public link", "level": "info", "text": "check failed: %s" % type(e).__name__})
    try:                                     # 24 Nov 2026 (MU-08): the direct listener path (PCP mapping + DuckDNS + Caddy)
        from sonomill.ops import publicpath
        r = publicpath.health_row()
        if r:
            out.append(r)
    except Exception as e:
        out.append({"key": "feed:direct", "name": "direct link", "level": "warn", "text": "check failed: %s" % type(e).__name__})
    try:
        out.append(_discovery_row())
    except Exception as e:
        out.append({"key": "feed:discovery", "name": "Discovery", "level": "info", "text": "check failed: %s" % type(e).__name__})
    for key, name, fn in (("feed:youtube", "YouTube downloads", _youtube_row), ("feed:taste", "taste sources", _taste_row), ("feed:old-copies", "old script copies", _old_copies_row),
                          ("feed:lost-files", "missing job files", _lost_files_row)):
        try:                                 # 22 Dec 2026 (roadmap 42f, 74)
            r = fn()
            if r:
                out.append(r)
        except Exception as e:
            out.append({"key": key, "name": name, "level": "info", "text": "check failed: %s" % type(e).__name__})
    return out


def _youtube_row(now=None):
    """22 Dec 2026: YouTube's "confirm you're not a bot" holds every download back (sonomill/fetch/ytwait.py). A first one is
    only worth a line; from the second on the owner should know, so it warns (and reaches the phone). None = nothing wrong."""
    from sonomill.fetch import ytwait
    b = ytwait.info(now)
    return b and {"key": "feed:youtube", "name": "YouTube downloads", "level": "warn" if b["n"] > 1 else "info",
                  "sig": "signin", "text": ytwait.words(now)}


def _taste_row(now=None):
    """Taste sources a listener connected (Last.fm, ListenBrainz, MyAnimeList, AniList) whose read is over an hour late: the job that
    reads them isn't running. One that is read and fails is not here; its card on You > Music you play elsewhere says why. None when
    nothing is late."""
    from sonomill.core import users as _u
    from sonomill.listening import taste_sources
    names = {"lastfm": "Last.fm", "listenbrainz": "ListenBrainz", "mal": "MyAnimeList", "anilist": "AniList"}
    late, who, since = set(), 0, None
    for uid in (x["uid"] for x in _u.all() if x.get("enabled", True)):
        w = taste_sources.waiting(uid, now=now)
        if w:
            who += 1
            late |= set(w)
            since = min([t for t in [since, *w.values()] if t is not None])
    if not late:
        return None
    ago = _fmt_h(((now or time.time()) - since) / 3600) if since else ""
    return {"key": "feed:taste", "name": "taste sources", "level": "warn", "sig": ",".join(sorted(late)),
            "text": "%s of %d listener%s should have been read%s, but the job that reads them isn't running. It is the \"taste\" step "
                    "of the playlist sync (library-sync, or task-wrapper.ps1 on a server with Windows tasks)." % (
                        ", ".join(names.get(s, s) for s in sorted(late)), who, "" if who == 1 else "s", " %s ago" % ago if ago else "")}


def _old_copies_row():
    """Copies of Sonomill's scripts in the music folder or behind a Windows task, which updates never reach."""
    from sonomill.ops import old_copies
    return old_copies.health_row(commands=_task_cache.get("commands") or ())


def _lost_files_row():
    """A scheduled job on this computer that needs a file an update removed, or that is gone for another reason."""
    from sonomill.ops import lost_files
    return lost_files.health_row(_task_cache.get("tasks") or [])


def _alerts_row(d=None, t=None):
    """Phone alerts (15 Dec 2026): warn when the last message to ntfy, the webhook or the check-in address failed and
    nothing has gone through since; ok when the last one went through; nothing when no address is set."""
    from sonomill.ops import health_alerts as H
    t = H.targets() if t is None else t
    if not any(t.get(k) for k in ("ntfy", "webhook", "heartbeat")):
        return None
    d = H.delivery() if d is None else d
    idle = H.not_running(t)
    if idle:                                          # 24 Dec 2026: first, because then nothing at all is sent
        return {"key": "feed:alerts", "name": "phone alerts", "level": "warn", "sig": "not-running", "text": idle}
    bad = H.failing(d, t)
    if bad:
        names = {"ntfy": "ntfy", "webhook": "the alert webhook", "heartbeat": "the check-in address"}
        return {"key": "feed:alerts", "name": "phone alerts", "level": "warn", "sig": ",".join(k for k, _a, _w in bad),
                "text": "; ".join("the last message to %s failed (%s)" % (names[k], w) for k, _a, w in bad)
                        + ". Check the address in Services and keys and send a test from Settings > Notifications."}
    seen = [r.get("ok_at") for k, r in d.items() if t.get(k) and isinstance(r, dict) and r.get("ok_at")]
    if not seen:
        return {"key": "feed:alerts", "name": "phone alerts", "level": "info", "text": "nothing has been sent yet"}
    return {"key": "feed:alerts", "name": "phone alerts", "level": "ok",
            "text": "the last message went through %s ago" % _fmt_h((time.time() - max(seen)) / 3600)}


def _discovery_row():
    """24 Nov 2026 (DSC-03 e): the weekly Discovery run (Sunday 03:05, run-discovery.ps1) had no health row. Reads each run.log:
    bad when a step of the latest run exited non-zero, warn when the newest run is over 8 days old.
    30 Dec 2026: it said "every step exit 0" while the songs of all three listeners had been ranked without the sound check. The
    plan now leaves a note beside each run.log (engine.LAST_PLAN), and the row says so. Nothing is broken then: no push."""
    import datetime
    from sonomill.core import users as _u
    logs = {_u.OWNER_UID: DIGEST / "discovery" / "run.log"}
    for uid in (x["uid"] for x in _u.all() if x.get("enabled", True)):
        if uid != _u.OWNER_UID:
            logs[uid] = DIGEST / "users" / uid / "discovery" / "run.log"
    step = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\] (.+?) exit (-?\d+):", re.M)
    newest, failed, plans = None, [], []
    for uid, p in logs.items():
        try:
            plan = json.loads((p.parent / "last-plan.json").read_text(encoding="utf-8"))
            plans.append((datetime.datetime.fromtimestamp(plan["t"]), plan))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        try:
            steps = step.findall(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if not steps:
            continue
        last = datetime.datetime.strptime(steps[-1][0], "%Y-%m-%d %H:%M:%S")
        newest = max(newest, last) if newest else last
        run = [s for s in steps if (last - datetime.datetime.strptime(s[0], "%Y-%m-%d %H:%M:%S")).total_seconds() < 3 * 3600]
        failed += ["%s %s" % (uid, name) for _, name, code in run if code != "0"]
    row = {"key": "feed:discovery", "name": "Discovery"}
    logged, planned = newest is not None, max((t for t, _p in plans), default=None)
    if planned and (not logged or planned - newest > datetime.timedelta(hours=3)):    # Docker and others keep no run.log
        newest, failed, logged = planned, [], False
    if newest is None:
        return dict(row, level="info", text="no Discovery run logged yet")
    age_d = (datetime.datetime.now() - newest).total_seconds() / 86400
    if failed:
        return dict(row, level="bad", text="last run %s: failed step(s) %s (digest\\discovery\\run.log)" % (newest.strftime("%d %b"), ", ".join(failed[:4])))
    if age_d > 8:
        return dict(row, level="warn", text="no Discovery run for %.0f days (weekly task)" % age_d)
    text = "last run %s" % newest.strftime("%d %b %H:%M") + (", every step exit 0" if logged else "")
    now = [p for t, p in plans if abs((newest - t).total_seconds()) < 3 * 3600 and p.get("planned")]
    deaf = [p for p in now if p.get("why")]
    if not deaf:
        return dict(row, level="ok", text=text)
    whose = "" if len(now) == 1 else " of all %d people" % len(now) if len(deaf) == len(now) else " of %d of %d people" % (len(deaf), len(now))
    return dict(row, level="info" if any(p.get("moment") for p in deaf) else "ok",
                text="%s. The new songs%s were ranked without the sound check, by YouTube's Mixes alone: %s"
                     % (text, whose, "; ".join(dict.fromkeys(str(p["why"]) for p in deaf))))


def _own_backup_age_h():
    """Hours since Sonomill's own backup last saved Navidrome's database, None when it never did or its last run failed."""
    from sonomill.ops import backup
    st = backup.read_status() or {}
    return _age_h(backup.STATUS) if st.get("ok") and not st.get("off") and not st.get("no_navidrome") else None


def _nd_backup_row():
    """Navidrome's own nightly database backup (ND_BACKUP_SCHEDULE). 8 Dec 2026 (PRE-03): with none yet it said
    "Newest Navidrome DB backup is never old"."""
    files = sorted(ND_BACKUPS.glob("navidrome_backup_*.db"), key=lambda p: p.stat().st_mtime) if ND_BACKUPS.exists() else []
    age = _age_h(files[-1]) if files else None
    if age is None or age > BACKUP_MAX_H:        # 23 Dec 2026: Sonomill's nightly backup holds a safe copy of this database too
        own = _own_backup_age_h()
        if own is not None and own <= BACKUP_MAX_H + 4:
            return {"key": "feed:nd-backup", "name": "Navidrome DB backup", "level": "ok",
                    "text": "Navidrome's database is in Sonomill's own backup, %s old. Navidrome's own nightly copy is off." % _fmt_h(own)}
        if age is None and getattr(sonopaths, "SCHEDULER", "windows") == "builtin":
            return {"key": "feed:nd-backup", "name": "Navidrome DB backup", "level": "info",      # feed:backup asks for the backup
                    "text": "Navidrome's database isn't backed up yet. Sonomill's nightly backup includes it: finish the Backups step in Get started."}
    if age is None:
        return {"key": "feed:nd-backup", "name": "Navidrome DB backup", "level": "warn",
                "text": "No Navidrome database backup yet in %s (Navidrome writes one each night when ND_BACKUP_SCHEDULE "
                        "is set; expected under %d h)" % (ND_BACKUPS, BACKUP_MAX_H)}
    if age > BACKUP_MAX_H:
        return {"key": "feed:nd-backup", "name": "Navidrome DB backup", "level": "warn",
                "text": "Newest Navidrome DB backup is %s old (expected under %d h)" % (_fmt_h(age), BACKUP_MAX_H)}
    return {"key": "feed:nd-backup", "name": "Navidrome DB backup", "level": "ok",
            "text": "Newest Navidrome DB backup %s old (%s)" % (_fmt_h(age), files[-1].name)}


def _system_drive_label(osname=None, env=None):
    """8 Dec 2026 (PRE-04): "C:" (the Windows system drive letter) or "/" elsewhere; the row said "C:" on Linux too."""
    osname = os.name if osname is None else osname
    env = os.environ if env is None else env
    return (env.get("SystemDrive") or "C:") if osname == "nt" else "/"


def _system_disk_row():
    """23 Nov 2026 (OPS-09 leftover): free space on the system drive, plus the temporary copies of Navidrome's database (ndread) that
    nothing cleared away, so a returning leak shows before the space does.
    30 Dec 2026: it counted every copy, also those in use that minute, so the warning came and went ten times a day with 39 GB free.
    ndread deletes closed copies after ten minutes; one that is still there after an hour is held open, or its cleaning stopped."""
    import shutil
    try:
        label = _system_drive_label()
        free = shutil.disk_usage(label + "\\" if os.name == "nt" else label).free / 1e9
    except OSError as e:
        return {"key": "feed:system-disk", "name": "system drive", "level": "info", "text": "could not read free space: %s" % type(e).__name__}
    copies, copy_gb = 0, 0.0
    try:
        from sonomill.core import ndread
        for p in ndread.CACHE_DIR.glob("nd-*.db"):
            try:
                st = p.stat()
            except OSError:                              # cleared away this very moment
                continue
            if p.name != ndread.SHARED.name and time.time() - st.st_mtime > SNAP_OLD_S:
                copies += 1
                copy_gb += st.st_size / 1e9
    except Exception:
        pass
    piling = copies > SNAP_COPIES_WARN
    level = "bad" if free < SYS_FREE_BAD_GB else "warn" if free < SYS_FREE_WARN_GB or piling else "ok"
    text = "%s %.1f GB free (warn under %d, alert under %d)" % (label, free, SYS_FREE_WARN_GB, SYS_FREE_BAD_GB)
    if piling:
        old = "%d old copies of Navidrome's database (%.1f GB) aren't being cleared away: restart this computer to free them" % (copies, copy_gb)
        text = "%s. %s" % (text, old) if free < SYS_FREE_WARN_GB else "%s. %s" % (old, text)
    return {"key": "feed:system-disk", "name": "system drive", "level": level, "text": text}


USER_QUIET_DAYS = 14             # another listener's receiver or Navidrome silent this long: worth a look


def _user_checks():
    """Multi-user slice 8 (docs/MULTI_USER_PLAN.md 5.10): per-listener health by uid only, never a name and never what
    anyone played. Nothing while multi-user is off, so the owner's report is unchanged until then."""
    try:
        from sonomill.core import users
        if not users.multiuser():
            return []
        others = [u for u in users.all() if u["uid"] != users.OWNER_UID]
    except Exception as e:
        return [{"key": "users:registry", "name": "listeners", "level": "warn", "text": "users.py could not be read: %s" % type(e).__name__}]
    out = []
    try:
        import json as _j
        raw = _j.loads((users.CONFIG).read_text(encoding="utf-8-sig"))
        if not raw.get("owner_device_ips"):
            out.append({"key": "users:dashboard", "name": "dashboard access", "level": "warn",
                        "text": "Multi-user is on but users.json has no owner_device_ips: the dashboard still trusts every tailnet device"})
    except Exception:
        pass
    try:
        rx = json.loads((DIGEST / "listen-receiver-status.json").read_text(encoding="utf-8")).get("by_user") or {}
    except (OSError, ValueError):
        rx = {}
    try:
        import sources
        from sonomill.core import ndread
        con = ndread.connect(row_factory=None)
    except Exception:
        con, sources = None, None
    for u in others:
        # uid only: health-notify.py sends warn lines to the owner's phone through a push service, so no names leave this PC
        uid = who = u["uid"]
        notes, lvl = [], "ok"
        if u["features"].get("receiver"):
            last = (rx.get(uid) or {}).get("last")
            if not last or (time.time() - last) / 86400 > USER_QUIET_DAYS:
                notes.append("no browser listens%s" % ("" if not last else " for %d days" % ((time.time() - last) // 86400)))
        if con is not None:
            try:
                nd = users.nd_user_id(uid, con)
                if not con.execute("select 1 from user where id = ?", (nd,)).fetchone():
                    raise LookupError(uid)
                t = con.execute("select max(submission_time) from scrobbles where user_id = ?", (nd,)).fetchone()[0]
                if not t or (time.time() - t) / 86400 > USER_QUIET_DAYS:
                    notes.append("no Navidrome plays%s" % ("" if not t else " for %d days" % ((time.time() - t) // 86400)))
                # 22 Nov 2026 (DX review): streaming with no plays is a phone setting, not silence. Their app fetched songs
                # (digest\streams.jsonl, from Navidrome's "Streaming file" lines) but sent no scrobble since, so nothing
                # they hear reaches their brain, Discovery or digest. Streams are never counted as plays (AmpSonic
                # prefetches, skipdata.py), so the fix is on their phone.
                ns, first = _recent_streams(users, uid, con)
                if ns and (not t or t < first):
                    notes.append("their app streamed %d song(s) in 48 h but sent no plays: turn on scrobbling in their "
                                 "player app (%s settings) on their phone" % (ns, sonopaths.player_switch("player_label")))
                    lvl = "warn"
            except Exception:
                notes.append("Navidrome account not found"); lvl = "warn"
        if sources is not None:
            stale = [s for (x, s, _a) in sources.stale_sources() if x == uid]
            if stale:
                notes.append("source read not accepted in 24 h: %s" % ", ".join(stale)); lvl = "warn"
            cap = u["budgets"].get("max_songs")
            n = len({v for src in u.get("sources", []) for v in sources.membership(uid, src["id"])})
            if cap and n > 0.8 * cap:
                notes.append("%d of %d songs in the budget" % (n, cap)); lvl = "warn"
        # 22 Nov 2026 (multi-user readiness): run-digest.ps1 logs a listener's nightly steps but leaves them out of the task's
        # exit code, so "all last results fine" hid every listener step failing on 22 Nov. Say it on their own line.
        fails = _nightly_fails(uid)
        if fails:
            notes.append("last nightly run failed: %s (digest\\digest-run.log)" % ", ".join(fails)); lvl = "warn"
        if notes and lvl == "ok":
            lvl = "info"
        out.append({"key": "users:%s" % uid, "name": "listener %s" % uid, "level": lvl,
                    "text": "%s: %s" % (who, "; ".join(notes) if notes else "sources, receiver and plays fine")})
    out += _space_rows(sources)
    return out


def _space_rows(sources):
    """23 Nov 2026 (readiness item 14): listener downloads held back by sources.py's free-space floor (users.json
    "min_free_gb"). No row while the floor is off or no sync run wrote a status in 24 h. uid only, never a name."""
    try:
        floor = sources.space_floor_gb() if sources is not None else None
        st = json.loads(sources.SPACE_STATUS.read_text(encoding="utf-8")) if floor is not None else None
    except (OSError, ValueError, AttributeError):
        return []
    if not isinstance(st, dict) or time.time() - (st.get("t") or 0) > 86400:
        return []
    free = st.get("free_gb")
    free_s = "unknown" if free is None else "%.1f GB" % free
    if st.get("held"):
        return [{"key": "users:space", "name": "listener downloads", "level": "warn",
                 "text": "held back for space: the library drive has %s free, under the floor of %g GB (users.json "
                         "min_free_gb); %s had %d download(s) waiting" % (free_s, floor, st.get("uid"), st["held"])}]
    return [{"key": "users:space", "name": "listener downloads", "level": "ok",
             "text": "free-space floor %g GB; %s free at the last listener download run" % (floor, free_s)}]


_NIGHT_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\] ([A-Za-z-]+)\[([a-z][a-z0-9]{0,15})\]: exit (-?\d+)")


def _nightly_fails(uid, hours=36, max_bytes=200_000):
    """["digest (exit 1)", ...]: this listener's steps whose LATEST result in digest\\digest-run.log (written by
    run-digest.ps1 as "name[uid]: exit N") within `hours` was not 0. [] when the log is missing or all passed."""
    try:
        with open(DIGEST / "digest-run.log", "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - max_bytes))
            text = f.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    cut = time.time() - hours * 3600
    last = {}
    for line in text.splitlines():
        m = _NIGHT_RE.match(line)
        if not m or m.group(3) != uid:
            continue
        try:
            t = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        if t >= cut:
            last[m.group(2)] = int(m.group(4))
    return ["%s (exit %d)" % (k, v) for k, v in last.items() if v != 0]


def _recent_streams(users, uid, con, hours=48):
    """(count, earliest epoch) of this listener's stream requests in the last `hours` (digest\\streams.jsonl, written by
    nowplaying-capture.py). (0, None) when the file is missing or unreadable."""
    try:
        keep = users.feed_filter(uid, con=con)
        cut = time.time() - hours * 3600
        ts = []
        for line in (DIGEST / "streams.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get("t", 0) >= cut and r.get("user") and keep(r):
                    ts.append(r["t"])
        return (len(ts), min(ts)) if ts else (0, None)
    except (OSError, ValueError, KeyError, TypeError):
        return 0, None


CLOUD_MAX_H = 30
_TASK_OK = {0, 0x41301, 0x41303, 0x41325, 0x41306}   # success, running, not yet run, queued, terminated by a newer run
# 24 Nov 2026 (top-20 item 4): long-running logon tasks keep 0x40010004 ("process was ended") from a restart or a manual stop
# until the next logon, even while the process runs again. Their own rows (feed:poller, feed:receiver) check that the process is
# alive, so here that one result is fine for them. It flapped feed:tasks bad 20 times in 3 days.
_TASK_KILLED = 0x40010004
_TASK_LIVE_CHECKED = {"Navidrome Now Playing Poll", "YouTube Listen Receiver"}
_task_cache = {"t": 0, "rows": None}
# 24 Nov 2026 (DX check-back): where to look when one of these fails (shown in the row, so the phone alert says it)
_TASK_HINT = {
    "DuckDNS Update": r"no DuckDNS success for 40 min, see C:\caddy\logs\duckdns-status.json",
    "Direct Flag Sync": r"see C:\caddy\logs\direct-flag.log",
}


def _task_checks():
    """Every enabled scheduled task whose action points into C:/navidrome or D:/Music, with a failing last result. Cached 5 min."""
    if _task_cache["rows"] is not None and time.time() - _task_cache["t"] < 300:
        return _task_cache["rows"]
    rows = []
    if getattr(sonopaths, "SCHEDULER", "windows") == "builtin":       # 30 Nov 2026 (packaging): scheduler.py's status file
        st = {}
        try:
            from sonomill.ops import scheduler
            st = scheduler.read_status() or {}
            bad = [(n, j) for n, j in (st.get("jobs") or {}).items() if not n.startswith("_") and j.get("last_exit") not in (0, None)]
            if not st:
                rows.append({"key": "feed:tasks", "name": "scheduled tasks", "level": "bad", "text": "the Sonomill scheduler has no status file (not running?)"})
            elif bad:
                rows.append({"key": "feed:tasks", "name": "scheduled tasks", "level": "bad", "sig": ",".join(sorted(n for n, _ in bad)),
                             "text": " ".join(scheduler.failure_text(n, j) for n, j in bad)[:400]})
            else:
                rows.append({"key": "feed:tasks", "name": "scheduled tasks", "level": "ok", "text": "%d scheduler jobs, all last results fine" % len([n for n in (st.get("jobs") or {}) if not n.startswith("_")])})
        except Exception as e:
            rows.append({"key": "feed:tasks", "name": "scheduled tasks", "level": "info", "text": "could not read the scheduler status: %s" % str(e)[:100]})
        # 26 Dec 2026: a new Docker install starts the dashboard a few seconds before the scheduler writes its first status, and Home
        # then said "not running" in red for five minutes. "No file" is looked at again after 15 s; only an answer is kept for 5 min.
        _task_cache.update(t=time.time() - (0 if st else 285), rows=rows)
        return rows
    try:
        from sonomill.ops import lost_files
        tasks = lost_files.windows_tasks()
        data = [d for d in tasks if d.get("old")]                        # judged by result, as before: the ones whose command names the app or D:/Music
        _task_cache.update(tasks=tasks, commands=["%s %s" % (a.get("x") or "", a.get("g") or "") for d in tasks for a in d.get("a") or []])
        def _task_fine(d):
            r = int(d.get("r") or 0) & 0xFFFFFFFF
            return r in _TASK_OK or (r == _TASK_KILLED and d.get("n") in _TASK_LIVE_CHECKED)
        badt = [d for d in data if not _task_fine(d)]
        if badt:
            # 24 Nov 2026 (DX check-back): say where to look, and give health-notify a "sig" (the failing task names) so a second
            # task failing while the row is already bad still sends an alert.
            rows.append({"key": "feed:tasks", "name": "scheduled tasks", "level": "bad",
                         "sig": ",".join(sorted(d["n"] for d in badt)),
                         "text": "; ".join("%s last result 0x%X (%s)%s" % (d["n"], int(d["r"]) & 0xFFFFFFFF, d["t"],
                                                                          (": " + _TASK_HINT[d["n"]]) if d["n"] in _TASK_HINT else "")
                                           for d in badt)[:400]})
        else:
            rows.append({"key": "feed:tasks", "name": "scheduled tasks", "level": "ok", "text": "%d project tasks, all last results fine" % len(data)})
    except Exception as e:
        rows.append({"key": "feed:tasks", "name": "scheduled tasks", "level": "info", "text": "could not read Task Scheduler: %s" % str(e)[:100]})
    _task_cache.update(t=time.time(), rows=rows)
    return rows


def alerts():
    """Only the checks worth a card alert (warn or bad)."""
    return [dict(a, link="#/server") for a in check() if a["level"] in ("warn", "bad")]


def main(argv=None):
    """22 Nov 2026 (DX review): real --help and --json; before, any argument just ran every check."""
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="print the rows as JSON (each has a stable 'key')")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    rows = check()
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print("%-5s %-20s %s" % (r["level"], r["name"], r["text"]))
    return 1 if any(r["level"] == "bad" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
