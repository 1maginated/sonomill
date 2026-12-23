r"""listenstats.py (30 Nov 2026): one place for the listening numbers that both dashboards show.

The owner's dashboard (Listeners page, dashboard\panels\listeners.py) and the listener's own "My music" page
(sonoweb\mydash.py) used to count differently: the admin card counted Navidrome plays in the last 14 days and songs from
source membership, while My music showed the nightly digest's all-time plays and its library view. Both now call this
module, so the same listener shows the same numbers in both places, and every number carries its window:

    plays_all   Navidrome plays (scrobbles), all time            plays_14d / plays_7d   the same, last 14 / 7 days
    last_play   newest Navidrome play (epoch seconds)           library_songs          songs in their own Navidrome library
    in_sources  songs in their source playlists (last accepted read)   on_disk         how many of those are downloaded
Browser plays (Web Scrobbler) are not Navidrome scrobbles; My music shows them separately from the digest, labeled.
Reads a Navidrome snapshot (ndread) and the source membership files; writes nothing.
"""
import time

WINDOWS = (7, 14)


def nd_counts(con, now=None):
    """{navidrome user id: {plays_all, plays_7d, plays_14d, last_play}} for every account, from one query."""
    now = now or time.time()
    s7, s14 = now - 7 * 86400, now - 14 * 86400
    out = {}
    for uid_, total, n7, n14, last in con.execute(
            "select user_id, count(*), sum(submission_time > ?), sum(submission_time > ?), max(submission_time) "
            "from scrobbles group by user_id", (s7, s14)):
        out[uid_] = {"plays_all": int(total or 0), "plays_7d": int(n7 or 0), "plays_14d": int(n14 or 0), "last_play": last}
    return out


def source_counts(uid, srcmod=None):
    """(songs in their source playlists, how many are on disk) for a listener; (None, None) for the owner, whose main and
    Gym are read by sync.ps1 and have no membership files."""
    from sonomill.core import users
    if uid == users.OWNER_UID:
        return None, None
    if srcmod is None:
        try:
            from sonomill.fetch import sources as srcmod
        except Exception:
            return None, None
    held = set()
    for s in users.get(uid).get("sources", []):
        held.update(srcmod.membership(uid, s["id"]))
    return len(held), on_disk(srcmod, held)


def on_disk(srcmod, vids):
    """How many of these songs are downloaded, or None when that can't be read. One look per folder, not per song."""
    try:
        many = getattr(srcmod, "count_on_disk", None)
        return many(vids) if many else sum(1 for v in vids if srcmod._on_disk(v))
    except Exception:
        return None


def library_songs(con, uid):
    from sonomill.core import ndread
    lib, args = ndread.lib_sql("", uid, con)
    return int(con.execute("select count(*) from media_file where missing = 0 and" + lib, args).fetchone()[0])


def numbers(uid, con=None, now=None, srcmod=None, wait=True):
    """Every number for one listener (see the module docstring). Parts that cannot be read are None. wait=False: a web
    page's call, which reads the snapshot it has rather than waiting for a fresh one (ndread.snapshot_path)."""
    from sonomill.core import users
    own = con is None
    if own:
        from sonomill.core import ndread
        con = ndread.connect(row_factory=None, wait=wait)
    try:
        out = {"plays_all": None, "plays_7d": None, "plays_14d": None, "last_play": None, "library_songs": None}
        try:
            nd = users.nd_user_id(uid)
            out.update(nd_counts(con, now).get(nd) or {"plays_all": 0, "plays_7d": 0, "plays_14d": 0})
        except Exception:
            pass
        try:
            out["library_songs"] = library_songs(con, uid)
        except Exception:
            pass
    finally:
        if own:
            con.close()
    if own:
        out["age_s"] = ndread.snapshot_age()             # how old these counts are, for the page's "counted ..." line
    out["in_sources"], out["on_disk"] = source_counts(uid, srcmod)
    return out
