"""The "Daily - ListenBrainz" list (roadmap 42d step 2, 19 Dec 2026).

A listener who connected ListenBrainz under You > Music you play elsewhere (42d step 1, taste_sources.py) gets one more list under
Mixes: the songs of the playlists ListenBrainz made for them (Daily Jams, Weekly Jams, Weekly Exploration) that are in
their library, in ListenBrainz's own order, Daily Jams first. daily-mixes.py writes it next to their other Daily lists.

- Nothing is fetched here: the songs come from the listenbrainz.json that taste_sources.py keeps (refreshed weekly, or on
  "Update now"). This only matches them to library songs by artist and title, the same way taste_sources.signals() does.
- The list goes away when the listener disconnects ListenBrainz, sets Taste sources to Off, or the admin switches
  ListenBrainz off; also when fewer than MIN_SONGS of the picks are in the library (a three-song list reads as broken).
- Before the first fetch has finished nothing changes, so a slow first update never removes a list.

    plan(uid, names) -> ("off", []) | ("wait", []) | ("list", [rel, ...])
"""
import sonomill.listening  # noqa: F401  (puts the app folder on the import path)
from sonomill.listening import taste_sources as TS

LIST_NAME = "Daily - ListenBrainz"
MIN_SONGS = 5
MAX_SONGS = 100
ORDER = ("daily-jams", "weekly-jams", "weekly-exploration")     # freshest first; Exploration is new to them, so it goes last


def state(uid):
    """("off", None) when this listener's list shouldn't exist, ("wait", None) before the first fetch, else ("on", data)."""
    d = TS.load(uid)
    if "listenbrainz" not in d["sources"] or not TS.allowed("listenbrainz") or not TS.cap(uid):
        return "off", None
    data = TS._read(TS.data_path(uid, "listenbrainz"), {})
    if not data.get("fetched_at"):
        return "wait", None
    return "on", data


def ordered_picks(data):
    """The picks as [(artist, title)], Daily Jams first, then by ListenBrainz's own order inside each list."""
    rank = {k: i for i, k in enumerate(ORDER)}
    rows = [(rank.get(r.get("list"), len(ORDER)), i, r) for i, r in enumerate(data.get("picks") or []) if isinstance(r, dict)]
    return [(r.get("artist") or "", r.get("title") or "") for _k, _i, r in sorted(rows, key=lambda x: (x[0], x[1]))]


def match(picks, names):
    """Library songs for the picks, in pick order, each once. names: {rel: (artist, title)}. When two files share an
    artist and title (a copy, another format), the first by path is used."""
    by_key = {}
    for rel in sorted(names):
        artist, title = names[rel]
        key = (TS.norm_artist(artist), TS.norm(title))
        if key[0] and key[1]:
            by_key.setdefault(key, rel)
    out, seen = [], set()
    for artist, title in picks:
        rel = by_key.get((TS.norm_artist(artist), TS.norm(title)))
        if rel and rel not in seen:
            seen.add(rel)
            out.append(rel)
            if len(out) >= MAX_SONGS:
                break
    return out


def plan(uid, names):
    """What daily-mixes.py should do with this listener's list. names: {rel: (artist, title)}, or a function that returns
    it (only called when the listener has picks, so a listener without ListenBrainz never costs a database read)."""
    kind, data = state(uid)
    if kind != "on":
        return kind, []
    picks = ordered_picks(data)
    if not picks:
        return "off", []
    if callable(names):
        names = names()
    rels = match(picks, names or {})
    return ("list", rels) if len(rels) >= MIN_SONGS else ("off", [])


def library_names(rels, song_key, uid=None, con=None):
    """{rel: (artist, title)} for the given library songs, from Navidrome's database (this listener's own library and the
    shared collections that reach their mixes). Songs are matched by their song key, as everywhere else."""
    from sonomill.core import ndread
    want = {}
    for rel in rels:
        want.setdefault(song_key(rel), rel)
    own = con is None
    con = con or ndread.connect(row_factory=None)
    try:
        lib, args = ndread.lib_sql("", uid, con)
        rows = con.execute("select path, artist, title from media_file where missing = 0 and" + lib, args).fetchall()
    finally:
        if own:
            con.close()
    out = {}
    for path, artist, title in rows:
        rel = want.get(song_key(str(path).replace("\\", "/")))
        if rel and rel not in out:
            out[rel] = (str(artist or ""), str(title or ""))
    return out
