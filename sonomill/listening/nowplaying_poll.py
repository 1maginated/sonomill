#!/usr/bin/env python3
r"""nowplaying_poll.py - record track starts from Navidrome's getNowPlaying API (20 Nov 2026).

Why: AmpSonic stopped producing "Now Playing" log lines after 30 Oct 2026, and it plays most songs from its offline
cache, so the stream log misses them too. nowplaying-capture.py, and every skip count built on it, therefore saw
almost no AmpSonic plays. getNowPlaying still lists what AmpSonic is playing: brain_radio_refill.py matched it on
19 Nov. This script polls that API and writes one row per track start.

READ-ONLY on Navidrome. It makes only the getNowPlaying call, with the service admin's login (navidrome-service.key,
since 21 Nov 2026: it sees every library) or, before MU-02, the login brain_radio.py uses.
It writes only digest\nowplaying-api.jsonl. Each row has the same shape as nowplaying.jsonl, plus "id" and
"src": "api":
  {"t": unix start, "user", "player", "artist", "title", "id": Navidrome media id, "src": "api", "poll": seconds}

How a start is decided: a (user, player) entry whose song id differs from the last one seen for that player.
The start time is the poll time, or now minus minutesAgo*60 when the API reports an older start (first poll after
a restart). The precision is the poll interval, 10 s by default, so a skip within the first 10 s can be missed or
read late. skipdata.py knows this ("src": "api") and treats these rows like log rows otherwise.
Limits: the same song played twice in a row with no other song between is one start. Plays made while this
script is not running are not recorded (scrobbles still are).

  python nowplaying_poll.py            one poll, print what it sees, write nothing
  python nowplaying_poll.py --watch    poll until stopped and append starts (meant for a logon task)
  python nowplaying_poll.py --watch --seconds 15
Stop it: end the process. Switch-off file: digest\nowplaying-api.STOP (checked every poll).
Pause it: set "nowplaying_poll": false in dashboard\config.json "players" (30 Nov 2026; the Navidrome plugin feed replaces it).
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
ROOT = sonomill.listening.app_folder()
OUT = ROOT / "digest" / "nowplaying-api.jsonl"
STOP = ROOT / "digest" / "nowplaying-api.STOP"


def entries(nd):
    res = nd.call("getNowPlaying").get("nowPlaying") or {}
    e = res.get("entry") or []
    if isinstance(e, dict):
        e = [e]
    return [x for x in e if isinstance(x, dict) and x.get("id")]


def last_seen_from_file(path):
    """{(user, player): song id} from the last rows written, so a restart does not repeat the current song."""
    seen = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()[-50:]
    except FileNotFoundError:
        return seen
    for line in lines:
        try:
            r = json.loads(line)
            seen[(r.get("user", ""), r.get("player", ""))] = r.get("id")
        except ValueError:
            continue
    return seen


GONE_S = 600      # a player that shows nothing for this long has stopped: the same song after that is a new start


def starts(found, seen, now, poll, there=None):
    """New start rows for the entries that changed song since the last poll (updates `seen`). there: {(user, player): when it
    last showed a song}, kept by the caller, so a player that was stopped is forgotten (1 Jan 2027: playing the same song again
    the next day was no start)."""
    rows = []
    if there is not None:
        for key in {(str(e.get("username") or ""), str(e.get("playerName") or e.get("playerId") or "unknown")) for e in found}:
            there[key] = now
        for key in [k for k in seen if now - there.setdefault(k, now) > GONE_S]:
            del seen[key], there[key]
    for e in found:
        key = (str(e.get("username") or ""), str(e.get("playerName") or e.get("playerId") or "unknown"))
        sid = str(e.get("id"))
        if seen.get(key) == sid:
            continue
        seen[key] = sid
        try:
            ago = float(e.get("minutesAgo") or 0) * 60.0
        except (TypeError, ValueError):
            ago = 0.0
        rows.append({"t": round(now - ago, 1), "user": key[0], "player": key[1], "artist": e.get("artist", ""),
                     "title": e.get("title", ""), "id": sid, "src": "api", "poll": poll})
    return rows


def _switch_on():
    try:
        import sonopaths
        return bool(sonopaths.player_switch("nowplaying_poll"))
    except Exception:
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--seconds", type=int, default=10)
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    from sonomill.mixes import brain_radio as radio

    def login():
        """21 Nov 2026 (MU-02): the owner's account is a normal user, so its getNowPlaying shows only the owner's library.
        The service admin sees every library, so every listener's starts (skip data) keep being recorded."""
        from sonomill.accounts import navidrome as nd_admin
        svc = nd_admin.service_login()      # 22 Nov 2026 (review fix): the service key itself, never ND_USER/ND_PASS
        if svc:
            from sonomill.discovery.recommend_apply import ND
            return ND(os.environ.get("SONO_NAVIDROME_URL") or "http://%s:4533" % __import__("sonopaths").TAILSCALE_IP, *svc)
        return radio.server_login()

    poll = max(5, min(120, a.seconds))
    if not a.watch:
        found = entries(login())
        print("getNowPlaying: %d entr%s" % (len(found), "y" if len(found) == 1 else "ies"))
        for e in found:
            print("  %s | %s | %s - %s | %s min ago" % (e.get("username"), e.get("playerName"), e.get("artist"),
                                                        e.get("title"), e.get("minutesAgo")))
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    seen, there = last_seen_from_file(OUT), {}
    nd, fails = None, 0
    while not STOP.exists():
        if not _switch_on():   # 30 Nov 2026: "nowplaying_poll" player switch off = idle (re-checked every 30 s, no restart needed)
            time.sleep(30)
            continue
        try:
            nd = nd or login()
            rows = starts(entries(nd), seen, time.time(), poll, there)
            if rows:
                with open(OUT, "a", encoding="utf-8") as f:
                    for r in rows:
                        f.write(json.dumps(r, ensure_ascii=False) + "\n")
            fails = 0
        except Exception as ex:  # server restarting, network blip: back off, log one line, try again
            nd, fails = None, fails + 1
            if fails in (1, 10, 100):
                print("poll failed (%d in a row): %s" % (fails, str(ex)[:200]), flush=True)
        time.sleep(poll if fails == 0 else min(300, poll * (1 + fails)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
