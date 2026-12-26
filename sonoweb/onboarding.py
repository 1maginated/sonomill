r"""First-login onboarding (30 Nov 2026): genres the server actually has -> artists -> about 10 keep-or-skip previews ->
an instant Starter Mix. Every step can be skipped.

Picks become taste-layer events with their own fading (settings onboarding.half_life_days, 14 by default), stored here
and read by taste.py (onboarding_events). Genre pick = a small boost (w_genre) on up to 10 of that genre's songs, artist
pick = w_artist on the artist's top 5 server songs, keep = like (w_keep), skip = mild dislike (w_skip). They never enter
the 90-day long memory at full strength: after two to three weeks real listening has taken over. "Clear them"
(You > Your starting picks) deletes only these events.

When the pool holds fewer than min_server_songs songs (a brand-new server, or pool "own" for a new listener), genres come
from a fixed list and artists from YouTube Music, previews are skipped, and the Starter Mix fills from starter requests.

Tables live in the request database (reqqueue.connect): onboarding (one row per Navidrome user) and onb_events.
"""
import json, re, time
from pathlib import Path

from . import catalog, reqqueue, settings as S
from sonomill.core.durable import replace_retry

FIXED_GENRES = ["Hip Hop", "Pop", "R&B", "Rock", "Indie", "Electronic", "House", "Drum & Bass", "Phonk", "Trap", "Drill",
                "Afrobeats", "Dancehall", "Reggae", "Latin", "K-Pop", "J-Pop", "Anime", "Metal", "Jazz", "Soul", "Gospel",
                "Country", "Lo-fi", "Classical", "Soundtrack"]
STARTER_NAME = "Starter Mix"

SCHEMA = """
create table if not exists onboarding (nd_user text primary key, uid text, username text, started real, finished real,
  data text default '{}');
create table if not exists onb_events (nd_user text, uid text, sid text, t real, weight real, why text);
create index if not exists onb_uid on onb_events (uid);
"""


def connect():
    con = reqqueue.connect()
    con.executescript(SCHEMA)
    return con


def state(user, con=None):
    own = con is None
    con = con or connect()
    try:
        row = con.execute("select * from onboarding where nd_user = ?", (user["id"],)).fetchone()
        if not row:
            return {"done": False, "started": None, "finished": None, "picks": {}}
        return {"done": bool(row["finished"]), "started": row["started"], "finished": row["finished"],
                "picks": json.loads(row["data"] or "{}")}
    finally:
        if own:
            con.close()


_HIST = {}
ONBOARDING_SINCE = "2026-12-01"    # listeners added from this day on came with the welcome steps


def has_history(user, ttl=300):
    """True when this listener already has real history, so the new-listener setup must not open by itself (30 Nov 2026
    fix): the owner, any plays in their nightly digest, a source playlist with a link, or songs already in their library.
    Cached for a few minutes per uid. Any error counts as history: an existing listener must never be pushed into setup."""
    uid = user.get("uid")
    if not uid:
        return False
    hit = _HIST.get(uid)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        from sonomill.core import users
        yes = uid == users.OWNER_UID
        if not yes:
            try:
                d = json.loads((Path(str(users.state_dir(uid))) / "digest.json").read_text(encoding="utf-8-sig"))
                yes = int(((d.get("history") or {}).get("plays")) or 0) > 0 or int(((d.get("library") or {}).get("songs")) or 0) > 0
            except (OSError, ValueError):
                pass
        if not yes:
            try:
                rec = users.get(uid)
            except KeyError:
                rec = {}
            # 21 Dec 2026 (onboarding testing, 4): Add someone asks for a playlist link, so a link alone no longer counts for a
            # listener added since the welcome steps came (1 Dec 2026); older records keep the 30 Nov rule
            added = str(rec.get("added") or "")
            if not added or added < ONBOARDING_SINCE:
                yes = any(users.source_url(uid, s.get("id")) for s in rec.get("sources") or [])
    except Exception:
        yes = True
    _HIST[uid] = (time.time(), yes)
    return yes


def skip(user, now=None, con=None):
    """"Skip setup": mark onboarding done and write nothing else. No Starter Mix, no picks, no taste events, no requests.
    Picks from an earlier run stay as they were (Clear them, on You, deletes them)."""
    now = now or time.time()
    own = con is None
    con = con or connect()
    try:
        con.execute("insert into onboarding (nd_user, uid, username, started, finished, data) values (?,?,?,?,?,?) "
                    "on conflict(nd_user) do update set finished = excluded.finished",
                    (user["id"], user.get("uid") or "", user["username"], now, now, json.dumps({"skipped": True})))
        con.commit()
    finally:
        if own:
            con.close()
    return {"mix": 0, "requests": 0, "message": "Setup skipped. Nothing was added; your own listening shapes your mixes."}


def pool(user):
    cfg = S.onboarding()
    pool_ = cfg["pool"]
    try:                                    # 30 Nov 2026 (#17): the listener's own choice on the Home tab wins
        from sonoweb import mydash
        pool_ = (mydash.user_pool(user["uid"]) if user.get("uid") else None) or pool_
    except Exception:
        pass
    songs = catalog.load(user.get("uid"), pool_)
    return songs, len(songs) < cfg["min_server_songs"]


def genres(user):
    cfg = S.onboarding()
    songs, online = pool(user)
    if online:
        return {"mode": "online", "genres": [{"genre": g, "count": 0, "covers": []} for g in FIXED_GENRES]}
    return {"mode": "server", "genres": catalog.genre_tiles(songs, cfg["min_genre_songs"])}


def artists(user, chosen):
    songs, online = pool(user)
    if online:
        return {"mode": "online", "artists": online_artists(chosen)}
    return {"mode": "server", "artists": catalog.artists_for(songs, chosen)}


def _fold(s):
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum())


def suggestable(name, genres):
    """21 Dec 2026 (onboarding testing, 10): YouTube Music's artist search for a genre also returns its own auto channels
    ("Hip Hop Romanesc - Topic") and channels named after a genre ("Hip Hop Beats"). Neither is an artist to follow.
    genres: the genre searched, or every genre the listener picked."""
    n = str(name or "").strip()
    if not n or n.lower().endswith(" - topic"):
        return False
    low = n.lower()
    for g in ([genres] if isinstance(genres, str) else list(genres or [])):
        words = [w for w in re.findall(r"[a-z0-9]+", str(g or "").lower()) if len(w) > 2 or w.isdigit()]
        if words and all(re.search(r"\b%s\b" % re.escape(w), low) for w in words):
            return False
    return True


def online_artists(chosen, per_genre=6):
    out, seen = [], set()
    try:
        from . import songsearch
        yt = songsearch._ytmusic()
        for g in list(chosen)[:6]:
            for a in yt.search(g, filter="artists", limit=per_genre + 4)[:per_genre + 4]:
                name = (a.get("artist") or a.get("title") or "").strip()
                key = a.get("browseId") or _fold(name)
                if not suggestable(name, chosen) or key in seen or _fold(name) in seen:
                    continue
                seen.update({key, _fold(name)})
                out.append({"artist": name, "count": 0, "cover": "", "online": True,
                            "thumb": songsearch._thumb(a.get("thumbnails"))})
    except Exception:
        pass
    return out


def previews(user, chosen_genres, chosen_artists):
    cfg = S.onboarding()
    songs, online = pool(user)
    if online or cfg["previews"] <= 0:
        return []
    picked = catalog.spread_pick(songs, chosen_genres, chosen_artists, cfg["previews"], per_artist=1,
                                 seed="%s-%d" % (user["id"], int(time.time() // 3600)))
    return [{"sid": s["sid"], "nd_id": s["nd_id"], "title": s["title"], "artist": s["artist"],
             "duration": s["duration"], "file": s["file"]} for s in picked]


def make_events(songs, picks, cfg, now):
    """Pure: [(sid, t, weight, why)] for the picks."""
    from collections import defaultdict
    ev = {}
    by_genre = defaultdict(list)
    for s in sorted(songs, key=lambda s: -s["plays"]):
        for g in s["genres"]:
            by_genre[g].append(s)
    for g in picks.get("genres") or []:
        for s in by_genre.get(g, [])[:10]:
            ev.setdefault(s["sid"], [0.0, []])
            ev[s["sid"]][0] += cfg["w_genre"]; ev[s["sid"]][1].append("genre")
    arts = {catalog._fold(a) for a in picks.get("artists") or []}
    per = defaultdict(int)
    for s in sorted(songs, key=lambda s: -s["plays"]):
        a = catalog._fold(s["artist"])
        if a in arts and per[a] < 5:
            per[a] += 1
            ev.setdefault(s["sid"], [0.0, []])
            ev[s["sid"]][0] += cfg["w_artist"]; ev[s["sid"]][1].append("artist")
    for sid in picks.get("kept") or []:
        ev.setdefault(sid, [0.0, []])
        ev[sid][0] += cfg["w_keep"]; ev[sid][1].append("keep")
    for sid in picks.get("skipped") or []:
        ev[sid] = [cfg["w_skip"], ["skip"]]                  # a skip wins over a genre or artist boost
    return [(sid, now, round(w, 3), ",".join(why)) for sid, (w, why) in ev.items() if w]


def library_file(song):
    """The song's file under the owner's library folder (where list files may point), or None."""
    import sonopaths
    from sonomill.core import ndread
    if song.get("lib") == "/music" or ndread.same(song.get("lib"), ndread.owner_path()):
        return sonopaths.LIB / song["rel"]
    try:
        from sonomill.fetch import sources
        rel = sources._rel_on_disk(song["sid"])
        return sonopaths.LIB / rel if rel else None
    except Exception:
        return None


def write_starter(uid, mix):
    """Write the Starter Mix list file for this person (replacing an earlier one). -> number of songs written."""
    import sonopaths
    lib = sonopaths.LIB
    if uid == "u1":
        f = lib / (reqqueue.OWNER_LIST_PREFIX + STARTER_NAME + ".m3u8")
        prefix = ""
    else:
        f = lib / "_playlists" / uid / (STARTER_NAME + ".m3u8")
        prefix = "../../"
    lines = ["#EXTM3U"]
    for s in mix:
        p = library_file(s)
        if p and p.exists():
            lines.append(prefix + p.resolve().relative_to(lib.resolve()).as_posix())
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    replace_retry(tmp, f)
    return len(lines) - 1


def finish(user, picks, starter_requests=None, now=None, con=None, writer=None, publisher=None):
    """Save the picks, the taste events and the Starter Mix; file starter requests for outside artists.
    picks: {"genres": [...], "artists": [...], "online_artists": [...], "kept": [sid], "skipped": [sid], "wish": "..."}.
    -> {"mix": n songs, "requests": n filed, "waiting": how many of those need an admin, "message": ...}"""
    cfg = S.onboarding()
    now = now or time.time()
    writer = writer or write_starter
    publisher = publisher or reqqueue.publish
    own = con is None
    con = con or connect()
    try:
        songs, online = pool(user)
        picks = {k: picks.get(k) for k in ("genres", "artists", "online_artists", "kept", "skipped", "wish")}
        for k in ("genres", "artists", "online_artists", "kept", "skipped"):
            picks[k] = [str(x)[:120] for x in (picks.get(k) or [])][:60]
        picks["wish"] = str(picks.get("wish") or "")[:300]
        events = make_events(songs, picks, cfg, now)
        con.execute("delete from onb_events where nd_user = ?", (user["id"],))
        con.executemany("insert into onb_events values (?,?,?,?,?,?)",
                        [(user["id"], user.get("uid") or "", sid, t, w, why) for sid, t, w, why in events])
        mix = [] if online else catalog.starter_mix(songs, picks["genres"], picks["artists"], picks["kept"],
                                                     picks["skipped"], cfg["starter_size"], cfg["per_artist"],
                                                     seed=user["id"])
        n_mix = writer(user["uid"], mix) if user.get("uid") and mix else 0
        con.execute("insert into onboarding (nd_user, uid, username, started, finished, data) values (?,?,?,?,?,?) "
                    "on conflict(nd_user) do update set finished = excluded.finished, data = excluded.data, "
                    "uid = excluded.uid", (user["id"], user.get("uid") or "", user["username"], now, now, json.dumps(picks)))
        con.commit()
        filed = waits = 0
        for it in (starter_requests or []):
            ok, got = reqqueue.submit(user, it, kind="starter", now=now, con=con)
            filed += 1 if ok else 0
            waits += 1 if ok and got.get("state") == "waiting" else 0
        if n_mix and user.get("uid"):
            publisher([user["uid"]])
            reqqueue.want_claim()
        if n_mix:
            msg = "Your Starter Mix is ready with %d songs. It shows up in your player within a few minutes." % n_mix
        elif waits:                                    # 26 Dec 2026: they were "on the way" while an admin still had to say yes
            songs_ = "song waits" if waits == 1 else "songs wait"
            msg = ("Your first %d %s for an admin's OK." % (waits, songs_) if waits == filed else
                   "Your first %d songs are chosen. %d of them %s for an admin's OK." % (filed, waits, songs_.split()[1])) + " Your Starter Mix fills up as they arrive."
        elif filed:
            msg = "Your first %d songs are on the way. Your Starter Mix fills up as they arrive." % filed
        else:                                          # 21 Dec 2026 (onboarding testing, 9): say it plainly
            msg = "Your picks are saved, but none of them gave songs on this server yet."
        return {"mix": n_mix, "requests": filed, "waiting": waits, "message": msg}
    finally:
        if own:
            con.close()


def reset(user, con=None):
    own = con is None
    con = con or connect()
    try:
        con.execute("delete from onb_events where nd_user = ?", (user["id"],))
        con.execute("update onboarding set finished = null where nd_user = ?", (user["id"],))
        con.commit()
    finally:
        if own:
            con.close()


def taste_events(uid, now=None, con=None):
    """For taste.py: [(sid, t, weight, half_life_days)] of this Sonomill user's onboarding picks (any Navidrome login
    linked to that uid). Old events fade on their own; nothing is returned once they are below 1% of their weight."""
    cfg = S.onboarding()
    now = now or time.time()
    hl = float(cfg["half_life_days"])
    own = con is None
    if own and not reqqueue.db_path().exists():      # never create the database from a nightly read
        return []
    try:
        con = con or connect()
    except Exception:
        return []
    try:
        rows = con.execute("select sid, t, weight from onb_events where uid = ?", (uid,)).fetchall()
    except Exception:
        rows = []
    finally:
        if own:
            con.close()
    cutoff = now - hl * 86400 * 6.7                 # 0.5 ** 6.7 < 1%
    return [(r[0], float(r[1]), float(r[2]), hl) for r in rows if float(r[1]) >= cutoff]


def is_new(user, now=None, con=None):
    st = state(user, con)
    days = S.onboarding()["new_user_days"]
    return bool(st["finished"]) and (now or time.time()) - st["finished"] < days * 86400
