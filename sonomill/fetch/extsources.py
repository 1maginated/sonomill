r"""extsources.py (30 Nov 2026, section A): SoundCloud and Bandcamp as music sources, next to YouTube.

Wraps tools that already exist (research: "New music source tools", 30 Nov 2026) and adds only the glue:
  * yt-dlp (Unlicense; the CLI Sonomill already runs) for SoundCloud and for public and free Bandcamp pages
  * bandcampsync (BSD-3) for bought Bandcamp albums, run as its own program (own venv or container, because it needs a
    curl-cffi version other tools clash with); never imported. scdl (GPL) is not used.

Every new song lands in a QUARANTINE folder first (default <music>\incoming), outside the library Navidrome scans.
Nothing here writes to the library or touches an existing library file; `promote --apply` (owner only) moves a checked
song into the library.

    python -m sonomill.fetch.extsources status                               switches, quarantine folder, songs waiting
    python -m sonomill.fetch.extsources fetch <url> [--dry-run] [--limit N] [--allow-streams]
                                                              probe, guard, download, tag and match into the quarantine
    python -m sonomill.fetch.extsources purchases [--dry-run]                bandcampsync into <quarantine>\bandcamp-purchases, then tag
    python -m sonomill.fetch.extsources list                                 quarantined songs and their MusicBrainz status
    python -m sonomill.fetch.extsources promote <key|all> [--apply]          a dry run unless --apply; moves songs into the library
    python -m sonomill.fetch.extsources promote auto [--apply]               the nightly step: only what "auto_promote" lets through
    python -m sonomill.fetch.extsources reject <key>                         takes a waiting song out to <quarantine>\rejected
    python -m sonomill.fetch.extsources playlists [--dry-run]                per-platform lists and every user's "All my music" list
    python -m sonomill.fetch.extsources covers [key|all] [--apply]           second look for small, avatar or missing covers (CAA first)
    python -m sonomill.fetch.extsources related <key> [--limit N]            what Discovery would get from a song (platform, then YouTube)

Guards. A SoundCloud Go+ 30-second preview is never downloaded (yt-dlp marks those formats "_preview"), and a file whose
real length is far under the length its page states is moved to <quarantine>\rejected. The uploader's original file is
taken when offered; otherwise the best stream, like the YouTube side (owner's choice, 30 Nov 2026). A public install can
turn stream copies off ("soundcloud_allow_streams" / "bandcamp_allow_streams": false), because SoundCloud's terms only
allow the downloads an uploader enabled; --allow-streams then turns them back on for one run.

Playlists (`playlists`, nightly in run-digest.ps1, and after every promote --apply): one main list per platform for the
owner (library\SoundCloud.m3u8, library\Bandcamp.m3u8, newest first), and for every user an "All my music" list that
merges every platform they have: the owner's FULL PLAYLIST V2, Gym and YouTube extras plus SoundCloud and Bandcamp;
a listener's YouTube sources (library\_playlists\<uid>\, which listener_library.py mirrors into their library).

Tags. Title / artist / album, plus hidden source tags (SONOMILL_SOURCE, SONOMILL_SOURCE_URL, SONOMILL_SOURCE_ID,
SONOMILL_ORIGINAL_TITLE, SONOMILL_UPLOADER, SONOMILL_LICENSE). A confident MusicBrainz match adds the MBIDs Navidrome
reads, under Picard's tag names; a doubtful one goes to <quarantine>\review.jsonl and never into tags. A SoundCloud secret
link's token is kept out of the tags (only the local sidecar holds the full link).

MusicBrainz. 1 request per second per server IP, so every call goes through one limiter shared by every process on this
machine (a row in an SQLite file, which also caches answers for 30 days). User-Agent "Sonomill/<ver> ( <contact> )" with
this install's own contact (sonokeys: Settings > Services and keys, SONO_MUSICBRAINZ_CONTACT, or sources.musicbrainz_contact);
without one, the project page.

Rest of Sonomill. Songs are keyed sc-/bc-/bcp-<id> instead of a YouTube id; is_source_key(), library_rel() and
source_record() let radio.py, digest.py, genre-tagger.py, the cover scripts and discovery.py handle them (no YouTube
lookups by a non-YouTube key, real Sources/ paths in lists, square platform art never re-cropped).

Discovery (discovery.py): a SoundCloud / Bandcamp song among the listener's seeds gets the platform's own related songs
first (related(); each pick is the same song's YouTube upload for the trial, labelled soundcloud-related or
bandcamp-artist), and when that gives nothing its YouTube match seeds the YouTube Mix (discovery_match(); picks labelled
soundcloud-mix / bandcamp-mix). Switches: soundcloud_discovery, bandcamp_discovery, discovery_youtube_mix.

Switches: the "sources" block of dashboard\config.json (example: docs/public/config.example.json). An env var
SONO_SOURCES_<NAME> wins. Standard library plus mutagen; yt-dlp and bandcampsync are outside programs.
"""
import argparse, json, os, re, shlex, sqlite3, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

import sonomill.fetch  # noqa: F401,E402  (puts the app folder, where sonopaths.py lives, on the import path)
import sonopaths
from sonomill.core.durable import replace_retry  # noqa: E402

try:
    from sonomill.tags import songid                                   # the one YouTube/SoundCloud title splitter (AGENT_CONTEXT.md)
except Exception:                                   # pragma: no cover - a stripped-down install
    songid = None

VERSION = "0.1"
CONFIG = sonopaths.PLAYERS_CONFIG                   # dashboard\config.json; tests point this at a temp file
SOURCE_DEFAULTS = {
    "soundcloud": True,                 # SoundCloud links (yt-dlp)
    "bandcamp": True,                   # public and free Bandcamp pages (yt-dlp)
    "bandcamp_purchases": False,        # bought albums through bandcampsync (needs its own install and cookies)
    "soundcloud_allow_streams": True,   # stream copies when the uploader did not enable downloads (like YouTube)
    "bandcamp_allow_streams": True,     # Bandcamp's 128 kbps stream copy of a release that is not free
    "youtube_fallback": True,           # a DRM-locked or unplayable track: take the same song from YouTube when a
                                        # full-length upload matches artist, title and length (never breaks DRM)
    "musicbrainz_match": True,          # look each song up on MusicBrainz and write MBIDs for confident matches
    "audio_format": "mp3",              # "mp3" (V0, like the YouTube pipeline) or "keep" (the source's own format)
    "quarantine": "",                   # where new songs wait; empty = <music>\incoming
    "promote_to": "",                   # where promote moves them; empty = <library>\Sources\<SoundCloud|Bandcamp>
    "auto_promote": "off",              # nightly promote without the owner: "off", "matched" (only a confident MusicBrainz
                                        # match) or "all" (every song that passed the guards); see promote_auto()
    "auto_promote_hours": "24",         # a song waits at least this long in the quarantine before the nightly run moves it
    "soundcloud_cookies": "",           # optional cookies.txt of the user's own SoundCloud login (original files, Go+)
    "bandcampsync": "",                 # the command that runs bandcampsync, e.g. C:\bcsync\Scripts\bandcampsync.exe
    "bandcamp_cookies": "",             # bandcampsync's cookies.txt (keep it private: it is a full login)
    "bandcamp_format": "flac",          # bandcampsync --format
    "musicbrainz_contact": "",          # goes in the User-Agent MusicBrainz asks for; better set in Settings > Services and keys
    # Discovery for SoundCloud / Bandcamp seeds (discovery.py, 30 Nov 2026): the platform's own related tracks first,
    # then the same song on YouTube and its Mix radio. Each also needs its platform switch above.
    "soundcloud_discovery": True,       # SoundCloud's "related tracks" (the /recommended page) of a seed song
    "bandcamp_discovery": True,         # the Bandcamp artist's other releases (Bandcamp shows no related list yt-dlp can read)
    "discovery_youtube_mix": True,      # a seed without platform picks: its YouTube match seeds the YouTube Mix
}
BOOL_KEYS = {k for k, v in SOURCE_DEFAULTS.items() if isinstance(v, bool)}
PLATFORMS = ("soundcloud", "bandcamp")
PREFIX = {"soundcloud": "sc", "bandcamp": "bc", "bandcamp-purchase": "bcp"}
FOLDER = {"soundcloud": "SoundCloud", "bandcamp": "Bandcamp", "bandcamp-purchase": "Bandcamp"}
KEY_RE = re.compile(r"^(sc|bc|bcp)-[A-Za-z0-9_-]{1,64}$")
AUDIO_EXT = (".mp3", ".m4a", ".flac", ".ogg", ".opus", ".wav", ".aiff", ".aif", ".alac")
YTDLP = os.environ.get("SONO_YTDLP", "yt-dlp")      # a .py path here runs that stub instead (tests)
MB_API = "https://musicbrainz.org/ws/2/"
MB_INTERVAL = 1.1                                   # seconds between MusicBrainz calls, whole machine
MB_CACHE_DAYS = 30


# ------------------------------------------------------------------------------------------------------- switches
def settings():
    """SOURCE_DEFAULTS, then config.json's "sources" block, then SONO_SOURCES_<NAME> env vars. Read fresh every call."""
    d = dict(SOURCE_DEFAULTS)
    try:
        with open(CONFIG, encoding="utf-8") as f:
            blk = json.load(f).get("sources") or {}
        if not isinstance(blk, dict):
            blk = {}
    except Exception:
        blk = {}
    src = dict(blk)
    for k in SOURCE_DEFAULTS:
        e = os.environ.get("SONO_SOURCES_" + k.upper())
        if e is not None and e.strip() != "":
            src[k] = e
    for k, v in src.items():
        if k not in SOURCE_DEFAULTS or k.startswith("_"):
            continue
        if k in BOOL_KEYS:
            d[k] = sonopaths._as_bool(v, SOURCE_DEFAULTS[k])
        elif isinstance(v, str):
            d[k] = v.strip()
        elif isinstance(v, (int, float)):
            d[k] = str(v)
    if d["auto_promote"] not in ("off", "matched", "all"):
        d["auto_promote"] = "off"
    if d["audio_format"] not in ("mp3", "keep"):
        d["audio_format"] = "mp3"
    return d


def quarantine(cfg=None):
    cfg = cfg or settings()
    return Path(cfg["quarantine"]) if cfg["quarantine"] else sonopaths.MUSIC / "incoming"


def promote_root(cfg=None):
    cfg = cfg or settings()
    p = cfg["promote_to"]
    if not p:
        return sonopaths.LIB / "Sources"
    p = Path(p)
    return p if p.is_absolute() else sonopaths.LIB / p


# ------------------------------------------------------------------------------------------------------- library
# Helpers for the rest of Sonomill (radio, digest, genre-tagger, covers, discovery): a SoundCloud / Bandcamp song is
# named by its key (sc-<id>, bc-<id>, bcp-<id>) instead of an 11-character YouTube id, and lives under library\Sources.
_REL = {"t": 0.0, "root": "", "map": {}}


def is_source_key(stem):
    """True for a SoundCloud / Bandcamp song key (file stem), False for a YouTube id or anything else."""
    return bool(KEY_RE.match(str(stem or "")))


def library_rel(key, cfg=None):
    """Library-relative path of a promoted song ('Sources/SoundCloud/sc-1.mp3'), or None. Folder listing cached 60 s."""
    if not is_source_key(key):
        return None
    root = promote_root(cfg)
    now = time.time()
    if _REL["root"] != str(root) or now - _REL["t"] > 60 or key not in _REL["map"]:
        m = {}
        try:
            for f in root.rglob("*"):
                if f.is_file() and f.suffix.lower() in AUDIO_EXT and is_source_key(f.stem):
                    r = _rel(f)
                    if r:
                        m.setdefault(f.stem, r)
        except OSError:
            pass
        _REL.update(t=now, root=str(root), map=m)
    return _REL["map"].get(key)


def source_record(key, cfg=None):
    """The sidecar of a promoted song (url, platform, title, artist, seconds, genre, cover, musicbrainz ...); {} if none."""
    if not is_source_key(key):
        return {}
    try:
        return json.loads((quarantine(cfg) / "promoted" / (key + ".source.json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------------------------------------------- discovery
def _uploader_from_url(url):
    try:
        parts = [x for x in urllib.parse.urlsplit(url).path.split("/") if x]
    except ValueError:
        return ""
    return parts[0] if parts else ""


def related(key, cfg=None, n=10, timeout=120):
    """The platform's own related songs for a promoted song, best first: [{"platform", "url", "artist", "title",
    "seconds", "label"}]. SoundCloud: the track's "related tracks" (yt-dlp's soundcloud:related extractor, the
    /recommended page). Bandcamp: the artist's other releases (Bandcamp has no related list yt-dlp exposes, and its pages
    answer plain scripts with a browser check; that is respected, never worked around). [] when the platform or its
    discovery switch is off, or the page gives nothing."""
    cfg = cfg or settings()
    rec = source_record(key, cfg)
    plat = rec.get("platform")
    if plat not in PLATFORMS or not cfg.get(plat) or not cfg.get(plat + "_discovery"):
        return []
    url = public_url(rec.get("url") or "")
    if not url:
        return []
    if plat == "soundcloud":
        target, label = url.rstrip("/") + "/recommended", "soundcloud-related"
    else:
        sp = urllib.parse.urlsplit(url)
        target, label = urllib.parse.urlunsplit((sp.scheme or "https", sp.netloc, "/music", "", "")), "bandcamp-artist"
    try:
        r = _run(_cmd(["--encoding", "utf-8", "-J", "--flat-playlist", "--no-warnings", "--playlist-end", str(int(n) + 2),
                       target]), timeout)
        ents = json.loads(r.stdout).get("entries") or []
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
        return []
    out, seen = [], {url.rstrip("/")}
    for e in ents:
        u = public_url(e.get("url") or e.get("webpage_url") or "").rstrip("/")
        if not u or u in seen:
            continue
        seen.add(u)
        title = clean_title(e.get("title") or "")
        up = e.get("uploader") or e.get("artist") or (rec.get("artist") if plat == "bandcamp" else _uploader_from_url(u))
        artist, t = (songid.split_title(title, up) if songid else (up, title))
        if not t:
            continue
        out.append({"platform": plat, "url": u, "artist": artist or up or "", "title": t,
                    "seconds": e.get("duration"), "label": label})
        if len(out) >= n:
            break
    return out


def discovery_match(key, cfg=None):
    """The same song on YouTube for a SoundCloud / Bandcamp seed, to seed the YouTube Mix, or None. A song that already
    came from YouTube (the DRM fallback) reuses that id; otherwise youtube_match's strict full-length rules apply."""
    cfg = cfg or settings()
    if not cfg.get("discovery_youtube_mix"):
        return None
    rec = source_record(key, cfg)
    if not rec:
        return None
    m = re.search(r"(?:youtube:|v=|youtu\.be/)([A-Za-z0-9_-]{11})", rec.get("audio_from") or "")
    if m:
        return {"id": m.group(1), "how": "audio-from"}
    hit = youtube_match({"title": rec.get("title"), "artist": rec.get("artist"),
                         "original_title": rec.get("original_title")}, rec.get("seconds"), cfg)
    return dict(hit, how="youtube-match") if hit else None


# ------------------------------------------------------------------------------------------------------- links
def detect(url):
    """'soundcloud', 'bandcamp' or None. A Bandcamp artist on their own domain is not recognised: pass --platform."""
    try:
        host = (urllib.parse.urlsplit(url.strip()).hostname or "").lower()
    except ValueError:
        return None
    if host == "soundcloud.com" or host.endswith(".soundcloud.com") or host == "snd.sc":
        return "soundcloud"
    if host == "bandcamp.com" or host.endswith(".bandcamp.com"):
        return "bandcamp"
    return None


def public_url(url):
    """The link without a SoundCloud secret token (/s-XXXX or ?secret_token=) or any query: safe to keep in a tag."""
    try:
        p = urllib.parse.urlsplit(url or "")
    except ValueError:
        return ""
    path = re.sub(r"/s-[A-Za-z0-9]+/?$", "", p.path)
    return urllib.parse.urlunsplit((p.scheme, p.netloc, path, "", ""))


def make_key(platform, ident):
    ident = re.sub(r"[^A-Za-z0-9_-]", "_", str(ident))[:64]
    return "%s-%s" % (PREFIX[platform], ident)


# ------------------------------------------------------------------------------------------------------- yt-dlp
def _cmd(args):
    return ([sys.executable, YTDLP] if YTDLP.endswith(".py") else [YTDLP]) + args


def _run(cmd, timeout):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def _auth(platform, cfg):
    c = cfg.get("soundcloud_cookies") if platform == "soundcloud" else ""
    return ["--cookies", c] if c else []


def _entries(info):
    if not isinstance(info, dict):
        return []
    if info.get("_type") in ("playlist", "multi_video") or "entries" in info:
        out = []
        for e in info.get("entries") or []:
            out += _entries(e)
        return out
    return [info]


def probe(url, platform, cfg, limit=None, timeout=600):
    """-> (entries, error or ""). yt-dlp -J resolves every track (with its formats) of a track, set or album link."""
    # --ignore-no-formats-error: a DRM-locked SoundCloud track still gives its title, artist, album, genre and length,
    # which the YouTube fallback and the tags need (checked on a real set, 30 Nov 2026)
    args = ["--encoding", "utf-8", "-J", "--no-warnings", "--ignore-no-formats-error", "--sleep-requests", "1.5"] + _auth(platform, cfg)
    if limit:
        args += ["--playlist-items", "1:%d" % int(limit)]
    try:
        r = _run(_cmd(args + [url]), timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return [], "probe failed: %s" % type(e).__name__
    try:
        info = json.loads(r.stdout)
    except ValueError:
        m = re.search(r"ERROR:[^\r\n]*", r.stdout + r.stderr)
        return [], (m.group(0) if m else "no JSON from yt-dlp (exit %s)" % r.returncode)
    ents = [e for e in _entries(info) if e.get("id")]
    return (ents[:limit] if limit else ents), ""


def is_preview(fmt):
    """True for a SoundCloud Go+ snippet: yt-dlp adds "preview" to its format id (and gives it preference -10)."""
    fid = str(fmt.get("format_id") or "").lower()
    url = str(fmt.get("url") or "")
    return "preview" in fid or "/preview/" in url or bool(re.search(r"/(?:preview|playlist)/0/30/", url))


def check_entry(platform, info, cfg, allow_streams=False):
    """-> {"ok", "why", "format", "kind"}. Decides from the probe alone, before anything is downloaded."""
    fmts = [f for f in (info.get("formats") or []) if f.get("acodec") != "none" or f.get("format_id") == "download"]
    if not fmts:
        return {"ok": False, "why": "no playable audio on %s (DRM-locked, private, pre-order or region-blocked)" % platform,
                "format": None, "kind": "locked"}
    if platform == "soundcloud":
        full = [f for f in fmts if not is_preview(f)]
        if not full:
            return {"ok": False, "why": "Go+ 30-second preview only; skipped (the full song needs the uploader's "
                    "download or a Go+ login)", "format": None, "kind": "preview"}
        if any(f.get("format_id") == "download" for f in full):
            return {"ok": True, "why": "uploader's original file", "format": "download", "kind": "original"}
        if not (allow_streams or cfg["soundcloud_allow_streams"]):
            return {"ok": False, "why": "the uploader has not enabled downloads; stream copies are off "
                    "(sources.soundcloud_allow_streams)", "format": None, "kind": "stream"}
        full.sort(key=lambda f: (f.get("abr") or 0), reverse=True)
        return {"ok": True, "why": "stream copy (%s)" % full[0].get("format_id"),
                "format": "/".join(str(f["format_id"]) for f in full), "kind": "stream"}
    # Bandcamp: "mp3-128" is the public stream; a free release adds download formats (flac, mp3-320, ...)
    free = [f for f in fmts if str(f.get("format_id") or "") not in ("mp3-128", "mp3")]
    if free:
        return {"ok": True, "why": "free download (%s)" % free[0].get("format_id"), "format": "bestaudio/best", "kind": "free"}
    if not (allow_streams or cfg["bandcamp_allow_streams"]):
        return {"ok": False, "why": "only the 128 kbps stream is offered (not a free release); stream copies are off "
                "(sources.bandcamp_allow_streams)", "format": None, "kind": "stream"}
    return {"ok": True, "why": "128 kbps stream copy", "format": "bestaudio/best", "kind": "stream"}


def _fold(s):
    if songid is not None:
        return songid.fold(s)
    return (s or "").casefold()


# SoundCloud / Bandcamp title junk songid.TITLE_JUNK does not know: "(Creative Commons/Royalty Free + Download In
# Description)", "[FREE DL]", "(OUT NOW)", "| Buy = Free Download" ...
PROMO = re.compile(r"\s*[\(\[\{][^\)\]\}]*\b(?:free\s*(?:dl|download)|download|royalty[- ]free|creative commons|"
                   r"no copyright|copyright free|out now|buy\s*=|click buy|link in|bio|ncs release)\b[^\)\]\}]*[\)\]\}]",
                   re.I)
PROMO_TAIL = re.compile(r"\s*[|*]+\s*(?:free\s*(?:dl|download)\b|buy\s*=|out now\b).*$", re.I)


def clean_title(title):
    t = PROMO_TAIL.sub("", PROMO.sub("", title or "")).strip(" -|*")
    return t or (title or "").strip()


def fields_for(platform, info):
    """{"title", "artist", "album", "original_title", "uploader"} from a yt-dlp info dict."""
    raw = (info.get("title") or "").strip()
    title = clean_title(raw)
    uploader = (info.get("uploader") or "").strip()
    if platform == "bandcamp":
        artist = (info.get("artist") or uploader).strip()
        track = clean_title(info.get("track") or title).strip()
        if artist and _fold(track).startswith(_fold(artist) + " - "):
            track = track[len(artist) + 3:].strip()
        album = (info.get("album") or "").strip()
    else:
        if songid is not None:
            artist, track = songid.split_title(title, uploader)
        else:                                                   # pragma: no cover
            a, sep, b = title.partition(" - ")
            artist, track = (a, b) if sep else (uploader, title)
        album = (info.get("album") or "").strip()
    track = track or title
    genres = info.get("genres") or ([info["genre"]] if info.get("genre") else [])
    date = str(info.get("release_date") or info.get("upload_date") or "")
    return {"title": track, "artist": artist or uploader, "album": album or track, "original_title": raw,
            "uploader": uploader, "genre": "; ".join(g for g in genres if g) if genres else "",
            "date": date[:4] if re.match(r"^\d{4}", date) else ""}


def download(platform, info, verdict, qdir, cfg, timeout=1800):
    """yt-dlp into qdir as <key>.<ext>, cover embedded (cropped square like the YouTube pipeline). -> (path or None, error)."""
    key = make_key(platform, info["id"])
    url = verdict.get("url") or info.get("webpage_url") or info.get("original_url")
    args = ["--encoding", "utf-8", "--no-playlist", "-f", verdict["format"], "-x"]
    if cfg["audio_format"] == "mp3":
        args += ["--audio-format", "mp3", "--audio-quality", "0"]
    # the cover is added afterwards (add_cover): the platform's own square art, or a better one when it is small
    args += ["--sleep-requests", "1.5", "--download-archive", str(qdir / "archive.txt"),
             "-o", str(qdir / (key + ".%(ext)s"))] + ([] if verdict.get("url") else _auth(platform, cfg)) + [url]
    try:
        r = _run(_cmd(args), timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, type(e).__name__
    got = audio_file(qdir, key)
    if got:
        return got, ""
    if "already been recorded in the archive" in (r.stdout + r.stderr):
        return None, "already in the archive (downloaded before)"
    m = re.search(r"ERROR:[^\r\n]*", r.stdout + r.stderr)
    return None, m.group(0) if m else "no file (exit %s)" % r.returncode


def audio_file(folder, key):
    for p in sorted(Path(folder).glob(key + ".*")):
        if p.suffix.lower() in AUDIO_EXT:
            return p
    return None


def length_s(path):
    try:
        import mutagen
        f = mutagen.File(str(path))
        return float(f.info.length) if f is not None and f.info else None
    except Exception:
        return None


def too_short(actual, stated):
    """True when the file is a cut-down copy: a 30 s snippet of a longer song, or well under the page's length."""
    if not actual or not stated or stated <= 0:
        return False
    if stated > 40 and 25 <= actual <= 32:
        return True
    return actual < 0.8 * stated - 2


# ------------------------------------------------------------------------------------------------------- YouTube fallback
EDIT_WORDS = ("edit", "amv", "gmv", "remix", "slowed", "sped", "nightcore", "reverb", "live", "cover", "instrumental",
              "8d", "bass boosted", "flow", "mix", "lyrics video", "karaoke", "1 hour", "loop")


def _words_in(s):
    return set(_norm(s).split())


def youtube_match(fields, seconds, cfg, n=8, timeout=120):
    """The same song on YouTube for a track its own platform will not serve, or None. Strict, so a fan edit is never taken:
    the length is within max(3 s, 3 %), the title holds the song title, the title or channel holds the artist, and no
    edit / remix / sped-up word appears that the original title does not have. A '<artist> - Topic' upload wins ties."""
    if not seconds or not fields.get("title") or not fields.get("artist"):
        return None
    q = "ytsearch%d:%s - %s" % (n, fields["artist"], fields["title"])
    try:
        r = _run(_cmd(["--encoding", "utf-8", "-J", "--flat-playlist", "--no-warnings", q]), timeout)
        ents = json.loads(r.stdout).get("entries") or []
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    want_t, want_a = _norm(fields["title"]), _norm(fields["artist"])
    orig = _words_in(fields.get("original_title") or fields["title"])
    best = None
    for e in ents:
        d, title, ch = e.get("duration"), e.get("title") or "", e.get("channel") or e.get("uploader") or ""
        if not e.get("id") or not d or abs(d - seconds) > max(3.0, 0.03 * seconds):
            continue
        nt = _norm(title)
        if want_t not in nt or want_a not in (nt + " " + _norm(ch)):
            continue
        tw = _words_in(title)
        if any((w in tw if " " not in w else w in nt) and w not in orig for w in EDIT_WORDS):
            continue
        rank = (0 if _norm(ch).endswith("topic") else 1, abs(d - seconds))
        if best is None or rank < best[0]:
            best = (rank, e)
    if not best:
        return None
    e = best[1]
    return {"id": e["id"], "title": e.get("title"), "channel": e.get("channel") or e.get("uploader"),
            "duration": e.get("duration"), "url": "https://www.youtube.com/watch?v=" + e["id"]}


# ------------------------------------------------------------------------------------------------------- covers
SMALL_COVER = 300                                   # px; under this (or a default avatar) a better cover is looked for


def _user_agent(cfg):
    """2 Dec 2026: "Sonomill/0.1 ( <this install's contact> )". Settings > Services and keys (sonokeys) first, then the
    sources.musicbrainz_contact setting, else the project page; never anyone else's address."""
    from sonomill.core import sonokeys
    own = (cfg.get("musicbrainz_contact") or "").strip()
    if own and own.lower() != "no-contact" and not sonokeys.get("musicbrainz_contact"):
        return "Sonomill/%s ( %s )" % (VERSION, sonokeys._CTRL.sub("", own).replace("(", "").replace(")", "")[:200])
    return sonokeys.user_agent()


def _http_bytes(url, timeout=30):                   # replaced in tests
    req = urllib.request.Request(url, headers={"User-Agent": _user_agent({})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def is_avatar(url):
    """True for SoundCloud's uploader picture, which it shows when a track has no artwork of its own."""
    return "/avatars-" in str(url or "") or "default_avatar" in str(url or "")


def art_candidates(info):
    """The platform's artwork URLs, best first. SoundCloud's "original" first, then t500x500; never the default avatar.
    An uploader's own avatar (no track artwork) comes last and only ever counts as a small cover (add_cover)."""
    th = [t for t in (info.get("thumbnails") or []) if t.get("url")]
    if info.get("thumbnail") and not th:
        th = [{"url": info["thumbnail"]}]
    def rank(t):
        u = t["url"]
        return (1 if is_avatar(u) else 0, 0 if "-original." in u else 1 if "t500x500" in u else 2, -(t.get("width") or 0))
    return [t["url"] for t in sorted(th, key=rank) if "default_avatar" not in t["url"]]


def square_jpeg(data):
    """-> (jpeg bytes, side px). A non-square picture is centre-cropped (platform art is square; this only guards)."""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = im.size
    if abs(w - h) > 2:
        s = min(w, h)
        im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=92)
    return out.getvalue(), min(w, h)


def embed_cover(path, jpeg):
    import mutagen
    ext = Path(path).suffix.lower()
    if ext == ".mp3":
        from mutagen.id3 import ID3, APIC
        t = ID3(str(path))
        t.delall("APIC")
        t.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=jpeg))
        t.save(str(path), v2_version=4)
        return
    f = mutagen.File(str(path))
    if ext == ".m4a":
        from mutagen.mp4 import MP4Cover
        f.tags["covr"] = [MP4Cover(jpeg, imageformat=MP4Cover.FORMAT_JPEG)]
    elif ext == ".flac":
        from mutagen.flac import Picture
        pic = Picture(); pic.type = 3; pic.mime = "image/jpeg"; pic.data = jpeg
        f.clear_pictures(); f.add_picture(pic)
    else:
        return                                      # Ogg/Opus covers: left to the cover pipeline
    f.save()


def add_cover(path, info, mb, log=print):
    """The platform's own art when it is 300 px or more; otherwise Cover Art Archive (when MusicBrainz matched a release),
    then the small art. -> {"source", "px"} for the sidecar ("none" when nothing could be fetched)."""
    small = None
    for url in art_candidates(info)[:2]:
        try:
            jpg, px = square_jpeg(_http_bytes(url))
        except Exception:
            continue
        if px >= SMALL_COVER and not is_avatar(url):
            embed_cover(path, jpg); return {"source": "platform", "px": px}
        small = small or (jpg, px, "platform-avatar" if is_avatar(url) else "platform-small")
    rel = (mb or {}).get("release") if (mb or {}).get("status") == "matched" else None
    if rel:
        for url in ("https://coverartarchive.org/release/%s/front-500" % rel,
                    "https://coverartarchive.org/release/%s/front" % rel):
            try:
                jpg, px = square_jpeg(_http_bytes(url))
            except Exception:
                continue
            embed_cover(path, jpg); return {"source": "coverartarchive", "px": px}
    if small:
        embed_cover(path, small[0]); return {"source": small[2], "px": small[1]}
    return {"source": "none", "px": 0}


WEAK_COVERS = ("platform-small", "platform-avatar", "none")


def recover_covers(which="all", apply=False, log=print, cfg=None, probe_fn=None):
    """Second chance for promoted songs whose cover is small, the uploader's avatar or missing (cover "source" in
    WEAK_COVERS): look the song up on MusicBrainz again (a release may have been added since) and take the Cover Art
    Archive front; failing that, the platform's art again (it may have been replaced). Square art is never cropped
    (square_jpeg only trims a non-square picture). A dry run unless apply. -> number of songs improved (or that would be)."""
    cfg = cfg or settings()
    done = 0
    for side in sorted((quarantine(cfg) / "promoted").glob("*.source.json")):
        try:
            rec = json.loads(side.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        key = rec.get("key") or side.name.split(".")[0]
        if which != "all" and key != which:
            continue
        cov = rec.get("cover") or {}
        if cov.get("source") not in WEAK_COVERS:
            continue
        rel = library_rel(key, cfg)
        if not rel:
            log("  %s: not in the library; skipped" % key); continue
        mb = rec.get("musicbrainz") or {}
        if mb.get("status") != "matched" and cfg["musicbrainz_match"]:
            try:
                mb = mb_match(rec.get("title", ""), rec.get("artist", ""), rec.get("seconds"), cfg)
            except Exception as e:                  # network trouble: keep the old cover
                log("  %s: MusicBrainz lookup failed (%s)" % (key, type(e).__name__)); mb = {}
        if not apply:
            log("  %s: cover %s (%s px); would look again (MusicBrainz %s)" % (key, cov.get("source"), cov.get("px", 0),
                                                                             mb.get("status", "skipped")))
            done += 1; continue
        ents, _err = (probe_fn or probe)(rec.get("url", ""), rec.get("platform", "soundcloud"), cfg, limit=1)
        new = add_cover(sonopaths.LIB / rel, ents[0] if ents else {}, mb, log=log)
        grade = lambda c: ({"none": 0, "platform-avatar": 1, "platform-small": 2}.get(c.get("source"), 3), int(c.get("px") or 0))
        better = grade(new) > grade(cov)
        log("  %s: cover %s %s px -> %s %s px%s" % (key, cov.get("source"), cov.get("px", 0), new["source"], new["px"],
                                                     "" if better else " (no better source yet)"))
        if better:
            rec["cover"] = new
            if mb.get("status") == "matched" and (rec.get("musicbrainz") or {}).get("status") != "matched":
                rec["musicbrainz"] = mb             # tags keep their MBIDs for a later `fetch`; only the sidecar learns it
            side.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
            done += 1
    return done


# ------------------------------------------------------------------------------------------------------- tags
TAG_SOURCE = ("SONOMILL_SOURCE", "SONOMILL_SOURCE_URL", "SONOMILL_SOURCE_ID", "SONOMILL_ORIGINAL_TITLE",
              "SONOMILL_UPLOADER", "SONOMILL_LICENSE", "SONOMILL_AUDIO_FROM")
# Picard's names, which Navidrome reads: (ID3 TXXX desc / MP4 freeform name, Vorbis name)
MBID_TAGS = {"artist": ("MusicBrainz Artist Id", "MUSICBRAINZ_ARTISTID"),
             "release": ("MusicBrainz Album Id", "MUSICBRAINZ_ALBUMID"),
             "release_group": ("MusicBrainz Release Group Id", "MUSICBRAINZ_RELEASEGROUPID"),
             "recording": ("MusicBrainz Track Id", "MUSICBRAINZ_TRACKID")}


def write_tags(path, basic, extra, mb=None):
    """basic: {"title","artist","album"} (empty values skipped); extra: {SONOMILL_*: value}; mb: a confident match or None.
    Only ever called on a file in the quarantine."""
    import mutagen
    ext = Path(path).suffix.lower()
    mbids = {k: (mb or {}).get(k) for k in MBID_TAGS if (mb or {}).get(k)}
    if ext == ".mp3":
        from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TPE1, TALB, TXXX, UFID
        try:
            t = ID3(str(path))
        except ID3NoHeaderError:
            t = ID3()
        from mutagen.id3 import TCON, TDRC
        for cls, k in ((TIT2, "title"), (TPE1, "artist"), (TALB, "album"), (TCON, "genre"), (TDRC, "date")):
            if basic.get(k):
                t.setall(cls.__name__, [cls(encoding=3, text=[basic[k]])])
        for k, v in extra.items():
            if v:
                t.setall("TXXX:" + k, [TXXX(encoding=3, desc=k, text=[str(v)])])
        for k, v in mbids.items():
            if k == "recording":
                t.setall("UFID:http://musicbrainz.org", [UFID(owner="http://musicbrainz.org", data=v.encode("ascii"))])
            t.setall("TXXX:" + MBID_TAGS[k][0], [TXXX(encoding=3, desc=MBID_TAGS[k][0], text=[v])])
        t.save(str(path), v2_version=4)
        return
    f = mutagen.File(str(path))
    if f is None:
        raise ValueError("not an audio file mutagen can tag: %s" % Path(path).name)
    if f.tags is None:
        f.add_tags()
    if ext == ".m4a":
        from mutagen.mp4 import MP4FreeForm
        for atom, k in (("\xa9nam", "title"), ("\xa9ART", "artist"), ("\xa9alb", "album"), ("\xa9gen", "genre"),
                        ("\xa9day", "date")):
            if basic.get(k):
                f.tags[atom] = [basic[k]]
        free = dict(extra, **{MBID_TAGS[k][0]: v for k, v in mbids.items()})
        for k, v in free.items():
            if v:
                f.tags["----:com.apple.iTunes:" + k] = [MP4FreeForm(str(v).encode("utf-8"))]
    else:                                   # FLAC, Ogg, Opus: Vorbis comments
        for k in ("title", "artist", "album", "genre", "date"):
            if basic.get(k):
                f.tags[k.upper()] = [basic[k]]
        for k, v in extra.items():
            if v:
                f.tags[k] = [str(v)]
        for k, v in mbids.items():
            f.tags[MBID_TAGS[k][1]] = [v]
    f.save()


def read_basic(path):
    """{"title","artist","album","source"} from a file's own tags (bought Bandcamp files arrive tagged)."""
    try:
        import mutagen
        f = mutagen.File(str(path), easy=True)
    except Exception:
        return {}
    if f is None or not f.tags:
        return {}
    out = {k: (f.tags.get(k) or [""])[0] for k in ("title", "artist", "album")}
    raw = mutagen.File(str(path))
    try:
        if Path(path).suffix.lower() == ".mp3":
            fr = raw.tags.getall("TXXX:SONOMILL_SOURCE")
            out["source"] = str(fr[0].text[0]) if fr else ""
        elif Path(path).suffix.lower() == ".m4a":
            v = raw.tags.get("----:com.apple.iTunes:SONOMILL_SOURCE")
            out["source"] = bytes(v[0]).decode("utf-8") if v else ""
        else:
            out["source"] = (raw.tags.get("SONOMILL_SOURCE") or [""])[0]
    except Exception:
        out["source"] = ""
    return out


# ------------------------------------------------------------------------------------------------------- MusicBrainz
def mb_cache_path():
    return Path(os.environ.get("SONO_MB_CACHE") or (sonopaths.DIGEST / "musicbrainz-cache.sqlite"))


def _mb_db():
    p = mb_cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=30, isolation_level=None)
    con.execute("CREATE TABLE IF NOT EXISTS cache (url TEXT PRIMARY KEY, t REAL, body TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS gate (k TEXT PRIMARY KEY, t REAL)")
    return con


def _http_get(url, ua, timeout=30):              # replaced in tests
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


_clock = time.time
_sleep = time.sleep


MB_EMPTY_S = 600   # 22 Dec 2026 (roadmap 70): how long a search that found nothing is believed


def _found_nothing(data):
    """True for a search answer without results. MusicBrainz's search can answer that while it is overloaded or being
    indexed, so it is asked again soon instead of after 30 days."""
    return isinstance(data, dict) and data.get("count") == 0


MB_WAITS = (3, 6)          # seconds before the second and third try, for jobs nobody is watching
MB_WAITS_SOON = (1.5, 2.5)  # the same when a person is waiting; the gate still keeps every call 1.1 s apart
# 28 Dec 2026: MusicBrainz refused 6 of 8 calls sent well apart from the owner's server ("currently busy", 503, over within half a
# second, "Retry-After: 1"). It turns calls away at random while it is overloaded, so more tries, not longer waits, get an answer.
# In all these take no longer than the waits above.
MB_BUSY = (1, 2, 3, 3)
MB_BUSY_SOON = (1, 1, 2)
MB_AFTER_MAX = 10           # seconds: the longest Retry-After that is waited for


def _refused(e):
    """Seconds MusicBrainz asks to wait when it is busy (503) or thinks we ask too much (429); None for anything else."""
    if getattr(e, "code", None) not in (429, 503):
        return None
    try:
        return max(0, int((getattr(e, "headers", None) or {}).get("Retry-After") or 0))
    except (TypeError, ValueError):
        return 0


def mb_get(path, params, cfg, retries=3, max_age=None, waits=MB_WAITS):
    """One MusicBrainz call through the machine-wide 1.1 s gate and the cache. -> parsed JSON, or {"_error": why} when
    MusicBrainz didn't answer: that is never "nothing found", so callers must look for it. "_busy": True with it says that it
    refused every try at once, so the next call may well work.
    max_age: seconds a cached answer stays good (default 30 days); new-release checks pass a day so they see news.
    waits: how long to hold off before each new try; a busy MusicBrainz is asked more often than that (MB_BUSY)."""
    url = MB_API + path + "?" + urllib.parse.urlencode(dict(params, fmt="json"))
    keep = MB_CACHE_DAYS * 86400 if max_age is None else max_age
    con = _mb_db()
    try:
        row = con.execute("SELECT t, body FROM cache WHERE url=?", (url,)).fetchone()
        if row and _clock() - row[0] < keep:
            data = json.loads(row[1])
            if not _found_nothing(data) or _clock() - row[0] < min(keep, MB_EMPTY_S):
                return data
        ua = _user_agent(cfg)
        busy, refusals, attempt = MB_BUSY_SOON if waits is MB_WAITS_SOON else MB_BUSY, 0, 0
        while True:
            con.execute("BEGIN IMMEDIATE")            # one waiter at a time across processes
            try:
                g = con.execute("SELECT t FROM gate WHERE k='mb'").fetchone()
                wait = (g[0] + MB_INTERVAL - _clock()) if g else 0
                if wait > 0:
                    _sleep(wait)
                con.execute("INSERT OR REPLACE INTO gate VALUES ('mb', ?)", (_clock(),))
            finally:
                con.execute("COMMIT")
            try:
                body = _http_get(url, ua)
            except Exception as e:                    # 503 = slow down; anything else: try again a little later
                if getattr(e, "code", None) == 404:   # an id or link MusicBrainz doesn't have: asking again changes nothing
                    return {"_error": type(e).__name__, "_missing": True}
                after = _refused(e)
                if after is not None:
                    if refusals == len(busy) or after > MB_AFTER_MAX:
                        return {"_error": type(e).__name__, "_busy": True}
                    _sleep(max(after, busy[refusals]))
                    refusals += 1
                    continue
                attempt += 1
                if attempt >= retries:
                    return {"_error": type(e).__name__}
                _sleep(waits[min(attempt - 1, len(waits) - 1)])
                continue
            con.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)", (url, _clock(), body))
            return json.loads(body)
    finally:
        con.close()


def _norm(s):
    s = _fold(s)
    s = re.sub(r"\s*[\(\[][^\)\]]*(?:official|lyric|audio|video|visuali[sz]er|free download|out now)[^\)\]]*[\)\]]", " ", s)
    if songid is not None:
        return " ".join(songid.words(s))
    return " ".join(re.findall(r"\w+", s))


# 21 Dec 2026 (server check of Find a cover, 48f): "Wish feat. Trippie Redd" by Diplo never matched, because MusicBrainz
# titles the recording "Wish" and puts the guest in the artist credit. A featured-artist part of a title is credit, not
# title: it is left out of the search and of the title compare. "with" counts only inside brackets ("Stay With Me").
FEAT_TITLE = re.compile(r"\s*(?:[\(\[]\s*(?:feat\.?|ft\.?|featuring|with)\s[^\)\]]*[\)\]]"
                        r"|\s(?:feat\.?|ft\.?|featuring)\s.*$)", re.I)


def core_title(s):
    """The title without its featured artists: "Wish (feat. Trippie Redd)" and "Wish feat. Trippie Redd" -> "Wish"."""
    c = FEAT_TITLE.sub("", s or "").strip()
    return c or (s or "").strip()


def _first_name(credit):
    if songid is not None:
        names = songid.artist_names(credit)
        return names[0] if names else ""
    return re.split(r"\s*(?:[,;&]|\s(?:feat\.?|ft\.?|featuring|x)\s)\s*", credit or "", flags=re.I)[0]


def _q(s):
    return '"%s"' % (s or "").replace("\\", "\\\\").replace('"', '\\"')


def mb_match(title, artist, seconds, cfg):
    """-> {"status": "matched"|"review"|"none"|"error", ...}. "matched" only when title and artist agree after folding, the
    length is within 7 s, and MusicBrainz scores it 90+; then it carries recording / artist / release / release_group ids."""
    if not title or not artist:
        return {"status": "none", "why": "no title or artist to search"}
    core = core_title(title)
    q = "recording:%s AND artist:%s" % (_q(core), _q(artist))
    data = mb_get("recording", {"query": q, "limit": 5}, cfg)
    if data is None or "_error" in (data or {}):
        return {"status": "error", "why": (data or {}).get("_error", "no answer")}
    cands = []
    for rec in data.get("recordings") or []:
        credit = rec.get("artist-credit") or []
        names = "".join((c.get("name") or "") + (c.get("joinphrase") or "") for c in credit)
        first = (credit[0].get("artist") or {}) if credit else {}
        length = rec.get("length")
        d_ok = None if not (length and seconds) else abs(length / 1000.0 - seconds) <= 7
        t_ok = _norm(core_title(rec.get("title"))) == _norm(core)
        a_ok = (_norm(artist) in (_norm(names), _norm(first.get("name")))
                or (bool(first.get("name")) and _norm(_first_name(artist)) == _norm(first.get("name"))))
        rels = rec.get("releases") or []
        rels.sort(key=lambda r: (r.get("status") != "Official", r.get("date") or "9999"))
        rel = rels[0] if rels else {}
        cands.append({"recording": rec.get("id"), "title": rec.get("title"), "artist": names,
                      "artist_id": first.get("id"), "length_s": round(length / 1000.0, 1) if length else None,
                      "score": int(rec.get("score") or 0), "title_ok": t_ok, "artist_ok": a_ok, "length_ok": d_ok,
                      "release": rel.get("id"), "release_title": rel.get("title"),
                      "release_group": (rel.get("release-group") or {}).get("id")})
    if not cands:
        return {"status": "none", "why": "no MusicBrainz results"}
    good = [c for c in cands if c["title_ok"] and c["artist_ok"] and c["length_ok"] and c["score"] >= 90]
    if good:
        c = good[0]
        return {"status": "matched", "recording": c["recording"], "artist": c["artist_id"], "release": c["release"],
                "release_group": c["release_group"], "release_title": c["release_title"], "score": c["score"]}
    return {"status": "review", "why": "no candidate agrees on title, artist and length", "candidates": cands[:3]}


# ------------------------------------------------------------------------------------------------------- records
def _sidecar(qdir, key):
    return Path(qdir) / (key + ".source.json")


def _append(path, rec):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _known(qdir, key):
    q = Path(qdir)                                 # rejected\<key>.source.json = the owner said no (reject()); never again
    return any(p.exists() for p in (_sidecar(q, key), q / "promoted" / (key + ".source.json"),
                                    q / "rejected" / (key + ".source.json")))


def ingest_file(path, key, platform, fields, src_url, src_id, license_, stated_s, cfg, qdir, log=print, kind="",
                info=None, audio_from=""):
    """Length guard, MusicBrainz, tags, sidecar for one file already in the quarantine. -> the sidecar record."""
    qdir = Path(qdir)
    actual = length_s(path)
    if too_short(actual, stated_s):
        rej = qdir / "rejected"
        rej.mkdir(parents=True, exist_ok=True)
        Path(path).replace(rej / Path(path).name)
        why = "file is %.0f s but the page says %.0f s (a preview or a cut copy)" % (actual, stated_s)
        _append(qdir / "rejected.jsonl", {"key": key, "t": int(time.time()), "why": why})
        log("  %s: REJECTED, %s; moved to rejected\\" % (key, why))
        return None
    mb = {"status": "off"}
    if cfg["musicbrainz_match"]:
        mb = mb_match(fields["title"], fields["artist"], actual or stated_s, cfg)
    extra = {"SONOMILL_SOURCE": platform, "SONOMILL_SOURCE_URL": public_url(src_url), "SONOMILL_SOURCE_ID": src_id,
             "SONOMILL_ORIGINAL_TITLE": fields.get("original_title"), "SONOMILL_UPLOADER": fields.get("uploader"),
             "SONOMILL_LICENSE": license_, "SONOMILL_AUDIO_FROM": audio_from}
    write_tags(path, fields, extra, mb if mb.get("status") == "matched" else None)
    cover = add_cover(path, info or {}, mb, log=log) if info is not None else {"source": "none", "px": 0}
    rec = {"key": key, "platform": platform, "kind": kind, "file": Path(path).name, "url": src_url, "id": src_id,
           "title": fields["title"], "artist": fields["artist"], "album": fields["album"],
           "original_title": fields.get("original_title"), "seconds": round(actual, 1) if actual else None,
           "genre": fields.get("genre"), "audio_from": audio_from, "cover": cover, "musicbrainz": mb, "t": int(time.time())}
    if mb.get("status") == "review":
        _append(qdir / "review.jsonl", {"key": key, "title": fields["title"], "artist": fields["artist"],
                                        "candidates": mb.get("candidates", [])})
    _sidecar(qdir, key).write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    log("  %s: %s - %s (%s s), MusicBrainz %s, cover %s %spx%s" % (key, fields["artist"], fields["title"], rec["seconds"],
        mb.get("status"), cover["source"], cover["px"], ", audio from " + audio_from if audio_from else ""))
    return rec


def fetch(url, platform=None, dry=False, limit=None, allow_streams=False, log=print, cfg=None):
    """Probe a SoundCloud or Bandcamp link and bring every acceptable track into the quarantine. -> exit code."""
    cfg = cfg or settings()
    platform = platform or detect(url)
    if platform not in PLATFORMS:
        log("not a SoundCloud or Bandcamp link (for a Bandcamp artist on their own domain, pass --platform bandcamp)")
        return 2
    if not cfg[platform]:
        log("%s is switched off (sources.%s in dashboard\\config.json)" % (platform, platform))
        return 3
    qdir = quarantine(cfg)
    entries, err = probe(url, platform, cfg, limit=limit)
    if not entries:
        log("nothing found: %s" % (err or "no tracks")); return 1
    log("%s: %d track(s)%s; quarantine %s" % (platform, len(entries), " (dry run)" if dry else "", qdir))
    got = 0
    for info in entries:
        key = make_key(platform, info["id"])
        if _known(qdir, key):
            log("  %s: already in the quarantine or promoted; skipped" % key); continue
        v = check_entry(platform, info, cfg, allow_streams=allow_streams)
        fields = fields_for(platform, info)
        audio_from = ""
        if not v["ok"] and v["kind"] == "locked" and cfg["youtube_fallback"]:
            yt = youtube_match(fields, info.get("duration"), cfg)
            if yt:
                v = {"ok": True, "why": "locked on %s; same song on YouTube (%s, %ss)" % (platform, yt["channel"], yt["duration"]),
                     "format": "bestaudio/best", "kind": "youtube-fallback", "url": yt["url"]}
                audio_from = "youtube:" + yt["id"]
            else:
                v = dict(v, why=v["why"] + "; no full-length YouTube upload matches artist, title and length")
        if not v["ok"]:
            log("  %s: skipped, %s" % (key, v["why"]))
            if not dry:
                _append(qdir / "rejected.jsonl", {"key": key, "t": int(time.time()), "why": v["why"],
                                                  "url": public_url(info.get("webpage_url"))})
            continue
        if dry:
            log("  %s: would download (%s): %s - %s" % (key, v["why"], fields["artist"], fields["title"])); continue
        qdir.mkdir(parents=True, exist_ok=True)
        path, derr = download(platform, info, v, qdir, cfg)
        if not path:
            log("  %s: download failed: %s" % (key, derr[:160])); continue
        rec = ingest_file(path, key, platform, fields, info.get("webpage_url") or url, str(info["id"]),
                          info.get("license") or "", info.get("duration"), cfg, qdir, log=log, kind=v["kind"],
                          info=info, audio_from=audio_from)
        got += 1 if rec else 0
    if not dry:
        log("%d new song(s) in the quarantine" % got)
    return 0


# ------------------------------------------------------------------------------------------------------- purchases
def purchases(dry=False, log=print, cfg=None, run=None):
    """Bought Bandcamp albums: bandcampsync (its own program) into <quarantine>\\bandcamp-purchases, then source tags and
    MusicBrainz on every file not tagged yet. -> exit code. The cookies file is passed by path and never read or printed."""
    cfg = cfg or settings()
    if not cfg["bandcamp_purchases"]:
        log("Bandcamp purchases are switched off (sources.bandcamp_purchases)"); return 3
    if not cfg["bandcampsync"] or not cfg["bandcamp_cookies"]:
        log("set sources.bandcampsync (the program) and sources.bandcamp_cookies (its cookies.txt) first"); return 2
    dest = quarantine(cfg) / "bandcamp-purchases"
    dest.mkdir(parents=True, exist_ok=True)
    cmd = shlex.split(cfg["bandcampsync"], posix=(os.name != "nt"))
    cmd += ["--cookies", cfg["bandcamp_cookies"], "--directory", str(dest), "--format", cfg["bandcamp_format"]]
    if dry:
        cmd.append("--dry-run")
    run = run or (lambda c: subprocess.run(c, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                           timeout=6 * 3600))
    try:
        r = run(cmd)
    except (OSError, subprocess.TimeoutExpired) as e:
        log("bandcampsync did not run: %s" % type(e).__name__); return 1
    log("bandcampsync exit %s" % getattr(r, "returncode", "?"))
    if dry:
        return 0
    n = tag_purchases(dest, cfg, log=log)
    log("%d bought track(s) tagged" % n)
    return 0 if getattr(r, "returncode", 0) == 0 else 1


def tag_purchases(dest, cfg, log=print):
    """Source tags and MusicBrainz for every audio file under dest that has no SONOMILL_SOURCE yet. -> files tagged."""
    n = 0
    for p in sorted(Path(dest).rglob("*")):
        if p.suffix.lower() not in AUDIO_EXT or not p.is_file():
            continue
        cur = read_basic(p)
        if cur.get("source"):
            continue
        idf = p.parent / "bandcamp_item_id.txt"
        item = idf.read_text(encoding="utf-8", errors="replace").strip() if idf.exists() else ""
        title = cur.get("title") or p.stem
        artist = cur.get("artist") or p.parent.parent.name
        mb = mb_match(title, artist, length_s(p), cfg) if cfg["musicbrainz_match"] else {"status": "off"}
        extra = {"SONOMILL_SOURCE": "bandcamp-purchase", "SONOMILL_SOURCE_ID": item}
        write_tags(p, {}, extra, mb if mb.get("status") == "matched" else None)
        if mb.get("status") == "review":
            _append(Path(dest).parent / "review.jsonl", {"file": str(p.relative_to(dest)), "title": title,
                                                         "artist": artist, "candidates": mb.get("candidates", [])})
        log("  %s: MusicBrainz %s" % (p.relative_to(dest), mb.get("status")))
        n += 1
    return n


def refresh(which, log=print, cfg=None):
    """Probe a waiting song's page again and redo its title cleanup, tags, MusicBrainz and cover (quarantine files only)."""
    cfg = cfg or settings()
    qdir = quarantine(cfg)
    recs = [r for r in waiting(cfg) if which == "all" or r.get("key") == which]
    for r in recs:
        ents, err = probe(r["url"], r["platform"], cfg, limit=1)
        path = qdir / r["file"]
        if not ents or not path.exists():
            log("  %s: not refreshed (%s)" % (r["key"], err or "file missing")); continue
        info = ents[0]
        ingest_file(path, r["key"], r["platform"], fields_for(r["platform"], info), r["url"], r["id"],
                    info.get("license") or "", info.get("duration"), cfg, qdir, log=log, kind=r.get("kind", ""),
                    info=info, audio_from=r.get("audio_from") or "")
    return 0 if recs else 1


# ------------------------------------------------------------------------------------------------------- waiting / promote
def waiting(cfg=None):
    qdir = quarantine(cfg)
    out = []
    for p in sorted(qdir.glob("*.source.json")) if qdir.exists() else []:
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out


def promote(which, apply=False, log=print, cfg=None, refresh_lists=True):
    """Move quarantined songs into <promote_to>\\<SoundCloud|Bandcamp>. A dry run unless apply. Never overwrites; the
    sidecar moves to <quarantine>\\promoted so a later fetch skips the song."""
    cfg = cfg or settings()
    qdir = quarantine(cfg)
    recs = [r for r in waiting(cfg) if which == "all" or r.get("key") == which]
    if not recs:
        log("nothing waiting%s" % ("" if which == "all" else " under %s" % which)); return 1
    root = promote_root(cfg)
    moved = 0
    for r in recs:
        src = qdir / r["file"]
        dest = root / FOLDER.get(r["platform"], "Other") / r["file"]
        if not src.exists():
            log("  %s: file missing in the quarantine" % r["key"]); continue
        if dest.exists():
            log("  %s: %s already exists; left in the quarantine" % (r["key"], dest)); continue
        if not apply:
            log("  would move %s -> %s (MusicBrainz %s)" % (r["file"], dest, (r.get("musicbrainz") or {}).get("status")))
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        from sonomill.core import durable                            # 10 Dec 2026: whole file in one step, also when the quarantine is on another drive
        durable.move_into_place(src, dest)
        (qdir / "promoted").mkdir(exist_ok=True)
        r["promoted"] = int(time.time())
        (qdir / "promoted" / (r["key"] + ".source.json")).write_text(json.dumps(r, ensure_ascii=False, indent=1),
                                                                      encoding="utf-8")
        _sidecar(qdir, r["key"]).unlink()
        log("  moved %s -> %s" % (r["file"], dest))
        moved += 1
    if not apply:
        log("dry run: nothing moved (add --apply)")
    elif moved and refresh_lists:
        try:
            playlists(log=log, cfg=cfg)
        except Exception as e:                    # the songs are in; the nightly run writes the lists next time
            log("  lists not refreshed: %s" % e)
    return 0


def _hours(cfg):
    try:
        return max(0.0, float(cfg.get("auto_promote_hours") or 0))
    except (TypeError, ValueError):
        return 24.0


def auto_candidates(cfg=None, now=None):
    """The waiting songs the nightly run may move on its own: [(record, why)] and [(record, why it waits)]."""
    cfg = cfg or settings()
    now = time.time() if now is None else now
    mode, hours = cfg["auto_promote"], _hours(cfg)
    ready, held = [], []
    for r in waiting(cfg):
        status = (r.get("musicbrainz") or {}).get("status")
        age = (now - (r.get("t") or now)) / 3600.0
        if mode == "off":
            held.append((r, "auto_promote is off"))
        elif age < hours:
            held.append((r, "waits %.0f more hour(s)" % (hours - age)))
        elif mode == "matched" and status != "matched":
            held.append((r, "MusicBrainz %s (auto_promote is \"matched\")" % status))
        else:
            ready.append((r, "MusicBrainz %s, %.0f h in the quarantine" % (status, age)))
    return ready, held


def promote_auto(apply=False, log=print, cfg=None, now=None):
    """Nightly step: promote() every song auto_candidates() lets through, then refresh the lists once. Does nothing while
    "auto_promote" is "off" (the default: the owner promotes by hand or from the dashboard)."""
    cfg = cfg or settings()
    if cfg["auto_promote"] == "off":
        log("auto_promote is off; nothing moved"); return 0
    ready, held = auto_candidates(cfg, now)
    for r, why in held:
        log("  %s: kept in the quarantine (%s)" % (r["key"], why))
    if not ready:
        log("nothing ready to promote"); return 0
    before = len(waiting(cfg))
    for r, why in ready:
        log("  %s: %s" % (r["key"], why))
        promote(r["key"], apply=apply, log=log, cfg=cfg, refresh_lists=False)
    if apply and len(waiting(cfg)) < before:
        try:
            playlists(log=log, cfg=cfg)
        except Exception as e:
            log("  lists not refreshed: %s" % e)
    return 0


def reject(key, log=print, cfg=None, why="rejected by the owner"):
    """Take a waiting song out of the quarantine into <quarantine>\rejected (never deleted; a later fetch skips it)."""
    cfg = cfg or settings()
    qdir = quarantine(cfg)
    recs = [r for r in waiting(cfg) if r.get("key") == key]
    if not recs:
        log("%s is not waiting in the quarantine" % key); return 1
    r = recs[0]
    rej = qdir / "rejected"
    rej.mkdir(exist_ok=True)
    src = qdir / r["file"]
    if src.exists():
        src.replace(rej / r["file"])
    _sidecar(qdir, key).replace(rej / (key + ".source.json"))
    _append(qdir / "rejected.jsonl", {"key": key, "t": int(time.time()), "why": why})
    log("  %s: moved to rejected\\" % key)
    return 0


# ------------------------------------------------------------------------------------------------------- playlists
MERGED_NAME = "All my music"
PLATFORM_LIST = {"soundcloud": "SoundCloud", "bandcamp": "Bandcamp"}


def _mods():
    from sonomill.core import users                         # late: both read users.json; tests pass fakes instead
    from sonomill.fetch import sources
    return users, sources


def _rel(path):
    """Library-relative posix path of a file under the library, or None."""
    try:
        return Path(path).resolve().relative_to(sonopaths.LIB.resolve()).as_posix()
    except (ValueError, OSError):
        return None


def list_entries(list_file):
    """Library-relative paths named by an .m3u8 (relative to the list's own folder), in order; [] when unreadable."""
    p = Path(list_file)
    try:
        text = p.read_text(encoding="utf-8-sig")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        r = _rel(p.parent / s.replace("\\", "/"))
        if r and r not in out:
            out.append(r)
    return out


def write_list(target, name, rels, prefix="", log=print, dry=False):
    """An .m3u8 of library-relative paths (only files that exist). Same guards as sources.write_mirror: nothing is written
    for an empty list, or when it would shrink by 20% and more than 25 tracks. -> True when written (or would be)."""
    lines = []
    for r in rels:
        if r and (prefix + r) not in lines and (sonopaths.LIB / r).is_file():
            lines.append(prefix + r)
    if not lines:
        log("  list %s: empty; not written" % name); return False
    target = Path(target)
    old = list_entries(target) if target.exists() else []
    if old and len(lines) < int(len(old) * 0.8) and len(old) - len(lines) > 25:
        log("  list %s: STOP, %d tracks would replace %d; left unchanged" % (name, len(lines), len(old))); return False
    text = "#EXTM3U\n#PLAYLIST:" + name + "\n" + "\n".join(lines) + "\n"
    if target.exists() and target.read_text(encoding="utf-8") == text:
        return False
    if dry:
        log("  list %s: would write %d tracks (%s)" % (name, len(lines), target)); return True
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    replace_retry(tmp, target)
    log("  list %s: %d tracks" % (name, len(lines)))
    return True


def platform_songs(platform, cfg=None):
    """Library-relative paths of the promoted songs of one platform, newest promotion first."""
    cfg = cfg or settings()
    folder = promote_root(cfg) / FOLDER[platform]
    if not folder.is_dir():
        return []
    when = {}
    for p in (quarantine(cfg) / "promoted").glob(PREFIX[platform] + "-*.source.json"):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
            when[r["file"]] = r.get("promoted") or r.get("t") or 0
        except (OSError, ValueError, KeyError):
            pass
    files = [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in AUDIO_EXT]
    files.sort(key=lambda f: (when.get(f.name) or f.stat().st_mtime, f.name), reverse=True)
    return [r for r in (_rel(f) for f in files) if r]


def _owner_rel(vid, folders):
    """Where a song of the owner's is, as a library-relative path: the main folder first, then the Discovery trial folder,
    since a song kept from Discovery stays where it is and only the playlist changes. None when it isn't downloaded."""
    for folder in folders:
        if (sonopaths.LIB / folder / (vid + ".mp3")).is_file():
            return "%s%s.mp3" % (folder, vid)
    return None


def playlists(dry=False, log=print, cfg=None, mods=None):
    """The owner's per-platform lists and every user's merged list. -> number of lists written."""
    cfg = cfg or settings()
    users, sources = mods or _mods()
    n = 0
    plat_files = []
    for platform, label in PLATFORM_LIST.items():
        rels = platform_songs(platform, cfg)
        target = sonopaths.LIB / (label + ".m3u8")
        if rels:
            n += write_list(target, label, rels, log=log, dry=dry)
        plat_files.append(target)
    for u in users.all():
        uid = u["uid"]
        if uid == users.OWNER_UID:
            parts = [p for f in sources.owner_lists() for p in list_entries(f)]
            gym = getattr(sources, "OWNER_GYM_IDS", None)
            if gym and Path(gym).exists():
                ids = [l.strip() for l in Path(gym).read_text(encoding="utf-8-sig", errors="replace").splitlines()]
                parts += [r for r in (_owner_rel(i, users.OWNER_FOLDERS) for i in ids if sources.ID_RE.match(i)) if r]
            for src in sources.owner_extras():
                parts += list_entries(sonopaths.LIB / (sources.list_name(uid, src) + ".m3u8"))
            for f in plat_files:
                parts += list_entries(f)
            n += write_list(sonopaths.LIB / (MERGED_NAME + ".m3u8"), MERGED_NAME, parts, log=log, dry=dry)
        else:
            folder = sonopaths.LIB / "_playlists" / users.dir(uid).name
            parts = []
            for src in u.get("sources", []):
                name = sources.mirror_name(uid, src.get("name") or ("YouTube - %s" % src["id"]), src["id"])
                parts += list_entries(folder / (name + ".m3u8"))
            n += write_list(folder / (MERGED_NAME + ".m3u8"), MERGED_NAME, parts, prefix="../../", log=log, dry=dry)
    return n


# ------------------------------------------------------------------------------------------------------- main
def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["status", "fetch", "purchases", "list", "promote", "reject", "playlists", "refresh",
                                       "covers", "related"])
    ap.add_argument("target", nargs="?")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--platform", choices=PLATFORMS)
    ap.add_argument("--allow-streams", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        if not a.target:
            print("fetch needs a link"); return 2
        return fetch(a.target, platform=a.platform, dry=a.dry_run, limit=a.limit, allow_streams=a.allow_streams)
    if a.cmd == "purchases":
        return purchases(dry=a.dry_run)
    if a.cmd == "refresh":
        return refresh(a.target or "all")
    if a.cmd == "playlists":
        playlists(dry=a.dry_run); return 0
    if a.cmd == "promote":
        if a.target == "auto":
            return promote_auto(apply=a.apply)
        return promote(a.target or "all", apply=a.apply)
    if a.cmd == "reject":
        if not a.target:
            print("reject needs a song key such as sc-123"); return 2
        return reject(a.target)
    if a.cmd == "covers":
        n = recover_covers(a.target or "all", apply=a.apply)
        print("%d song(s) %s" % (n, "got a better cover" if a.apply else "would be looked at again (dry run; add --apply)"))
        return 0
    if a.cmd == "related":
        if not is_source_key(a.target or ""):
            print("related needs a song key such as sc-123"); return 2
        for c in related(a.target, n=a.limit or 10):
            print("%-18s %s - %s  %s" % (c["label"], c["artist"], c["title"], c["url"]))
        m = discovery_match(a.target)
        print("YouTube match for the Mix fallback: %s" % ("%s (%s)" % (m["id"], m["how"]) if m else "none"))
        return 0
    cfg = settings()
    rows = waiting(cfg)
    if a.cmd == "list":
        for r in rows:
            print("%-14s %-10s %-9s %s - %s" % (r["key"], r["platform"], (r.get("musicbrainz") or {}).get("status"),
                                               r.get("artist"), r.get("title")))
        print("%d waiting in %s" % (len(rows), quarantine(cfg)))
        return 0
    for k in SOURCE_DEFAULTS:
        v = cfg[k]
        if k in ("soundcloud_cookies", "bandcamp_cookies") and v:
            v = "(set)"
        print("sources.%-26s %s" % (k, v))
    print("quarantine %s (%d waiting) | promote to %s" % (quarantine(cfg), len(rows), promote_root(cfg)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
