#!/usr/bin/env python3
r"""taste_sources.py (15 Dec 2026, roadmap item 42a): opt-in taste sources a listener connects for themselves.

Plan: docs/designs/taste-connectors-42.md (approved by the owner on 15 Dec). This first part is the shared frame and
Last.fm; Google Takeout (42b) and MyAnimeList (42c) come on their own PRs.

What it does
- A listener connects Last.fm on the listener page (You > Taste sources) by typing their Last.fm user name. Nothing is read
  before that. Only their PUBLIC profile is read, with the server's own Last.fm key (Settings > Services and keys): top
  tracks of the last 6 months, loved tracks and the last 90 days of scrobbles. No password and no token is ever asked for
  or stored.
- What is kept is reduced to artist, title, a count or a date: per listener in users.state_path("taste/..."), so the owner's
  is digest\taste\ and everyone else's digest\users\<uid>\taste\. "Disconnect and delete" removes the file at once.
- recommend.py asks signals() for a bonus per library song, capped by the listener's level: "little" lets the sources make
  up at most 10% of a song's score, "more" at most 20%, "off" none. discovery.py asks discovery_picks() for songs the
  listener plays elsewhere but doesn't have, for at most a quarter of their weekly trial songs, after their usual picks.
- Scrobbles that are Sonomill's own plays (Navidrome scrobbling to Last.fm) are left out by signals(): same song within
  10 minutes of a play in Sonomill's log.

Run by the scheduler every 8 minutes (library-sync, step "taste"): `python taste_sources.py update --due` reads every
source that asked for "Update now" or is a week old, for every listener, and does nothing otherwise.
  python taste_sources.py status [--uid UID]
  python taste_sources.py update --due | --uid UID
Standard library only. No network request is made unless a listener connected a source.
"""
import argparse
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import safepath  # noqa: E402
import users as _users  # noqa: E402

SOURCES = ("lastfm",)                                  # 42b adds "takeout", 42c "mal"
NAMES = {"lastfm": "Last.fm"}
LEVELS = {"off": 0.0, "little": 0.10, "more": 0.20}   # most of a song's score the sources together can make up
DEFAULT_LEVEL = "little"
DISCOVERY_SHARE = 0.25                                 # at most a quarter of a listener's weekly trial songs
WEEK_S = 7 * 86400
RECENT_DAYS = 90
SAME_PLAY_S = 600                                      # a scrobble this close to a Sonomill play of the same song is ours
TOP_LIMIT, LOVED_LIMIT, RECENT_PAGES = 200, 200, 5     # Last.fm pages of 200; 1000 recent scrobbles at most
USER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{1,14}$")  # Last.fm user names: 2 to 15, letter first
API = "https://ws.audioscrobbler.com/2.0/"


class TasteError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


# ------------------------------------------------------------------------------------------------ files
def folder(uid=None):
    return _users.state_path("taste", uid)


def _index_path(uid=None):
    return folder(uid) / "sources.json"


DATA_FILES = {"lastfm": "lastfm.json"}     # fixed names: a request only picks one of these, never builds a path


def data_path(uid, source):
    name = DATA_FILES.get(source)
    if not name:
        raise TasteError(400, "Unknown source.")
    base = folder(uid)
    p = safepath.inside(base, name)              # code scanning: the path stays inside the listener's taste folder
    if not p:
        raise TasteError(400, "Unknown source.")
    return Path(p)


def _read(p, default):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except Exception:
        return default


def _write(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def load(uid=None):
    """{"level": "off|little|more", "sources": {source: {"user", "connected_at", "updated_at", "wanted_at", "matched",
    "error"}}}. Missing or unreadable means nothing is connected."""
    d = _read(_index_path(uid), {})
    level = d.get("level") if d.get("level") in LEVELS else DEFAULT_LEVEL
    src = {k: v for k, v in (d.get("sources") or {}).items() if k in SOURCES and isinstance(v, dict)}
    return {"level": level, "sources": src}


def _save(uid, d):
    _write(_index_path(uid), {"level": d["level"], "sources": d["sources"]})


# ------------------------------------------------------------------------------------------------ admin switches
def allowed(source, cfg=None):
    """The admin's switch (dashboard\\config.json listener_dashboard.taste_<source>, default on)."""
    if cfg is None:
        try:
            from sonoweb import settings as S
            cfg = S.dash()
        except Exception:
            cfg = {}
    return bool(cfg.get("taste_" + source, True))


# ------------------------------------------------------------------------------------------------ listener actions
def connect(uid, source, name, now=None, cfg=None):
    """Connect a source by its public user name. The first read happens on the next scheduler run (within 8 minutes)."""
    if source not in SOURCES:
        raise TasteError(400, "Unknown source.")
    if not allowed(source, cfg):
        raise TasteError(403, "%s is switched off on this server." % NAMES[source])
    name = str(name or "").strip()
    if not USER_RE.match(name):
        raise TasteError(400, "That doesn't look like a %s user name." % NAMES[source])
    now = now or time.time()
    d = load(uid)
    old = d["sources"].get(source) or {}
    if old.get("user", "").lower() != name.lower():
        try:
            data_path(uid, source).unlink()
        except FileNotFoundError:
            pass
        old = {}
    d["sources"][source] = {"user": name, "connected_at": old.get("connected_at") or now, "updated_at": old.get("updated_at"),
                            "wanted_at": now, "matched": old.get("matched", 0), "error": ""}
    _save(uid, d)
    return d


def disconnect(uid, source):
    """Disconnect and delete: the entry and the source's data file go at once."""
    if source not in SOURCES:
        raise TasteError(400, "Unknown source.")
    d = load(uid)
    d["sources"].pop(source, None)
    _save(uid, d)
    try:
        data_path(uid, source).unlink()
    except FileNotFoundError:
        pass
    return d


def ask_update(uid, source, now=None):
    d = load(uid)
    s = d["sources"].get(source)
    if not s:
        raise TasteError(404, "%s isn't connected." % NAMES.get(source, "That source"))
    s["wanted_at"] = now or time.time()
    _save(uid, d)
    return d


def set_level(uid, level):
    if level not in LEVELS:
        raise TasteError(400, "Pick Off, A little or More.")
    d = load(uid)
    d["level"] = level
    _save(uid, d)
    return d


def cap(uid=None):
    """The share of a song's score the sources may make up for this listener; 0 when nothing is connected."""
    d = load(uid)
    if not d["sources"]:
        return 0.0
    return LEVELS[d["level"]]


def forget_user(uid):
    """Removing a listener removes their taste folder."""
    f = folder(uid)
    if f.is_dir():
        for p in f.iterdir():
            if p.is_file():
                p.unlink()
        try:
            f.rmdir()
        except OSError:
            pass


# ------------------------------------------------------------------------------------------------ Last.fm
def _ua():
    try:
        import sonokeys
        return sonokeys.user_agent("taste")
    except Exception:
        return "Sonomill (https://github.com/1maginated/sonomill)"


def _http(params, key, opener=None):
    q = dict(params, api_key=key, format="json")
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(q), headers={"User-Agent": _ua()})
    with (opener or urllib.request.urlopen)(req, timeout=15) as r:
        return json.load(r)


def _lfm_key():
    try:
        import sonokeys
        return sonokeys.get("lastfm_api_key") or ""
    except Exception:
        return ""


def _tracks(rows, with_date=False):
    out = []
    for t in rows if isinstance(rows, list) else [rows] if isinstance(rows, dict) else []:
        art = t.get("artist") or {}
        art = art.get("name") or art.get("#text") if isinstance(art, dict) else art
        title = t.get("name") or ""
        if not art or not title or (t.get("@attr") or {}).get("nowplaying"):
            continue
        row = {"artist": str(art)[:200], "title": str(title)[:200]}
        if with_date:
            try:
                row["uts"] = int((t.get("date") or {}).get("uts"))
            except (TypeError, ValueError):
                continue
        else:
            try:
                row["count"] = int(t.get("playcount") or 1)
            except (TypeError, ValueError):
                row["count"] = 1
        out.append(row)
    return out


def fetch_lastfm(name, now, key, http=None):
    """The public profile's top tracks (6 months), loved tracks and last 90 days of scrobbles, reduced. Raises TasteError
    with a plain message when the user doesn't exist, the profile is private or the server has no Last.fm key."""
    if not key:
        raise TasteError(503, "This server has no Last.fm key yet. Ask the admin to add one in Settings > Services and keys.")
    http = http or _http

    def ask(params):
        d = http(params, key)
        if isinstance(d, dict) and d.get("error"):
            code = d.get("error")
            if code == 6:
                raise TasteError(404, "Last.fm has no user called %s." % name)
            if code == 17:
                raise TasteError(403, "%s's Last.fm listening is private. Make it public in Last.fm's privacy settings, "
                                      "or disconnect it here." % name)
            raise TasteError(502, "Last.fm didn't answer properly (error %s). It will try again later." % code)
        return d or {}

    top = _tracks((ask({"method": "user.gettoptracks", "user": name, "period": "6month", "limit": TOP_LIMIT})
                   .get("toptracks") or {}).get("track") or [])
    loved = _tracks((ask({"method": "user.getlovedtracks", "user": name, "limit": LOVED_LIMIT})
                     .get("lovedtracks") or {}).get("track") or [], with_date=True)
    recent, since = [], int(now - RECENT_DAYS * 86400)
    for page in range(1, RECENT_PAGES + 1):
        r = ask({"method": "user.getrecenttracks", "user": name, "from": since, "limit": 200, "page": page})
        block = r.get("recenttracks") or {}
        recent += _tracks(block.get("track") or [], with_date=True)
        try:
            pages = int((block.get("@attr") or {}).get("totalPages") or 1)
        except (TypeError, ValueError):
            pages = 1
        if page >= pages:
            break
    return {"user": name, "fetched_at": now, "top": top, "loved": loved, "recent": recent}


# ------------------------------------------------------------------------------------------------ matching
_BRACKET = re.compile(r"[\(\[][^\)\]]*[\)\]]")
_FEAT = re.compile(r"\s+(feat\.?|ft\.?|featuring|with)\s.*$", re.I)


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = _FEAT.sub("", _BRACKET.sub(" ", s))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def norm_artist(s):
    s = re.split(r"\s*(?:,|&|\bx\b|\band\b|•)\s*", str(s or ""), maxsplit=1)[0]
    return norm(s)


def _plays_index(songs, sonomill_plays):
    out = {}
    for t, sid in sonomill_plays or ():
        s = songs.get(sid)
        if s:
            out.setdefault((norm_artist(s.get("artist")), norm(s.get("title"))), []).append(float(t))
    return out


def _ours(row, played):
    times = played.get((norm_artist(row["artist"]), norm(row["title"])))
    return bool(times) and any(abs(row["uts"] - t) <= SAME_PLAY_S for t in times)


def taste_counts(uid, songs=None, sonomill_plays=None):
    """{(artist, title): (strength 0..1, reason)} and {artist: strength} from every connected source."""
    d = load(uid)
    tracks, artists = {}, {}
    if "lastfm" in d["sources"] and allowed("lastfm"):
        data = _read(data_path(uid, "lastfm"), {})
        played = _plays_index(songs or {}, sonomill_plays)

        def put(key, v, why):
            if v > tracks.get(key, (0, ""))[0]:
                tracks[key] = (v, why)

        for r in data.get("loved") or []:
            put((norm_artist(r["artist"]), norm(r["title"])), 1.0, "you loved this on Last.fm")
        top = data.get("top") or []
        for i, r in enumerate(top):
            put((norm_artist(r["artist"]), norm(r["title"])), 0.9 - 0.5 * i / max(1, len(top)), "one of your top songs on Last.fm")
        recent = [r for r in data.get("recent") or [] if not _ours(r, played)]
        counts = {}
        for r in recent:
            k = (norm_artist(r["artist"]), norm(r["title"]))
            counts[k] = counts.get(k, 0) + 1
            a = norm_artist(r["artist"])
            artists[a] = artists.get(a, 0) + 1
        for k, n in counts.items():
            put(k, min(0.8, 0.3 + 0.1 * n), "you play this on Last.fm")
        for r in top:
            a = norm_artist(r["artist"])
            artists[a] = artists.get(a, 0) + int(r.get("count") or 1)
        top_artist = max(artists.values()) if artists else 0
        artists = {a: 0.15 + 0.25 * n / top_artist for a, n in artists.items() if a} if top_artist else {}
    return tracks, artists


def signals(uid, songs, sonomill_plays=None):
    """{sid: (strength 0..1, reason)} for library songs. recommend.py turns it into a capped share of the score."""
    if not cap(uid):
        return {}
    tracks, artists = taste_counts(uid, songs, sonomill_plays)
    if not tracks and not artists:
        return {}
    out = {}
    for sid, s in songs.items():
        a, t = norm_artist(s.get("artist")), norm(s.get("title"))
        hit = tracks.get((a, t))
        if hit:
            out[sid] = hit
        elif a in artists:
            out[sid] = (artists[a], "you play %s on Last.fm" % (s.get("artist") or "this artist"))
    return out


def boost(score, strength, share):
    """A song's score with the sources' part capped at `share` of the result: the bonus is share*strength of the final
    score, never more (score / (1 - share*strength)). Zero or negative scores are left alone."""
    part = max(0.0, min(1.0, strength)) * max(0.0, min(0.5, share))
    if score <= 0 or part <= 0:
        return score
    return score / (1.0 - part)


def discovery_picks(uid, known, limit):
    """Songs the listener plays elsewhere and doesn't have: [(artist, title, reason)], strongest first. `known(artist,
    title)` says whether a song is already in the library, on trial or cooling down."""
    if limit <= 0 or not cap(uid):
        return []
    d = load(uid)
    if "lastfm" not in d["sources"] or not allowed("lastfm"):
        return []
    data = _read(data_path(uid, "lastfm"), {})
    rows = [(r, 1.0, "loved on Last.fm") for r in data.get("loved") or []]
    top = data.get("top") or []
    rows += [(r, 0.9 - 0.5 * i / max(1, len(top)), "top song on Last.fm") for i, r in enumerate(top)]
    rows.sort(key=lambda x: -x[1])
    out, seen = [], set()
    for r, _v, why in rows:
        k = (norm_artist(r["artist"]), norm(r["title"]))
        if k in seen or known(r["artist"], r["title"]):
            continue
        seen.add(k)
        out.append((r["artist"], r["title"], why))
        if len(out) >= limit:
            break
    return out


def discovery_limit(weekly_cap):
    return int(weekly_cap * DISCOVERY_SHARE)


# ------------------------------------------------------------------------------------------------ updates
def due(entry, now):
    if not entry:
        return False
    if entry.get("wanted_at") and (not entry.get("updated_at") or entry["wanted_at"] > entry["updated_at"]):
        return True
    return not entry.get("updated_at") or now - entry["updated_at"] >= WEEK_S


def update(uid, source, now=None, fetch=None, key=None):
    """Read one source now. Errors are kept on the entry for the listener page; the old data stays until a read works."""
    now = now or time.time()
    d = load(uid)
    s = d["sources"].get(source)
    if not s:
        return None
    if not allowed(source):
        return s
    try:
        data = (fetch or fetch_lastfm)(s["user"], now, key if key is not None else _lfm_key())
        _write(data_path(uid, source), data)
        s.update(updated_at=now, error="", matched=len(data.get("top", [])) + len(data.get("loved", [])) + len(data.get("recent", [])))
    except TasteError as e:
        s.update(updated_at=now, error=e.msg)
    except Exception as e:
        s.update(updated_at=now, error="Last.fm couldn't be reached (%s). It will try again later." % type(e).__name__)
    d = dict(load(uid))                                     # the listener may have changed something meanwhile
    if source in d["sources"] and d["sources"][source].get("user") == s["user"]:
        d["sources"][source].update({k: s[k] for k in ("updated_at", "error", "matched")})
        _save(uid, d)
    return s


def update_due(now=None, uids=None):
    now = now or time.time()
    done = 0
    for uid in uids if uids is not None else [u["uid"] for u in _users.all()]:
        for source, entry in load(uid)["sources"].items():
            if due(entry, now) and allowed(source):
                r = update(uid, source, now)
                done += 1
                print("%s %s: %s" % (uid, source, r.get("error") or "ok, %d rows" % r.get("matched", 0)))
    return done


def view(uid, cfg=None):
    """What the listener page shows. Never the data itself, only counts and times."""
    d = load(uid)
    rows = []
    for source in SOURCES:
        s = d["sources"].get(source)
        rows.append({"id": source, "name": NAMES[source], "allowed": allowed(source, cfg), "connected": bool(s),
                     "user": (s or {}).get("user", ""), "updated_at": (s or {}).get("updated_at"),
                     "pending": bool(s and (s.get("wanted_at") or 0) > (s.get("updated_at") or 0)),
                     "matched": (s or {}).get("matched", 0), "error": (s or {}).get("error", "")})
    return {"level": d["level"], "levels": [{"id": k, "share": v} for k, v in LEVELS.items()], "sources": rows}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    u = sub.add_parser("update")
    u.add_argument("--due", action="store_true")
    u.add_argument("--uid")
    st = sub.add_parser("status")
    st.add_argument("--uid")
    fg = sub.add_parser("forget", help="delete a listener's taste folder (after users-admin.py remove)")
    fg.add_argument("--uid", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "forget":
        forget_user(a.uid)
        print("%s: taste sources deleted" % a.uid)
        return 0
    if a.cmd == "update":
        if a.uid:
            for source in load(a.uid)["sources"]:
                update(a.uid, source)
            return 0
        n = update_due()
        if n:
            print("Taste sources read: %d" % n)
        return 0
    uids = [a.uid] if getattr(a, "uid", None) else [u["uid"] for u in _users.all()]
    for uid in uids:
        v = view(uid)
        on = [s for s in v["sources"] if s["connected"]]
        print("%s: level %s, %s" % (uid, v["level"], ", ".join("%s (%s)" % (s["name"], s["error"] or "ok") for s in on) or "nothing connected"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
