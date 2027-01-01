r"""Photos of artists for the listener page (1 Jan 2027, roadmap 79). Until now an artist was shown with the cover of their most played
song, which looks like a song and not like a person.

Two artists can share a name, and a wrong face is worse than a cover, so a name alone never decides. In this order:

  1. A picture somebody gave the artist in Navidrome themselves: uploaded there, or an artist.jpg in the music folder.
  2. Deezer's photo of the artist, without a key, once Deezer has a song of theirs that is in the library too (deezer.find, which
     Release Radar uses as well).
  3. The picture of the YouTube channel a song came from, when the channel has the artist's own name. A label's or a lyric channel's
     picture is never used.
  4. Nobody knows: the page shows the cover of their most played song, as before.

Navidrome looks artists up at Deezer too, but takes whoever has that name and the most fans, so a small artist gets a famous
namesake's face. Those pictures aren't used here: Navidrome's database says where each of its pictures came from.

It runs in the nightly digest and has BUDGET_S for it; the artists people play most come first, and what is left goes on the next
night. A photo is made smaller and kept in digest\artist-photos, so a listener's browser never asks Deezer or YouTube for anything.
What the services see: names of artists and up to three of their song titles (Deezer), up to three video ids for each artist that
Deezer doesn't know (YouTube). Never who plays them. Switch: config.json "listener_dashboard" "artist_photos" (Settings > People >
What people can do), on by default. Off: the page shows covers again, and the next night deletes the photos.

    python -m sonoweb.photos [--dry-run] [--minutes 5]
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if __package__ in (None, ""):              # run as a script (run-digest.ps1): python C:\navidrome\sonoweb\photos.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonoweb import settings as S  # noqa: E402

BUDGET_S = 240
SAVE_EVERY = 20                    # artists between two saves, so a run that is cut off loses little
TRY_AGAIN = 30 * 86400             # an artist nobody knew
LOOK_AGAIN = 120 * 86400           # artists get new photos
SIZE = 500                         # px; the largest place on the page shows 220
MAX_BYTES = 4 * 1024 * 1024
MAX_SIDE = 6000
SONGS = 3                          # of an artist, for telling who they are
YT_PER_RUN = 25                    # artists asked about at YouTube in a night: its patience belongs to the downloads
YT_GAP = 2.0
HOSTS = (".dzcdn.net", ".googleusercontent.com", ".ggpht.com")
PIC = re.compile(r"ph-[0-9a-f]{12}-[0-9a-f]{12}")
CHANNEL = re.compile(r"https://www\.youtube\.com/(?:channel/UC[A-Za-z0-9_-]{22}|(?:@|c/|user/)[^/?#\s]{1,120})")
BUSY = re.compile(r"HTTP Error (?:429|5\d\d)|timed out|getaddrinfo|resolve|Connection", re.I)
_clock, _sleep = time.time, time.sleep            # replaced in tests
_INDEX = {"mark": None, "d": {}}


def wanted():
    return bool(S.dash()["artist_photos"])


def folder():
    import sonopaths
    return Path(sonopaths.DIGEST) / "artist-photos"


def key_of(name):
    from sonomill.tags import artist_names
    return artist_names.fold(name)


# --------------------------------------------------------------------------------------------------------- for the page
def _index():
    """{"artists": {key: {"at", "from", "pic"}}, "own": [Navidrome's ids of artists with a picture of their own], "files": {pic: its file}},
    read again when it changed."""
    f = folder() / "index.json"
    try:
        st = f.stat()
        mark = (str(f), st.st_mtime_ns, st.st_size)
        if mark != _INDEX["mark"]:
            d = json.loads(f.read_text(encoding="utf-8"))
            pics = [a["pic"] for a in d["artists"].values() if a.get("pic")]
            _INDEX.update(mark=mark, d={"artists": dict(d["artists"]), "own": frozenset(d["own"]),
                                        "files": {p: folder() / (p + ".jpg") for p in pics if PIC.fullmatch(p)}})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        _INDEX.update(mark=None, d={"artists": {}, "own": frozenset(), "files": {}})
    return _INDEX["d"]


def cover(name, aid=None):
    """The id /api/cover knows the artist's picture by, or None: the page then shows what it has."""
    if not wanted():
        return None
    d = _index()
    if aid and aid in d["own"]:
        return "ar-" + aid
    return (d["artists"].get(key_of(name)) or {}).get("pic") or None


def picture(cid):
    """The photo's JPEG, or None. What the browser asks for is only looked up, so it never becomes part of a file's path."""
    f = _index()["files"].get(cid)
    try:
        return f.read_bytes() if f else None
    except OSError:
        return None


# ------------------------------------------------------------------------------------------------------------ the library
def library(con=None):
    """-> (artists, own). artists: [{"key", "name", "heard", "titles", "vids"}], most played first, over everybody's libraries: heard
    and vids are the titles and the YouTube ids of the songs played most, titles all their titles as radar.base() writes them. own:
    Navidrome's ids of the artists with a picture somebody gave them."""
    from sonomill.core import ndread
    from sonomill.listening import digest
    from sonoweb import radar
    mine = con is None
    con = con or ndread.connect(row_factory=None)
    try:
        rows = con.execute("select ar.name, m.path, m.title, coalesce((select sum(n.play_count) from annotation n where n.item_type = 'media_file' "
                           "and n.item_id = m.id), 0) from media_file_artists x join artist ar on ar.id = x.artist_id "
                           "join media_file m on m.id = x.media_file_id where x.role = 'artist' and m.missing = 0").fetchall()
        try:
            own = [r[0] for r in con.execute("select item_id from item_artwork where item_kind = 'ar' and image_type = 'primary' "
                                             "and hash != '' and source != '' and source not like 'external%'")]
        except Exception:                                   # noqa: BLE001  an older Navidrome doesn't say
            own = []
    finally:
        if mine:
            con.close()
    by = {}
    for name, path, title, plays in rows:
        key = key_of(name)
        if not key or str(name).strip().strip("[]").lower() in radar.NOT_ARTISTS:
            continue
        a = by.setdefault(key, {"key": key, "name": name, "plays": 0, "songs": {}})
        a["plays"] += int(plays or 0)
        sid = digest.vid_of(path)                           # the same song in two listeners' libraries is one song
        was = a["songs"].get(sid)
        a["songs"][sid] = (title or "", (was[1] if was else 0) + int(plays or 0))
    out = []
    for a in sorted(by.values(), key=lambda a: (-a["plays"], -len(a["songs"]), a["key"])):
        songs = sorted(a["songs"].items(), key=lambda s: (-s[1][1], s[0]))
        out.append({"key": a["key"], "name": a["name"], "heard": [t for _i, (t, _n) in songs if t][:SONGS],
                    "titles": {radar.base(t) for _i, (t, _n) in songs if t}, "vids": [i for i, _s in songs if radar.YT_ID.match(i)][:SONGS]})
    return out, own


# ------------------------------------------------------------------------------------------------------------ the pictures
def allowed(url):
    """Only https pictures on Deezer's and YouTube's own picture hosts are fetched."""
    try:
        u = urllib.parse.urlsplit(url or "")
        port = u.port
    except ValueError:
        return False
    return u.scheme == "https" and not u.username and port in (None, 443) and (u.hostname or "").lower().endswith(HOSTS)


def _download(url):                                         # replaced in tests
    """The bytes at the address, b"" when it isn't a picture's address or it is too large. Raises when nobody answers."""
    if not allowed(url):
        return b""
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (library tool)"}), timeout=20) as r:
        if not allowed(r.geturl()):                         # a redirect must stay on the same kind of host
            return b""
        data = r.read(MAX_BYTES + 1)
    return data if len(data) <= MAX_BYTES else b""


def small(data, letter=False):
    """A square JPEG without the original's hidden details, or None when it is no picture. letter: also None for the letter on one
    colour that YouTube draws for a channel without a picture."""
    import numpy as np
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
        if min(im.size) < 80 or max(im.size) > MAX_SIDE:
            return None
        if im.mode not in ("RGB", "L"):                     # what is see-through turns white, as YouTube shows it
            im = im.convert("RGBA")
            flat = Image.new("RGBA", im.size, "white")
            flat.alpha_composite(im)
            im = flat
        im = im.convert("RGB")
        w, h = im.size
        s = min(w, h)
        im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
        if letter:
            px = np.asarray(im.resize((48, 48))).reshape(-1, 3) >> 4
            if np.unique(px, axis=0, return_counts=True)[1].max() > .6 * len(px):
                return None
        if s > SIZE:
            im = im.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        im.save(out, "JPEG", quality=86, optimize=True)
        return out.getvalue()
    except Exception:                                       # noqa: BLE001  cut off, or not what it says it is
        return None


class Down(RuntimeError):
    """The service didn't answer. Says nothing about the artist."""


def from_deezer(a, dz):
    """Their photo, or None when Deezer can't tell who they are or has no photo of them."""
    from sonoweb import deezer
    who = deezer.find(a, dz)
    if not who:
        return None
    url = str(dz("artist/%d" % int(who)).get("picture_big") or "")
    if "/images/artist//" in url:                           # Deezer's grey figure for an artist without a photo
        return None
    try:
        return small(_download(url))
    except OSError as e:
        raise Down(type(e).__name__) from None


def _channel(vid):                                          # replaced in tests
    """(name, address) of the channel a video is on, ("", "") when YouTube doesn't say. Raises when nobody answers."""
    url = "https://www.youtube.com/oembed?" + urllib.parse.urlencode({"format": "json", "url": "https://www.youtube.com/watch?v=" + vid})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (library tool)"}), timeout=15) as r:
            d = json.loads(r.read(200_000))
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403, 404):                  # private, gone, or not to be shown elsewhere
            return "", ""
        raise
    except ValueError:
        return "", ""
    return (str(d.get("author_name") or ""), str(d.get("author_url") or "")) if isinstance(d, dict) else ("", "")


def _face(channel):                                         # replaced in tests
    """The address of a channel's picture, "" without one. yt-dlp reads the channel's page and none of its videos."""
    from sonomill.fetch import sources, ytwait
    try:
        r = subprocess.run(sources._cmd(["--encoding", "utf-8", "--no-warnings", "--flat-playlist", "--playlist-items", "0", "-J", channel]),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
    except subprocess.TimeoutExpired as e:
        raise Down(type(e).__name__) from None
    try:
        d = json.loads(r.stdout)
    except ValueError:
        if ytwait.is_bot_check(r.stderr) or BUSY.search(r.stderr or ""):
            raise Down("it doesn't answer") from None
        return ""                                           # this channel can't be read; the next one may
    for t in (d or {}).get("thumbnails") or []:
        if isinstance(t, dict) and t.get("id") == "avatar_uncropped":
            return re.sub(r"=s0$", "=s%d" % (SIZE + 12), str(t.get("url") or ""))
    return ""


def own_channel(name, key):
    """Is this channel the artist's: their name alone, or with what YouTube and labels put behind it?"""
    n = re.sub(r"\s+-\s+topic$", "", str(name or "").strip(), flags=re.I)
    return bool(key) and key in {key_of(n), key_of(re.sub(r"(?:\s*vevo|\s+official)$", "", n, flags=re.I))}


def from_youtube(a):
    """The picture of the channel a song of theirs came from, or None when none of those is the artist's own."""
    for vid in a["vids"]:
        try:
            name, url = _channel(vid)
            if own_channel(name, a["key"]) and CHANNEL.fullmatch(url):
                pic = _face(url)
                return small(_download(pic), letter=True) if pic else None
        except OSError as e:                                # also yt-dlp not being installed
            raise Down(type(e).__name__) from None
        _sleep(YT_GAP)
    return None


# ------------------------------------------------------------------------------------------------------------ the night
def _save(d):
    from sonomill.core import durable
    folder().mkdir(parents=True, exist_ok=True)
    durable.atomic_write_json(str(folder() / "index.json"), d)


def _tidy(keep=()):
    """Delete the photos no artist has any more. -> how many."""
    n = 0
    for f in folder().glob("ph-*.jpg"):
        if PIC.fullmatch(f.stem) and f.stem not in keep:
            try:
                f.unlink()
                n += 1
            except OSError:                                 # somebody is looking at it (Windows): next night
                pass
    return n


def _keep(key, data):
    """Write a photo down. Its id changes with the picture, so a browser may keep it for long."""
    from sonomill.core import durable
    cid = "ph-%s-%s" % (hashlib.sha256(key.encode("utf-8")).hexdigest()[:12], hashlib.sha256(data).hexdigest()[:12])
    f = folder() / (cid + ".jpg")
    if not f.exists():
        folder().mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp%d" % os.getpid())
        tmp.write_bytes(data)
        durable.replace_retry(str(tmp), str(f))
    return cid


def due(artists, known, now):
    """Who to look up tonight: first the artists never asked about, then those only Deezer was asked about, then those nobody knew a
    month ago, then old photos."""
    new, half, again, old = [], [], [], []
    for a in artists:
        k = known.get(a["key"])
        if not k:
            new.append(a)
        elif k.get("half"):
            half.append(a)
        elif not k.get("pic"):
            again += [a] if now - k["at"] > TRY_AGAIN else []
        elif now - k["at"] > LOOK_AGAIN:
            old.append(a)
    return new + sorted(half, key=lambda a: known[a["key"]]["at"]) + again + old


def run(dry=False, budget=None, log=print, now=None, dz=None, lib=None):
    from sonomill.fetch import ytwait
    from sonoweb import deezer, radar
    if not wanted():
        gone = 0 if dry else _tidy()
        if not dry:
            (folder() / "index.json").unlink(missing_ok=True)
        log("photos: switched off (Settings > People)" + ("; %d photo(s) deleted" % gone if gone else ""))
        return 0
    now, end = now or time.time(), _clock() + (budget or BUDGET_S)
    try:
        artists, own = lib or library()
    except Exception as e:                                  # noqa: BLE001
        log("photos: couldn't read the library (%s)" % type(e).__name__)
        return 1
    if not artists:
        log("photos: no artists yet")
        return 0
    known = {k: dict(v) for k, v in _index()["artists"].items()}
    here = {a["key"] for a in artists}
    known = {k: v for k, v in known.items() if k in here}
    net = radar._Net(None, None, dz or deezer.ask, end, lambda m: log(m.replace("radar:", "photos:")))
    tube, left = 0 if ytwait.left() else YT_PER_RUN, due(artists, known, now)
    found, nobody, done = 0, 0, 0

    def save():
        if not dry:
            _save({"artists": known, "own": sorted(own)})

    try:
        for a in left:
            if _clock() > end or not (net.deezer() or tube):
                break
            was = known.get(a["key"]) or {}
            pic, src, half = None, "", False
            if not (tube if was.get("half") else net.deezer()):
                continue                                    # Deezer is asked first, or the order would depend on its bad nights
            try:
                if not was.get("half"):
                    pic, src = from_deezer(a, net.dz), "deezer"
                if not pic and a["vids"]:
                    src, half = "youtube", not tube
                    if tube:
                        tube -= 1
                        pic = from_youtube(a)
            except radar.OutOfTime:
                break
            except deezer.NoAnswer:
                continue
            except Down as e:
                if src == "youtube":
                    log("photos: YouTube isn't asked any more in this run (%s)" % e)
                    tube, half = 0, True
                else:
                    continue
            done += 1
            if pic:
                found += 1
                known[a["key"]] = {"at": now, "from": src, "pic": was.get("pic") if dry else _keep(a["key"], pic)}
            else:
                nobody += 1
                rec = known[a["key"]] = {"at": now, "from": was.get("from") or "", "pic": was.get("pic") or ""}      # a photo stays when its source has lost it
                if half:
                    rec["half"] = 1                         # Deezer doesn't know them; YouTube wasn't asked yet
            if dry:
                log("  %s: %s" % (a["name"], src if pic else "nobody knows" if not half else "not at Deezer, YouTube not asked"))
            elif done % SAVE_EVERY == 0:
                save()
    finally:
        save()
    if not dry:
        _tidy({v["pic"] for v in known.values() if v.get("pic")})
    log("photos: %d new or newer, %d without one, %d artist(s) left for the next nights; %d of %d have a photo%s" % (
        found, nobody, max(0, len(left) - done), sum(1 for a in artists if (known.get(a["key"]) or {}).get("pic")), len(artists),
        ", %d a picture of their own in Navidrome" % len(own) if own else ""))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m sonoweb.photos")
    ap.add_argument("--dry-run", action="store_true", help="say what would be found, keep nothing")
    ap.add_argument("--minutes", type=float, help="how long to look (4)")
    a = ap.parse_args(argv)
    return run(dry=a.dry_run, budget=a.minutes * 60 if a.minutes else None)


if __name__ == "__main__":
    sys.exit(main())
