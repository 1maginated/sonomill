r"""sonomill/fetch/ytwait.py (22 Dec 2026, from the fresh-install test): YouTube's "Sign in to confirm you're not a bot".

YouTube says this to the whole connection, not about one song. It used to count as a failed try of each song, so three runs
during such a block put every new song on the give-up list for good. Now a run stops at the first one, no song loses a try, and
the next download waits: 30 minutes, then 1, 2, 4 and at most 6 hours while YouTube keeps asking. The first song that downloads
ends it. Nothing here gets around YouTube's check: Sonomill slows down and tells the owner (Get started, Listeners, Health).

    is_bot_check(err)          is this yt-dlp error that check?
    note(err, cookies)         it happened: count it and set the next try
    left(cookies)              seconds until the next try, 0 = go ahead
    clear(cookies)             a song downloaded: the block is over
    press()                    "Start it now": the next run tries once, whatever the wait
    words()                    what a page tells the owner, "" while nothing is wrong
    second_chance(uid, fails, limit)   once per listener: songs given up on before this existed get one more try

Requests with the owner's YouTube cookies and requests without any are counted apart, because YouTube can refuse one and serve
the other. A new cookies setting ends the wait for requests with cookies. State: music/youtube-wait.json. Standard library only.
"""
import json
import re
import time

import sonomill.fetch  # noqa: F401  (puts the app folder, where sonopaths.py lives, on the import path)
import sonopaths
from sonomill.core.durable import replace_retry

FILE = None                       # set to sonopaths.MUSIC / "youtube-wait.json" on use; tests put a path here
WAITS_MIN = (30, 60, 120, 240, 360)
FORGET_S = 2 * 86400              # a block nobody has met for this long says nothing about today
WAITING = "waiting: YouTube asked this connection to sign in"
_BOT = re.compile(r"sign in to confirm you.{0,4}re not a bot", re.I)


def is_bot_check(err):
    return bool(_BOT.search(err or ""))


def is_waiting(err):
    """True for a download that wasn't a try of the song itself: YouTube's check, or the wait after it."""
    return is_bot_check(err) or (err or "").startswith(WAITING)


def _path():
    return FILE or sonopaths.MUSIC / "youtube-wait.json"


def _read():
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d):
    p = _path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        replace_retry(str(tmp), str(p))
    except OSError:
        pass                      # only a help: a file that can't be written never stops a download


def _key(cookies):
    return "cookies" if cookies else "plain"


def _setting():
    return str(getattr(sonopaths, "YTDLP_COOKIES", "") or "")


def _block(d, key, now):
    """The block that still counts under this key, or None."""
    b = d.get(key)
    if not isinstance(b, dict) or now - float(b.get("t") or 0) > FORGET_S:
        return None
    return None if key == "cookies" and b.get("setting") != _setting() else b


def note(err, cookies=False, now=None):
    """Count one check and set the next try. -> minutes until then."""
    now = now or time.time()
    d, key = _read(), _key(cookies)
    b = _block(d, key, now) or {"since": int(now), "n": 0}
    n = int(b.get("n") or 0) + 1
    wait = WAITS_MIN[min(n, len(WAITS_MIN)) - 1]
    d[key] = {"since": b["since"], "n": n, "t": int(now), "until": int(now + wait * 60), "setting": _setting() if cookies else ""}
    _write(d)
    return wait


def left(cookies=False, now=None):
    now = now or time.time()
    b = _block(_read(), _key(cookies), now)
    return max(0, int((b or {}).get("until", 0) - now))


def clear(cookies=False):
    d = _read()
    if d.pop(_key(cookies), None) is not None:
        _write(d)


def press():
    d = _read()
    for key in ("cookies", "plain"):
        if isinstance(d.get(key), dict):
            d[key]["until"] = 0
    if d:
        _write(d)


def info(now=None):
    """The newest block that still counts: {"since", "n", "t", "until", "cookies": with the owner's cookies?}, or None."""
    now = now or time.time()
    d = _read()
    found = [dict(b, cookies=k == "cookies") for k in ("cookies", "plain") for b in [_block(d, k, now)] if b]
    return max(found, key=lambda b: b.get("t") or 0) if found else None


def _in(seconds):
    m = max(1, int(round(seconds / 60.0)))
    return "in about %d minute%s" % (m, "" if m == 1 else "s") if m < 90 else "in about %d hours" % round(m / 60.0)


def words(now=None):
    now = now or time.time()
    b = info(now)
    if not b:
        return ""
    rest = b.get("until", 0) - now
    again = "Sonomill tries again %s." % (_in(rest) if rest > 0 else "at the next sync")
    if b["cookies"] and _setting().lower() not in ("", "none"):
        fix = "If this keeps happening, check the YouTube cookies in Settings > Music sources: they may be missing or have expired."
    else:
        fix = "If this keeps happening, you can add YouTube cookies in Settings > Music sources."
    return ("YouTube wants this connection to sign in before it lets songs download, so new songs are waiting. %s %s Cookies are a "
            "full login to that account, and YouTube may restrict an account used for downloading, so don't use your main one."
            % (again, fix))


def second_chance(uid, fails, limit):
    """Before 22 Dec 2026 YouTube's check used up a song's tries, and nothing recorded why a song was given up on. So each
    listener's given-up songs get one more try, once. Changes fails in place; -> how many."""
    d = _read()
    done = d.get("second_chance") if isinstance(d.get("second_chance"), dict) else {}
    if uid in done:
        return 0
    again = [k for k, n in fails.items() if n >= limit]
    for k in again:
        fails[k] = limit - 1
    d["second_chance"] = dict(done, **{uid: int(time.time())})
    _write(d)
    return len(again)
