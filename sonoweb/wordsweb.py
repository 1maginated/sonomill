r"""The words of a song for the player on the listener page (roadmap 79i, 1 Jan 2027).

GET /api/play/words/<navidrome id>   {"synced", "ai", "lines": [{"at": seconds or null, "text"}]}; no lines = this song has no words

They come from Navidrome, asked as the signed-in listener: it reads the .lrc and .txt files Sonomill fetches and times, and words inside a
music file, in the order its own setting LyricsPriority says. So there is one answer for this page and for every other app, and nobody
sees words of a song that isn't theirs.

A line in time may be empty: there the singing stops for a while. Words without times are given in verses, as they are written.
"ai" says that Sonomill wrote them down from the singing (docs/LYRICS.md); the page then says that they can be wrong.
"""
from sonomill.lyrics.marks import NOTE

from . import ndclient, playweb

MOST, LONGEST = 1500, 400               # lines of one song, letters of one line
NOT_KNOWN = (0, 30, 400, 404, 410, 501)  # a Navidrome too old to be asked for words by song


def words(user, song, ApiError):
    if not playweb.SONG_ID.fullmatch(song):
        raise ApiError(400, "Bad request.")
    try:
        found = (ndclient.Subsonic(user).call("getLyricsBySongId.view", id=song).get("lyricsList") or {}).get("structuredLyrics") or []
    except ndclient.NDError as e:
        if e.code == 70:
            raise ApiError(404, "That song isn't in your library any more.") from None
        if e.code not in NOT_KNOWN:
            raise ApiError(503, "The music server isn't answering. Try again in a minute.") from None
        found = []
    return pick(found)


def pick(found):
    """One of the lyrics Navidrome has for a song: with times before without, and never a translation or how it is pronounced."""
    found = [f for f in found if isinstance(f, dict) and f.get("line") and f.get("kind", "main") == "main"]
    for f in sorted(found, key=lambda f: not f.get("synced")):
        out = timed(f) if f.get("synced") else plain(f)
        if any(x["text"] for x in out["lines"]):
            return out
    return {"synced": False, "ai": False, "lines": []}


def _text(line):
    return " ".join(str(line.get("value") or "").split())[:LONGEST]


def timed(f):
    offset, at = f.get("offset") or 0, {}
    for x in f["line"][:MOST]:
        if x.get("start") is not None:                  # two lines at one moment (a second voice, a translation) are one
            at.setdefault(round(max(0, x["start"] - offset) / 1000, 2), []).append(_text(x))
    lines = [{"at": t, "text": "\n".join(w for w in at[t] if w)} for t in sorted(at)]
    ai = bool(lines) and lines[0]["text"] == NOTE
    return {"synced": True, "ai": ai, "lines": lines[1:] if ai else lines}


def plain(f):
    lines, ai = [], False
    for x in f["line"][:MOST]:
        t = _text(x)
        if t == NOTE and not lines:
            ai = True
        elif t or (lines and lines[-1]["text"]):        # one empty line between two verses, however many there are
            lines.append({"at": None, "text": t})
    while lines and not lines[-1]["text"]:
        lines.pop()
    return {"synced": False, "ai": ai, "lines": lines}
