r"""More or less like this, for a whole mix (14 Dec 2026, roadmap item 28b).

A listener taps "More like this" or "Less like this" on one of the mixes Sonomill made for them (static/mixes.js). Every
song in the mix then counts as a small "pick" event in their taste layer (taste.py mix_events): +WEIGHT for more, -WEIGHT
for less, fading on its own with HALF_LIFE_DAYS, so it nudges the next few nights of mixes and then real listening takes
over. One vote per mix: voting again replaces the earlier vote, and "none" takes it back. A single song's worth is
small on purpose (a full play counts about 1, an onboarding keep 3), because a 50-song mix holds songs the listener
didn't mean.

Songs are stored by their Navidrome id; taste.py turns them into its own song ids with the same map it uses for plugin
stops. Tables live in the request database (reqqueue.connect), next to onboarding's.
"""
import time

from . import reqqueue

WEIGHT = 0.6
HALF_LIFE_DAYS = 21.0
MAX_SONGS = 200
VOTES = ("more", "less")

SCHEMA = """
create table if not exists mix_votes (nd_user text, uid text, playlist text, name text, vote text, t real,
  primary key (nd_user, playlist));
create table if not exists mix_events (nd_user text, uid text, playlist text, song text, t real, weight real);
create index if not exists mix_events_uid on mix_events (uid);
"""


def connect():
    con = reqqueue.connect()
    con.executescript(SCHEMA)
    return con


def vote_of(user, playlist, con=None):
    """"more", "less" or "" for this listener's current vote on the playlist. Never creates the database."""
    own = con is None
    if own and not reqqueue.db_path().exists():
        return ""
    try:
        con = con or connect()
        row = con.execute("select vote from mix_votes where nd_user = ? and playlist = ?",
                          (user["id"], str(playlist))).fetchone()
        return (row[0] if row else "") or ""
    except Exception:
        return ""
    finally:
        if own and con is not None:
            con.close()


def record(user, playlist, name, vote, songs, now=None, con=None):
    """Save one vote ("more", "less" or "none" to take it back) and its song events. -> number of songs counted."""
    if vote not in VOTES + ("none",):
        raise ValueError("vote must be more, less or none")
    now = time.time() if now is None else now
    uniq = list(dict.fromkeys(str(s) for s in songs if s))[:MAX_SONGS]
    own = con is None
    con = con or connect()
    try:
        with con:
            con.execute("delete from mix_events where nd_user = ? and playlist = ?", (user["id"], str(playlist)))
            con.execute("delete from mix_votes where nd_user = ? and playlist = ?", (user["id"], str(playlist)))
            if vote == "none":
                return 0
            w = WEIGHT if vote == "more" else -WEIGHT
            uid = user.get("uid") or ""
            con.execute("insert into mix_votes values (?, ?, ?, ?, ?, ?)",
                        (user["id"], uid, str(playlist), str(name)[:120], vote, now))
            con.executemany("insert into mix_events values (?, ?, ?, ?, ?, ?)",
                            [(user["id"], uid, str(playlist), s, now, w) for s in uniq])
        return len(uniq)
    finally:
        if own:
            con.close()


def taste_events(uid, now=None, con=None):
    """For taste.py: [(navidrome song id, t, weight, half_life_days)] of this Sonomill user's mix votes. Old votes fade on
    their own; nothing is returned once they are below 1% of their weight. Never creates the database."""
    now = time.time() if now is None else now
    own = con is None
    if own and not reqqueue.db_path().exists():
        return []
    try:
        con = con or connect()
        rows = con.execute("select song, t, weight from mix_events where uid = ?", (uid,)).fetchall()
    except Exception:
        rows = []
    finally:
        if own and con is not None:
            con.close()
    cutoff = now - HALF_LIFE_DAYS * 86400 * 6.7       # 0.5 ** 6.7 < 1%
    return [(r[0], float(r[1]), float(r[2]), HALF_LIFE_DAYS) for r in rows if float(r[1]) >= cutoff]
