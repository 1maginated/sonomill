#!/usr/bin/env python3
r"""listen_receiver.py - a tiny private ListenBrainz-compatible receiver for the Web Scrobbler browser extension (15 Nov 2026).

Plays you make on YouTube / YouTube Music on the laptop are sent here by the extension and appended to
digest\youtube-listens.jsonl (private; digest\ is kept out of git). Nothing is forwarded anywhere. It never touches Navidrome,
the library or any tag. ytlistens.py reads the file.

Speaks just enough of the ListenBrainz API:  GET /1/validate-token   and   POST / or /1/submit-listens (listen_type single,
import, playing_now). Every submit request needs the header  Authorization: Token <token>.
'playing_now' (15 Dec 2026, roadmap 43) is not a listen: the song the browser just started is kept per account in
digest\browser-nowplaying.json (one small file, replaced each time), so the dashboard's Now playing shows it at once
instead of about halfway through, when Web Scrobbler sends the listen. ytlistens.now_playing() reads it.
The token is generated on first start and kept in listen-receiver.token (ASCII, next to this file); enter it in the extension.

NETWORK EXPOSURE: by default it listens on 127.0.0.1 ONLY (this PC itself). To let the laptop reach it, the owner chooses the
address on purpose, for example the PC's Tailscale address:   python listen_receiver.py --bind 100.x.y.z
Do not bind 0.0.0.0 (all interfaces) unless you mean to. Windows Firewall rules are the owner's decision; this script changes none.

  python listen_receiver.py [--port 8766] [--bind 127.0.0.1] [--data FILE] [--token-file FILE] [--plugin-token-file FILE]

NAVIDROME PLUGIN (30 Nov 2026, section C): the Sonomill Bridge plugin (Navidrome 0.64+, prototypes/navidrome-plugin) POSTs every
player's playback reports, now-playing pings and scrobbles to  POST /plugin  with  Authorization: Token <plugin token>. That token
is its own (listen-receiver-plugin.token, made on first start) and only works on /plugin; the Web Scrobbler tokens do not. Each
track start (exact time, user, player) goes to digest\nowplaying-plugin.jsonl in the same row shape as nowplaying-api.jsonl
("src": "plugin"), which skipdata.py merges ahead of the poll. Every event, with the exact stop point and skip flag of the track
a player left, is kept in digest\playback-events.jsonl. Plugin events never reach youtube-listens.jsonl. Navidrome records the
scrobbles itself. Switch: "plugin_events" in dashboard\config.json "players" (sonopaths.player_switch); off = acknowledged, ignored.
SIMILAR SONGS (18 Dec 2026, roadmap 51 step 1): POST /similar (same plugin token) answers the plugin's similar-songs requests,
so Instant Mix, AutoPlay and Song Path in any player use Sonomill's sound vectors (sonomill/audio/similar_service.py). Set the
plugin's "Sonomill similar-songs URL" to http://<this address>:8766/similar to turn it on; leave it empty to keep Navidrome's own.

In Web Scrobbler: choose ListenBrainz > Use local instance, set API URL to  http://<bind address>:8766  and paste the
receiver token. Web Scrobbler posts to the exact URL entered; this receiver accepts both that root URL and the standard
.../1/submit-listens endpoint.
"""
import argparse, json, os, secrets, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
from sonomill.core.durable import replace_retry  # noqa: E402
HERE = sonomill.listening.app_folder()
DATA = HERE / "digest" / "youtube-listens.jsonl"
TOKEN_FILE = HERE / "listen-receiver.token"
PLUGIN_TOKEN_FILE = HERE / "listen-receiver-plugin.token"
PLUGIN_STARTS = HERE / "digest" / "nowplaying-plugin.jsonl"
PLUGIN_EVENTS = HERE / "digest" / "playback-events.jsonl"
PLAYING = HERE / "digest" / "browser-nowplaying.json"
INSTANT_MIX = HERE / "digest" / "instant-mix.json"
PLUGIN_SOURCE = "sonomill-navidrome-plugin"
MAX_BODY = 500_000
LOCK = threading.Lock()
SEEN = set()
# Multi-user slice 4 (21 Nov 2026, docs/MULTI_USER_PLAN.md 5.5): every token maps to one users.py uid and every row written
# carries "user": <uid>. The --token-file token is always the owner's (u1), so the laptop extension needs no change; other
# users' tokens come from users.secrets.json (users.receiver_tokens(), only while multi-user is on), re-read every minute.
TOKENS_TTL = 60
try:                                               # 23 Nov 2026 (multi-user cleanup): the owner's uid comes from users.py
    from sonomill.core.users import OWNER_UID
except Exception:                                  # the receiver still works without users.py (or a broken registry)
    OWNER_UID = "u1"
STARTED = int(time.time())          # /health shows it, so a restart (an update does one) can be checked
STATE = {"token": "", "tokens": {}, "tokens_t": 0.0, "data": DATA, "playing": PLAYING, "by_user": {}, "stats": {"single": 0, "import": 0, "playing_now": 0, "dupes": 0, "rejected": 0, "post_requests": 0, "options": 0, "not_found": 0},
         "plugin_token": "", "plugin_starts": PLUGIN_STARTS, "plugin_events": PLUGIN_EVENTS, "plugin_last": {},
         "plugin_stats": {"events": 0, "starts": 0, "skips": 0, "ignored": 0, "last": 0},
         "similar": None, "similar_stats": {"requests": 0, "answered": 0}, "instant_mix": INSTANT_MIX}


def note_instant_mix(kind, songs, now=None):
    """23 Dec 2026: when Navidrome last asked for Instant Mix songs, and when it last got some, for Settings > Navidrome plugin.
    Without "sonomill" in Navidrome's agents it never asks, and nothing says so. Song Path and sonic matches (sonic_*) come
    without the agents, so they prove nothing here."""
    if kind not in ("track", "album", "artist"):
        return
    now = int(time.time() if now is None else now)
    path = Path(STATE["instant_mix"])
    with LOCK:
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            row = dict(old if isinstance(old, dict) else {}, asked=now)
        except (OSError, ValueError):
            row = {"asked": now}
        if songs:
            row.update(answered=now, songs=songs)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(row), encoding="utf-8")
            replace_retry(tmp, path)
        except OSError:
            pass


def similar_index():
    """The one similar-songs index of this receiver, made on the first /similar request (roadmap 51 step 1)."""
    with LOCK:
        if STATE.get("similar") is None:
            from sonomill.audio import similar_service
            STATE["similar"] = similar_service.Index()
        return STATE["similar"]


def get_token(path):
    path = Path(path)
    if not path.exists():
        path.write_text(secrets.token_hex(16), encoding="ascii")
    return path.read_text(encoding="ascii").strip()


def tokens():
    """{token: uid}: the owner's token file plus the registry's other users. Never logged or written anywhere."""
    if time.time() - STATE["tokens_t"] > TOKENS_TTL or not STATE["tokens"]:
        m = {}
        try:
            from sonomill.core import users
            m = {t: u for t, u in users.receiver_tokens().items() if u != OWNER_UID}
        except Exception:
            m = {}                                 # a registry problem never locks the owner out
        if STATE["token"]:
            m[STATE["token"]] = OWNER_UID
        STATE["tokens"], STATE["tokens_t"] = m, time.time()
    return STATE["tokens"]


def load_seen(path):
    if not Path(path).exists():
        return
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(line)
            SEEN.add((r.get("user") or OWNER_UID, r.get("listened_at"), r.get("artist"), r.get("title")))
        except ValueError:
            pass


def extract(item):
    tm = item.get("track_metadata") or {}
    info = tm.get("additional_info") or {}
    dur = info.get("duration_ms") or (info.get("duration") * 1000 if info.get("duration") else None)
    return {"listened_at": item.get("listened_at"), "artist": tm.get("artist_name") or "", "title": tm.get("track_name") or "",
            "album": tm.get("release_name") or "", "duration_ms": dur, "origin_url": info.get("origin_url") or "",
            "music_service": info.get("music_service") or info.get("music_service_name") or "",
            "client": info.get("submission_client") or ""}


PLAYING_KEEP_S = 86400   # entries older than a day are dropped when the file is written


def save_playing(path, who, item, now=None):
    """Keep the song an account's browser just started (a Web Scrobbler 'playing_now' item) in the small JSON file
    {uid: {title, artist, duration_ms, music_service, origin_url, at}}. Written whole, through a temp file. -> the row or None."""
    now = int(time.time() if now is None else now)
    r = extract(item if isinstance(item, dict) else {})
    if not r["title"]:
        return None
    row = {"title": r["title"], "artist": r["artist"], "duration_ms": r["duration_ms"], "music_service": r["music_service"],
           "origin_url": r["origin_url"], "at": now}
    path = Path(path)
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        old = old if isinstance(old, dict) else {}
    except (OSError, ValueError):
        old = {}
    keep = {k: v for k, v in old.items() if isinstance(v, dict) and now - int(v.get("at") or 0) < PLAYING_KEEP_S}
    keep[who] = row
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(keep, ensure_ascii=False), encoding="utf-8")
        replace_retry(tmp, path)
    except OSError:
        return None
    return row


# ------------------------------------------------------------------------------------------- Navidrome plugin events
SAME_PLAY_SEC = 5      # a second "starting" report for the same song on the same player within this window is a retry


def plugin_enabled():
    try:
        import sonopaths
        return bool(sonopaths.player_switch("plugin_events"))
    except Exception:
        return True                                  # a broken config never drops plays (the default is on)


def _num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def plugin_rows(doc, last, now=None):
    """One plugin POST body -> (start rows, event row). Pure apart from updating `last`, the
    {(user, player): {"id", "t", "stopped"}} memory of what each player was last seen on.
    A start is a "starting" report, or a "playing" report for a different song than the player was on (older clients
    whose scrobble?submission=false Navidrome turns into a "playing" report), or the same song again after a stop.
    Start time: the report's timestamp minus its position, so a late first report still dates the start right.
    Raises ValueError for a body that is not a plugin event."""
    if not isinstance(doc, dict) or doc.get("source") != PLUGIN_SOURCE:
        raise ValueError("not a plugin event")
    kind = doc.get("listen_type")
    payload = doc.get("payload")
    if kind not in ("playback_report", "playing_now", "single") or not isinstance(payload, list) or not payload:
        raise ValueError("bad plugin event")
    now = time.time() if now is None else now
    user = str(doc.get("user") or "")
    tm = (payload[0] or {}).get("track_metadata") or {}
    info = tm.get("additional_info") or {}
    sid = str(info.get("navidrome_id") or "")
    pb = doc.get("playback") if isinstance(doc.get("playback"), dict) else {}
    ended = doc.get("ended") if isinstance(doc.get("ended"), dict) else None
    player = str(pb.get("player_name") or info.get("media_player") or pb.get("player_id") or "unknown")
    ev = {"received": int(now), "kind": kind, "user": user, "player": player, "player_id": str(pb.get("player_id") or ""),
          "id": sid, "artist": tm.get("artist_name") or "", "title": tm.get("track_name") or "",
          "state": pb.get("state") or "", "position_ms": pb.get("position_ms"), "duration_ms": info.get("duration_ms")}
    if kind == "single":
        ev["listened_at"] = (payload[0] or {}).get("listened_at")
    if ended:
        ev["ended"] = {k: ended.get(k) for k in ("navidrome_id", "title", "artist", "position_ms", "duration_ms",
                                                 "progress", "skipped", "reason")}
    starts = []
    if kind != "playback_report" or not sid or not user or not ev["title"]:
        return starts, ev                            # now-playing pings carry no player; scrobbles are Navidrome's own
    state = str(ev["state"]).lower()
    key = (user, player)
    seen = last.get(key) or {}
    ts = _num(pb.get("timestamp"), _num(doc.get("sent_at"), now))
    pos = max(0.0, (_num(pb.get("position_ms"), 0.0) or 0.0) / 1000.0)
    t = round(ts - pos, 1)
    new = False
    if state == "starting":
        new = not (seen.get("id") == sid and not seen.get("stopped") and abs(t - (seen.get("t") or -1e9)) < SAME_PLAY_SEC)
    elif state == "playing":
        new = seen.get("id") != sid or bool(seen.get("stopped"))
    if new:
        starts.append({"t": t, "user": user, "player": player, "artist": ev["artist"], "title": ev["title"], "id": sid,
                       "src": "plugin", "player_id": ev["player_id"]})
        last[key] = {"id": sid, "t": t, "stopped": False}
    elif state in ("stopped", "expired") and seen.get("id") == sid:
        seen["stopped"] = True
    elif state in ("playing", "paused") and seen.get("id") == sid:
        seen["stopped"] = False
    return starts, ev


def load_plugin_last(path):
    """{(user, player): ...} from the last start rows written, so a restart does not count the current song twice."""
    last = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()[-200:]
    except (FileNotFoundError, OSError):
        return last
    for line in lines:
        try:
            r = json.loads(line)
            last[(r.get("user", ""), r.get("player", ""))] = {"id": r.get("id"), "t": r.get("t"), "stopped": False}
        except (ValueError, AttributeError):
            continue
    return last


def _append(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


class H(BaseHTTPRequestHandler):
    server_version = "listen-receiver/1"

    def log_message(self, fmt, *a):
        pass

    def _drain(self):
        """Read a POST body the handler skipped, such as on a 401 or 404.

        A reply that leaves request bytes unread makes Windows reset the
        connection when it closes, so the sender sees an aborted connection
        instead of the 401 or 404 it should have read.
        """
        if self.command != "POST" or getattr(self, "_body_read", False):
            return
        self._body_read = True
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return
        if not 0 < n <= MAX_BODY:
            return
        old = self.connection.gettimeout() if hasattr(self.connection, "gettimeout") else None
        try:
            if hasattr(self.connection, "settimeout"):
                self.connection.settimeout(2)
            self.rfile.read(n)
        except OSError:
            pass
        finally:
            if hasattr(self.connection, "settimeout"):
                self.connection.settimeout(old)

    def _send(self, code, obj):
        self._drain()
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _authed(self):
        """The uid whose token was sent, or None."""
        h = self.headers.get("Authorization", "")
        if not h.startswith("Token "):
            return None
        sent, who = h[6:].strip(), None
        for tok, uid in tokens().items():          # compare against every token so timing says nothing about which matched
            if secrets.compare_digest(sent, tok):
                who = uid
        return who

    def _plugin_authed(self):
        h = self.headers.get("Authorization", "")
        tok = STATE.get("plugin_token") or ""
        return bool(tok) and h.startswith("Token ") and secrets.compare_digest(h[6:].strip(), tok)

    def _plugin_post(self):
        if not self._plugin_authed():
            STATE["stats"]["rejected"] += 1
            return self._send(401, {"code": 401, "error": "Invalid authorization token."})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > MAX_BODY:
                raise ValueError("bad length")
            self._body_read = True
            doc = json.loads(self.rfile.read(n).decode("utf-8"))
            if not plugin_enabled():
                STATE["plugin_stats"]["ignored"] += 1
                return self._send(200, {"status": "ignored", "reason": "plugin_events is off"})
            with LOCK:
                starts, ev = plugin_rows(doc, STATE["plugin_last"])
                if starts:
                    _append(STATE["plugin_starts"], starts)
                _append(STATE["plugin_events"], [ev])
        except Exception as e:
            STATE["stats"]["rejected"] += 1
            return self._send(400, {"code": 400, "error": "bad request: %s" % e})
        ps = STATE["plugin_stats"]
        ps["events"] += 1
        ps["starts"] += len(starts)
        ps["skips"] += 1 if (ev.get("ended") or {}).get("skipped") else 0
        ps["last"] = int(time.time())
        write_status(state="listening", bind=STATE.get("bind", ""), by_user=STATE["by_user"], plugin=dict(ps))
        self._send(200, {"status": "ok"})

    def _similar_post(self):
        """Roadmap 51 step 1: the plugin's similar-songs requests (Instant Mix, AutoPlay, Song Path). Same token as
        /plugin. Answers {"songs": []} ("no opinion", Navidrome asks its next agent) until the vectors are loaded."""
        if not self._plugin_authed():
            STATE["stats"]["rejected"] += 1
            return self._send(401, {"code": 401, "error": "Invalid authorization token."})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > MAX_BODY:
                raise ValueError("bad length")
            self._body_read = True
            doc = json.loads(self.rfile.read(n).decode("utf-8"))
            if not isinstance(doc, dict):
                raise ValueError("not an object")
        except Exception as e:
            STATE["stats"]["rejected"] += 1
            return self._send(400, {"code": 400, "error": "bad request: %s" % e})
        try:
            from sonomill.audio import similar_service
            idx = similar_index()
            out = similar_service.answer(doc, idx.get())
        except Exception as e:                      # never let a broken index stop the player: Navidrome moves on
            STATE["similar_error"] = "%s: %s" % (type(e).__name__, e)
            out = {"songs": []}
        STATE["similar_stats"]["requests"] += 1
        STATE["similar_stats"]["answered"] += 1 if out["songs"] else 0
        note_instant_mix(doc.get("kind"), len(out["songs"]))
        self._send(200, out)

    def do_OPTIONS(self):
        STATE["stats"]["options"] += 1
        self._send(204, {})

    def _route_path(self):
        path = self.path.split("?")[0].rstrip("/")
        # funnelstat.py can publish this receiver below /listen/; Web Scrobbler sends to that exact base URL.
        if path == "/listen":
            return ""
        if path.startswith("/listen/"):
            return path[len("/listen"):]
        return path

    def do_GET(self):
        path = self._route_path()
        if path in ("", "/health"):
            # no per-user numbers here: /health needs no token and other listeners can reach this port (slice 4)
            return self._send(200, {"status": "ok", "service": "listen-receiver", "started": STARTED, "stats": dict(STATE["stats"]),
                                    "plugin": {k: STATE["plugin_stats"][k] for k in ("events", "starts", "last")},
                                    "similar": dict(STATE["similar_stats"])})
        if path.endswith("/1/validate-token"):
            who = self._authed()
            if who:
                return self._send(200, {"code": 200, "message": "Token valid.", "valid": True, "user_name": "owner" if who == OWNER_UID else who})
            return self._send(200, {"code": 200, "message": "Token invalid.", "valid": False})
        STATE["stats"]["not_found"] += 1
        self._send(404, {"code": 404, "error": "not found"})

    def do_POST(self):
        STATE["stats"]["post_requests"] += 1
        path = self._route_path()
        if path in ("/plugin", "/plugin/listen"):
            return self._plugin_post()
        if path in ("/similar", "/plugin/similar"):
            return self._similar_post()
        # Web Scrobbler treats its custom API URL as the full POST endpoint and
        # sends to the root URL as entered. Also retain the standard LB route.
        if path not in ("", "/1") and not path.endswith("/1/submit-listens"):
            STATE["stats"]["not_found"] += 1
            return self._send(404, {"code": 404, "error": "not found"})
        who = self._authed()
        if not who:
            STATE["stats"]["rejected"] += 1
            return self._send(401, {"code": 401, "error": "Invalid authorization token."})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > MAX_BODY:
                raise ValueError("bad length")
            self._body_read = True
            doc = json.loads(self.rfile.read(n).decode("utf-8"))
            kind = doc.get("listen_type")
            payload = doc.get("payload")
            if kind not in ("single", "import", "playing_now") or not isinstance(payload, list):
                raise ValueError("bad document")
        except Exception as e:
            STATE["stats"]["rejected"] += 1
            return self._send(400, {"code": 400, "error": "bad request: %s" % e})
        if kind == "playing_now":
            STATE["stats"]["playing_now"] += 1
            with LOCK:
                if payload:
                    save_playing(STATE["playing"], who, payload[0])
            return self._send(200, {"status": "ok"})
        rows = []
        with LOCK:
            for item in payload:
                r = extract(item)
                if not r["title"] or not isinstance(r["listened_at"], int):
                    continue
                key = (who, r["listened_at"], r["artist"], r["title"])
                if key in SEEN:
                    STATE["stats"]["dupes"] += 1
                    continue
                SEEN.add(key)
                r["received"] = int(time.time())
                r["user"] = who
                rows.append(r)
            if rows:
                STATE["data"].parent.mkdir(parents=True, exist_ok=True)
                with open(STATE["data"], "a", encoding="utf-8") as f:
                    for r in rows:
                        f.write(json.dumps(r, ensure_ascii=False) + "\n")
        STATE["stats"][kind] += len(rows)
        if rows:   # per-user counts go only to the local status file (digest\, this PC), for feedhealth
            STATE["by_user"][who] = {"rows": STATE["by_user"].get(who, {}).get("rows", 0) + len(rows), "last": int(time.time())}
            write_status(state="listening", bind=STATE.get("bind", ""), by_user=STATE["by_user"], plugin=dict(STATE["plugin_stats"]))
        self._send(200, {"status": "ok"})


STATUS = HERE / "digest" / "listen-receiver-status.json"


def write_status(**kw):
    """Small status file for Boot Check, the Server health card and morning-check.py. Never holds the token."""
    try:
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATUS.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(kw, updated=int(time.time()))), encoding="utf-8")
        replace_retry(tmp, STATUS)
    except OSError:
        pass


class Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second copy bind a port that is already listening (checked 21 Nov 2026),
    # so two receivers could split the listens. Without it a second bind fails with WinError 10048.
    # 25 Dec 2026: on Linux it never allows a second copy, and without it a restart was refused for up to a minute while the
    # last requests' connections ran out ("another copy is running"), so plays were lost.
    allow_reuse_address = os.name != "nt"


def bind_with_wait(host, port):
    """21 Nov 2026: at logon the task used to start before Tailscale had its address, the bind failed
    ('cannot assign requested address', WinError 10049) and the receiver exited for good (down 20 Nov 12:11 to
    21 Nov 00:38). Now an address that does not exist yet is retried every 15 s, then every 60 s after 10 min,
    for as long as it takes. A port already in use (another copy running) still exits at once."""
    started, tries = time.time(), 0
    while True:
        tries += 1
        try:
            srv = Server((host, port), H)
            STATE["bind"] = "%s:%d" % (host, port)
            write_status(state="listening", bind="%s:%d" % (host, port), tries=tries, waited_s=int(time.time() - started))
            return srv
        except OSError as e:
            code = getattr(e, "winerror", None) or e.errno
            if code in (10048, 98):  # address already in use
                write_status(state="port_in_use", bind="%s:%d" % (host, port), tries=tries, error=str(e))
                print("listen_receiver: port %d already in use; another copy is running?" % port, flush=True)
                return None
            write_status(state="waiting_for_address", bind="%s:%d" % (host, port), tries=tries,
                         waited_s=int(time.time() - started), error=str(e))
            time.sleep(15 if time.time() - started < 600 else 60)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("SONO_RECEIVER_PORT") or 8766))   # 1 Dec 2026: configurable
    ap.add_argument("--bind", default="127.0.0.1", help="address to listen on; default is this PC only")
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--token-file", default=str(TOKEN_FILE))
    ap.add_argument("--plugin-token-file", default=str(PLUGIN_TOKEN_FILE))
    a = ap.parse_args()
    STATE["token"] = get_token(a.token_file)
    STATE["plugin_token"] = get_token(a.plugin_token_file)
    STATE["plugin_last"] = load_plugin_last(STATE["plugin_starts"])
    STATE["data"] = Path(a.data)
    load_seen(a.data)
    srv = bind_with_wait(a.bind, a.port)
    if srv is None:
        return 1
    print("listen_receiver: listening on %s:%d, data %s, token in %s (not shown)" % (a.bind, a.port, a.data, a.token_file), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
