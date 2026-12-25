r"""sonomill/lyrics/sync.py, was lyrics-sync.py - synced lyrics from LRCLIB for every song that has none (library-sync job, step "lyrics").

Python port (9 Dec 2026) of the owner's lyrics-sync.ps1 (16 Oct 2026), so Docker and Linux installs get lyrics too. The
matching rules are the same as the PowerShell version, which has run on the owner's server since October:

  * YouTube-sourced tags are messy ("Doja Cat - Get Into It (Yuh) (Lyrics)" with the channel as the artist). The title
    is cleaned, the real artist split out ("Artist - Title", or a "<name> - Topic" channel), and LRCLIB is searched.
  * A result is accepted only when title AND artist agree, and (for synced lyrics) the song length is within
    --tolerance seconds (2 s since 9 Dec 2026; was 5). Never a title-only match: generic titles belong to many songs.
    Of all synced results from all searches, the one closest to our length wins, so the lines are not early or late.
  * Covers, remixes, slowed/sped-up and other versions (a word like that in brackets or after " - ") never get the
    original's synced timing; a cover gets nothing from the original at all, since its words may differ.
  * Saved next to the song as <song>.lrc (synced) or <song>.txt (plain), which Navidrome serves.
  * Songs that already have a lyrics sidecar are skipped; misses are remembered for --retry-days; songs whose lookup hit
    a network error wait --neterr-cooldown minutes; one request at a time (LRCLIB rate-limits parallel requests).
  * Fallback: when the tags are too messy or nothing matched, the local model's guess of artist and title from
    genre-results.jsonl (genre-tagger.py) is tried once, with stricter rules: recognised and confidence >= 70, synced only
    when the length agrees (else plain .txt), a result under half or over double our length is a different recording.
    Every such match is listed in lyrics-ai-matches.tsv for spot checks.
  * Songs whose lyrics were moved into the lyrics-quarantine folder (a wrong match) are never looked up again.

Writes only <song>.lrc / <song>.txt sidecars and its own state files next to this script. Never touches audio or tags.
Sends only artist and title text, with this install's contact in the User-Agent (Settings > Services and keys).

  python lyrics-sync.py --dry-run --limit 20    show what it would search for, no network
  python lyrics-sync.py --limit 20              try 20 songs for real
  python lyrics-sync.py                         whole library (about an hour the first time)
Exit 0 = fine (including "nothing to do" and "another run is active").
"""
import argparse
import json
import os
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import sonomill.lyrics  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths  # noqa: E402
from sonomill.core import sonokeys   # noqa: E402
from sonomill.lyrics import marks as lyrics_marks  # noqa: E402  (roadmap 16: transcribed lyrics give way to real ones)

HERE = Path(sonopaths.NAV)
MISS_FILE = HERE / "lyrics-misses.tsv"
LOG_FILE = HERE / "lyrics-sync.log"
NETERR_FILE = HERE / "lyrics-neterr.tsv"
LOCK_FILE = HERE / "lyrics-sync.lock"
AI_TRIED_FILE = HERE / "lyrics-ai-tried.tsv"
AI_AUDIT_FILE = HERE / "lyrics-ai-matches.tsv"
AI_VERDICT_FILE = HERE / "genre-results.jsonl"
TRANSCRIBED_LEDGER = HERE / lyrics_marks.LEDGER_NAME          # lyrics-transcribe.py's list of what it wrote
TRANSCRIBED_REPLACED = Path(sonopaths.AI) / "lyrics-transcribe" / "replaced"
API = "https://lrclib.net/api/search?"
CLOSE_ENOUGH = 0.5      # seconds: a synced result this close in length ends the search early

AUDIO_EXTS = (".mp3", ".m4a", ".flac", ".opus", ".ogg", ".wav")
SIDECAR_EXTS = (".lrc", ".elrc", ".ttml", ".srt", ".yaml", ".yml", ".txt")

# Words that mark a bracketed chunk as "not part of the song title".
JUNK_WORDS = (r"lyrics?|lyric video|official|audio|video|visuali[sz]er|hd|hq|4k|remix|sped|slowed|reverb|nightcore|"
              r"bass boosted|edit|mix|clean|explicit|music video|feat\.?|ft\.?|prod\.?|version|remaster(?:ed)?|project file")
JUNK_BRACKET = re.compile(r"[\(\[][^\)\]]*\b(?:" + JUNK_WORDS + r")\b[^\)\]]*[\)\]]", re.I)
ARTIST_SPLIT = re.compile(r"\s*(?:,|&|;|\bfeat\.?|\bft\.?)\s*", re.I)
# Words that mark a different version of a song: its timing (or, for a cover, even its words) differs from the original's.
VARIANT = re.compile(r"\b(cover|remix|edm|edit|slowed|sped|nightcore|reverb|mashup|bootleg|flip|8d)\b", re.I)
PLACEHOLDER = re.compile(r"^(unknown|unknown artist|unknown title|n/?a|none|null|artist|title|song)$", re.I)


class Run:
    """Settings and counters of one run (what the PowerShell version kept in $script: variables)."""

    def __init__(self, args):
        self.a = args
        self.start = time.time()
        self.last_http = ""
        self.last_request = 0.0
        self.quiet = args.dry_run or args.ai_preview

    def log(self, msg):
        line = "%s  %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
        print(line)
        if not self.quiet:
            try:
                with open(LOG_FILE, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass

    def over_budget(self):
        return time.time() - self.start >= self.a.budget


# ---------------------------------------------------------------------------------------------------- text helpers
def clean_text(s):
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)                       # fancy Unicode letters (bold/fullwidth) to plain ones
    s = re.sub("[​-‏⁠﻿]", "", s)
    s = re.sub("[【〔﹝「『]", "(", s)     # exotic brackets -> normal ones so the junk filter sees inside
    s = re.sub("[】〕﹞」』]", ")", s)
    s = re.split(r"\s+\|\s+", s)[0]
    s = JUNK_BRACKET.sub("", s)
    s = re.sub(r"(?i)\s+(?:feat\.?|ft\.?)\s+.+$", "", s)        # "Song ft. Someone": LRCLIB titles usually leave this off
    s = re.sub(r"(?i)\s*[-–:]?\s*\blyrics?(\s+video)?\s*$", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    while s.endswith(")") and s.count(")") > s.count("("):      # leftovers from doubled brackets
        s = s[:-1].rstrip()
    return s


def norm_key(s):
    """Lowercase letters and digits only; fancy letters folded and accents stripped (NFKD)."""
    if not s:
        return ""
    d = unicodedata.normalize("NFKD", s)
    d = "".join(ch for ch in d if not unicodedata.combining(ch))
    return "".join(ch for ch in d.lower() if ch.isalnum())


def variant_marks(title):
    """Lower-case variant words in a raw title, e.g. {"cover", "edm"} for "IDOL (English EDM Cover)"."""
    t = unicodedata.normalize("NFKC", title or "")
    t = re.sub("[【〔﹝「『]", "(", re.sub("[】〕﹞」』]", ")", t))
    # Only where uploads put them: inside brackets, or as the last part after " - " / " | " ending in such a word
    # ("Song - Slowed", "Song | sped up"), so a real title like "Cover Me" or "Take Cover" is not a variant.
    chunks = re.findall(r"[\(\[]([^\)\]]*)[\)\]]", t)
    parts = re.split(r"\s+[-–—|/]\s+", re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", t).strip())
    if len(parts) > 1 and re.search(VARIANT.pattern + r"(?:\s+(?:up|version|ver\.?|mix))?\W*$", parts[-1], re.I):
        chunks.append(parts[-1])
    return {m.lower() for c in chunks for m in VARIANT.findall(c)}


def _record_fits(r, marks):
    """A cover takes nothing from a record that is not itself a cover or remix; another variant (slowed, remix, ...)
    takes synced lyrics only from a record of a variant too, because the original's timing does not fit it."""
    if not marks:
        return "any"
    if variant_marks(str(r.get("trackName") or "") + " " + str(r.get("albumName") or "")):
        return "any"
    return "none" if "cover" in marks else "plain"


def primary_artist(artist):
    return ARTIST_SPLIT.split(artist)[0].strip() if artist else ""


def search_track(tag_title, tag_artist):
    t = clean_text(tag_title)
    tag_artist = unicodedata.normalize("NFKC", tag_artist or "")
    artist, sure = "", False   # sure: the artist name is certain (14 Dec 2026: was "trusted", which code scanning read as a secret)
    m = re.match(r"^(.+?)\s+[-–—]\s+(.+)$", t)
    if m:
        artist, t, sure = m.group(1).strip(), m.group(2).strip(), True
    elif re.search(r"(?i)\s-\sTopic$", tag_artist):
        artist, sure = re.sub(r"(?i)\s-\sTopic$", "", tag_artist).strip(), True
    elif tag_artist:
        artist = tag_artist.strip()
    return {"title": t, "artist": artist, "primary": primary_artist(artist), "trusted": sure,
            "marks": variant_marks(tag_title)}


def plain_from_synced(synced):
    out = []
    for line in synced.splitlines():
        x = re.sub(r"^\s*(?:\[\d+:\d+(?:[.:]\d+)?\]\s*)+", "", line)
        x = re.sub(r"<\d+:\d+(?:[.:]\d+)?>", "", x)
        out.append(x.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


# ---------------------------------------------------------------------------------------------------- tags
def track_meta(path):
    """(title, artist, duration in s) from the tags; the file name (minus a [video id]) when there is no title."""
    title = artist = ""
    dur = 0.0
    try:
        import mutagen
        f = mutagen.File(str(path), easy=True)
        if f is not None:
            title = ((f.get("title") or [""])[0] or "").strip()
            artist = ((f.get("artist") or [""])[0] or "").strip()
            if getattr(f, "info", None) and getattr(f.info, "length", None):
                dur = float(f.info.length)
    except Exception:
        pass
    if not title:
        title = re.sub(r"\s*\[[\w-]{11}\]\s*$", "", Path(path).stem)
    return title, artist, dur


# ---------------------------------------------------------------------------------------------------- LRCLIB
def lrclib(run, query):
    """A list of results, [] for none, or None after network trouble (two failures in a row)."""
    for i in range(1, 5):
        wait = run.last_request + run.a.delay_ms / 1000.0 - time.time()
        if wait > 0:
            time.sleep(wait)
        run.last_request = time.time()
        try:
            req = urllib.request.Request(API + query, headers={"User-Agent": sonokeys.user_agent("lyrics")})
            with urllib.request.urlopen(req, timeout=20) as r:
                text = r.read().decode("utf-8", "replace")
            if not text.strip():
                return []
            data = json.loads(text)
            if data is None:
                return []
            return data if isinstance(data, list) else [data]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            run.last_http = "HTTP %d" % e.code
            if e.code == 429:
                time.sleep(15 * i)
                if i >= 2:
                    return None
                continue
            time.sleep(2 * i)
            if e.code >= 500 and i >= 2:                       # a repeating server error is LRCLIB's problem
                return None
        except Exception as e:
            run.last_http = "error: " + str(e)[:60]
            time.sleep(2 * i)
            if i >= 2:
                return None
    return None


def q_exact(title, artist):
    return urllib.parse.urlencode({"track_name": title, "artist_name": artist}, quote_via=urllib.parse.quote)


def q_free(text):
    return urllib.parse.urlencode({"q": text}, quote_via=urllib.parse.quote)


def _agrees(r, title_key, artist_key, min_title=1):
    rt, ra = norm_key(str(r.get("trackName") or "")), norm_key(str(r.get("artistName") or ""))
    if len(rt) < min_title or len(ra) < 2:
        return False
    if not (title_key in rt or rt in title_key):
        return False
    return artist_key in ra or ra in artist_key


def find_lyrics(run, track, duration):
    title_key, artist_key = norm_key(track["title"]), norm_key(track["primary"])
    known = duration > 0
    if not artist_key or (not track["trusted"] and not known) or len(title_key) < 2:
        return {"status": "skip"}
    queries = [q_exact(track["title"], track["primary"]), q_free(track["primary"] + " " + track["title"]), q_free(track["title"])]
    marks = track.get("marks") or set()
    best_plain = None
    best_synced, best_diff = None, float("inf")      # the closest length over ALL searches, not the first one that fits
    for q in queries:
        results = lrclib(run, q)
        if results is None:
            return {"status": "error"}
        for r in results:
            if not isinstance(r, dict) or r.get("instrumental"):
                continue
            if not _agrees(r, title_key, artist_key):
                continue
            fits = _record_fits(r, marks)
            if fits == "none":
                continue
            diff, dur_ok = 0.0, True
            if known:
                if r.get("duration") is None:
                    dur_ok = False
                else:
                    diff = abs(float(r["duration"]) - duration)
                    dur_ok = diff <= run.a.tolerance
            if r.get("syncedLyrics") and fits == "any" and dur_ok and diff < best_diff:
                best_synced, best_diff = r["syncedLyrics"], diff
            if not best_plain and r.get("plainLyrics") and (track["trusted"] or dur_ok):
                best_plain = r["plainLyrics"]
        if best_synced and best_diff <= CLOSE_ENOUGH:
            break                                     # an (almost) exact length: no need for more requests
    if best_synced:
        return {"status": "synced", "text": best_synced}
    if best_plain:
        return {"status": "plain", "text": best_plain}
    return {"status": "miss"}


# ---------------------------------------------------------------------------------------------------- model-guess fallback
class Guesses:
    """Newest genre-tagger answer per song id, parsed only for songs we look at."""

    def __init__(self):
        self.lines, self.parsed = None, {}

    def _load(self):
        self.lines, newest = {}, {}
        try:
            with open(AI_VERDICT_FILE, encoding="utf-8") as f:
                for line in f:
                    m = re.match(r'^\{"id":\s*"([^"]+)".*"ts":\s*(\d+)', line)
                    if not m:
                        continue
                    sid, ts = m.group(1), float(m.group(2))
                    if sid not in newest or ts >= newest[sid]:
                        newest[sid], self.lines[sid] = ts, line
        except OSError:
            pass

    def get(self, sid, min_conf):
        if self.lines is None:
            self._load()
        if sid not in self.lines:
            return None
        if sid not in self.parsed:
            try:
                self.parsed[sid] = json.loads(self.lines[sid]).get("llm")
            except Exception:
                self.parsed[sid] = None
        g = self.parsed[sid]
        if not isinstance(g, dict) or g.get("recognised") is not True:
            return None
        try:
            conf = float(g.get("confidence") or 0)
        except (TypeError, ValueError):
            conf = 0.0
        if conf < min_conf:
            return None
        artist, title = str(g.get("artist") or ""), str(g.get("title") or "")
        for s in (artist, title):
            if not s.strip() or re.search(r"(?i)recognis|placeholder", s) or PLACEHOLDER.match(s.strip()):
                return None
        artist = unicodedata.normalize("NFKC", artist).strip()
        clean_title = clean_text(title)
        primary = primary_artist(artist)
        ak, tk = norm_key(primary), norm_key(clean_title)
        if len(ak) < 2 or len(tk) < 3:
            return None
        return {"title": clean_title, "artist": artist, "primary": primary, "confidence": conf, "key": ak + "|" + tk}


def find_lyrics_ai(run, guess, duration, marks=None):
    title_key, artist_key = norm_key(guess["title"]), norm_key(guess["primary"])
    if len(title_key) < 3 or len(artist_key) < 2:
        return {"status": "skip"}
    known = duration > 0
    best_synced, best_sdiff = None, float("inf")
    plain = plain_rec = None
    plain_diff = float("inf")
    for q in (q_exact(guess["title"], guess["primary"]), q_free(guess["primary"] + " " + guess["title"])):
        results = lrclib(run, q)
        if results is None:
            return {"status": "error"}
        for r in results:
            if not isinstance(r, dict) or r.get("instrumental") or not _agrees(r, title_key, artist_key, min_title=3):
                continue
            fits = _record_fits(r, marks)
            if fits == "none":
                continue
            diff = None
            if known and r.get("duration") and float(r["duration"]) > 0:
                ratio = float(r["duration"]) / duration
                if ratio < 0.5 or ratio > 2.0:                 # a different recording
                    continue
                diff = abs(float(r["duration"]) - duration)
            if r.get("syncedLyrics") and fits == "any" and diff is not None and diff <= run.a.tolerance and diff < best_sdiff:
                best_synced, best_sdiff = r, diff
            txt = r.get("plainLyrics") or (plain_from_synced(r["syncedLyrics"]) if r.get("syncedLyrics") else None)
            if txt and txt.strip():
                d = diff if diff is not None else 1e6
                if plain is None or d < plain_diff:
                    plain, plain_rec, plain_diff = txt, r, d
        if best_synced:
            break
    if best_synced:
        return {"status": "synced", "text": best_synced["syncedLyrics"], "match": best_synced, "diff": best_sdiff}
    if plain:
        return {"status": "plain", "text": plain, "match": plain_rec, "diff": plain_diff if plain_diff < 1e6 else None}
    return {"status": "miss"}


def _append(path, line):
    with open(path, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def make_room(f):
    """Set aside our own unchanged transcriptions of song f (lyrics-transcribe.py) so real lyrics take their place."""
    led = lyrics_marks.Ledger(TRANSCRIBED_LEDGER)
    for side in lyrics_marks.sidecars(f):
        lyrics_marks.set_aside(side, led, TRANSCRIBED_REPLACED, "replaced by lyrics-sync")


def save_text(path, text):
    make_room(path)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text.replace("\r\n", "\n"))


def ai_fallback(run, f, guess, duration, label, ai_tried, marks=None):
    res = find_lyrics_ai(run, guess, duration, marks)
    if res["status"] == "error":
        run.log(label + " -> network error (" + run.last_http + ")")
        add_neterr(run, f)
        return "error"
    stamp = datetime.now().astimezone().isoformat()
    if res["status"] in ("synced", "plain"):
        ext = ".lrc" if res["status"] == "synced" else ".txt"
        dest = f.with_suffix(ext)
        m_artist, m_title = str(res["match"].get("artistName") or ""), str(res["match"].get("trackName") or "")
        diff_text = "%.1fs" % res["diff"] if res.get("diff") is not None else "n/a"
        what = '%s <- LRCLIB "%s - %s" (length diff %s)' % (ext, m_artist, m_title, diff_text)
        if run.a.ai_preview:
            print(label + " -> WOULD SAVE " + what)
            return res["status"]
        if dest.exists() and not lyrics_marks.is_ours(dest, lyrics_marks.Ledger(TRANSCRIBED_LEDGER)):
            run.log(label + " -> lyrics file appeared meanwhile, left alone")
            return "miss"
        save_text(dest, res["text"])
        if not AI_AUDIT_FILE.exists():
            _append(AI_AUDIT_FILE, "time\tfile\tai_artist\tai_title\tlrclib_artist\tlrclib_title\tsaved\tlength_diff")
        _append(AI_AUDIT_FILE, "\t".join([stamp, f.name, guess["artist"], guess["title"], m_artist, m_title, ext, diff_text]))
        _append(AI_TRIED_FILE, "\t".join([stamp, f.name, guess["key"]]))
        ai_tried[f.name] = guess["key"]
        run.log(label + " -> AI match, saved " + what)
        return res["status"]
    if run.a.ai_preview:
        print(label + " -> no AI match")
        return "miss"
    _append(AI_TRIED_FILE, "\t".join([stamp, f.name, guess["key"]]))
    ai_tried[f.name] = guess["key"]
    run.log(label + " -> no AI match")
    return "miss"


# ---------------------------------------------------------------------------------------------------- state files
def _parse_time(s):
    try:
        d = datetime.fromisoformat(s.strip())
    except ValueError:
        return None
    return d.replace(tzinfo=None) if d.tzinfo is None else d.astimezone().replace(tzinfo=None)


def read_stamped(path):
    """[(time, rest)] from a "<iso time>\t<rest>" file; unreadable lines are dropped."""
    out = []
    try:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                parts = line.rstrip("\r\n").split("\t", 1)
                if len(parts) == 2:
                    d = _parse_time(parts[0])
                    if d:
                        out.append((d, parts[1], line.rstrip("\r\n")))
    except OSError:
        pass
    return out


def add_neterr(run, f):
    if not run.quiet:
        try:
            _append(NETERR_FILE, datetime.now().astimezone().isoformat() + "\t" + f.name)
        except OSError:
            pass


def lock_live(max_hours=3):
    """A lock only counts while the process that wrote it is still running (and is younger than max_hours)."""
    try:
        st = LOCK_FILE.stat()
    except OSError:
        return False
    if time.time() - st.st_mtime >= max_hours * 3600:
        return False
    try:
        pid = int(LOCK_FILE.read_text(encoding="utf-8", errors="replace").strip())
    except (OSError, ValueError):
        return True                                            # unreadable lock: fall back to the age rule
    try:
        import psutil
        if not psutil.pid_exists(pid):
            return False
        return psutil.Process(pid).create_time() <= st.st_mtime + 5   # a newer process is a recycled PID
    except ImportError:
        return True
    except Exception:
        return False


def quarantined(qdir):
    out = set()
    try:
        for q in Path(qdir).iterdir():
            if q.is_file() and q.suffix.lower() in SIDECAR_EXTS:
                out.add(q.name.split(".")[0])                  # <video id>[.anything].txt; a video id has no dots
    except OSError:
        pass
    return out


def has_sidecar(f, ledger=None):
    """True when the song already has lyrics. Our own unchanged transcriptions do not count: real lyrics replace them."""
    if ledger is None:
        return any(f.with_suffix(e).exists() for e in SIDECAR_EXTS)
    return lyrics_marks.has_real_lyrics(f, ledger)


# ---------------------------------------------------------------------------------------------------- main
def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    p.add_argument("--music-dir", default=str(sonopaths.LIB))
    p.add_argument("--limit", "-Limit", type=int, default=0, help="songs to try this run (0 = all)")
    p.add_argument("--retry-days", type=int, default=30)
    p.add_argument("--tolerance", type=float, default=2.0,
                   help="seconds a synced result's length may differ from ours (more = lyrics may run early or late)")
    p.add_argument("--delay-ms", type=int, default=700)
    p.add_argument("--no-ai", action="store_true", help="skip the model-guess fallback")
    p.add_argument("--ai-limit", type=int, default=10)
    p.add_argument("--ai-min-confidence", type=float, default=70)
    p.add_argument("--ai-preview", action="store_true", help="show what the model-guess pass would save, write nothing")
    p.add_argument("--quarantine-dir", default=str(Path(sonopaths.MUSIC) / "lyrics-quarantine"))
    p.add_argument("--budget", type=int, default=100, help="stop after this many seconds")
    p.add_argument("--neterr-cooldown", type=int, default=60, help="minutes a song waits after a network error")
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args(argv)


def main(argv=None):
    a = parse_args(argv)
    run = Run(a)
    music = Path(a.music_dir)
    if not music.is_dir():
        print("lyrics-sync: music folder not found: %s" % music)
        return 0
    if not run.quiet:
        try:
            if LOG_FILE.exists() and LOG_FILE.stat().st_size > 1024 * 1024:
                os.replace(LOG_FILE, HERE / "lyrics-sync.old.log")
        except OSError:
            pass
    if not a.dry_run:
        if lock_live():
            print("Another run is in progress, exiting.")
            return 0
        LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    try:
        return _main(run, music)
    finally:
        if not a.dry_run:
            try:
                LOCK_FILE.unlink()
            except OSError:
                pass


def _main(run, music):
    a = run.a
    now = datetime.now()
    misses = {rest: d for d, rest, _ in read_stamped(MISS_FILE)}
    ai_tried = {}
    for _, rest, _ in read_stamped(AI_TRIED_FILE):
        parts = rest.split("\t", 1)
        if len(parts) == 2:
            ai_tried[parts[0]] = parts[1]
    neterr_recent, keep = set(), []
    entries = read_stamped(NETERR_FILE)
    for d, name, line in entries:
        age = (now - d).total_seconds() / 60
        if age < 360:
            keep.append(line)
        if age < a.neterr_cooldown:
            neterr_recent.add(name)
    if not run.quiet and len(keep) < len(entries):
        try:
            NETERR_FILE.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
        except OSError:
            pass

    q = quarantined(a.quarantine_dir)
    ledger = lyrics_marks.Ledger(TRANSCRIBED_LEDGER)
    paused, todo, cooling = [], [], 0
    for dp, _, fs in os.walk(music):
        for name in sorted(fs):
            f = Path(dp) / name
            if f.suffix.lower() not in AUDIO_EXTS or f.stem in q or has_sidecar(f, ledger):
                continue
            if name in misses and now - misses[name] < timedelta(days=a.retry_days):
                paused.append(f)
                continue
            if name in neterr_recent:
                cooling += 1
                continue
            todo.append(f)
    total = len(todo)
    if a.limit > 0:
        todo = todo[:a.limit]
    if a.ai_preview:
        todo = []
    if todo or a.dry_run:
        run.log("%d songs need lyrics; processing %d%s" % (total, len(todo), " (dry run)" if a.dry_run else ""))
    if cooling and not a.dry_run:
        run.log("%d song(s) waiting out a network-error cooldown of %d min." % (cooling, a.neterr_cooldown))

    guesses = Guesses()
    n = {"synced": 0, "plain": 0, "miss": 0, "ai-synced": 0, "ai-plain": 0, "ai-miss": 0}
    net_row = net_total = i = ai_n = 0
    stopped = False
    for f in todo:
        if not a.dry_run and run.over_budget():
            run.log("Time budget of %d s reached after %d of %d songs; the rest wait for the next run." % (a.budget, i, len(todo)))
            stopped = True
            break
        i += 1
        title, artist, dur = track_meta(f)
        t = search_track(title, artist)
        label = '[%d/%d] artist="%s" title="%s" dur=%.0fs trusted=%s' % (i, len(todo), t["primary"], t["title"], dur, "True" if t["trusted"] else "False")
        if a.dry_run:
            print(label)
            continue
        res = find_lyrics(run, t, dur)
        if res["status"] == "error":
            net_row += 1
            net_total += 1
            run.log(label + " -> network error (" + run.last_http + ")")
            add_neterr(run, f)
            if net_row >= 3:
                run.log("Three network errors in a row, stopping. Re-run later.")
                break
            if net_total >= 4:
                run.log("Four network errors this run, stopping. Re-run later.")
                break
            continue
        net_row = 0
        if not a.no_ai and res["status"] in ("skip", "miss"):       # retry once with the model's guess
            g = guesses.get(f.stem, a.ai_min_confidence)
            if g:
                ai = ai_fallback(run, f, g, dur, '%s [AI guess: "%s" - "%s"]' % (label, g["primary"], g["title"]), ai_tried,
                                 t["marks"])
                if ai in ("synced", "plain"):
                    n["ai-" + ai] += 1
                    continue
        stamp = datetime.now().astimezone().isoformat()
        if res["status"] == "synced":
            save_text(f.with_suffix(".lrc"), res["text"])
            n["synced"] += 1
            run.log(label + " -> synced (.lrc)")
        elif res["status"] == "plain":
            save_text(f.with_suffix(".txt"), res["text"])
            n["plain"] += 1
            run.log(label + " -> plain (.txt)")
        elif res["status"] == "skip":
            _append(MISS_FILE, stamp + "\t" + f.name)            # remembered like a miss so it does not use up --limit every run
            run.log(label + " -> skipped (not enough tag info)")
        else:
            n["miss"] += 1
            _append(MISS_FILE, stamp + "\t" + f.name)
            run.log(label + " -> no match")

    # Second pass: songs earlier runs gave up on (in the miss pause) get one lookup with the model's guess.
    if not a.no_ai and not a.dry_run and net_row < 3 and net_total < 4 and not stopped and paused:
        pending, n_guess, n_untried = [], 0, 0
        pool = random.sample(paused, len(paused)) if a.ai_preview else paused
        for f in pool:
            if not a.ai_preview and len(pending) >= a.ai_limit:
                break
            g = guesses.get(f.stem, a.ai_min_confidence)
            if not g:
                continue
            n_guess += 1
            if ai_tried.get(f.name) == g["key"]:
                continue
            n_untried += 1
            if len(pending) < a.ai_limit:
                pending.append(f)
        if a.ai_preview:
            print("%d songs in the miss pause; %d have a usable AI guess; %d not yet tried with that guess" % (len(paused), n_guess, n_untried))
        for f in pending:
            if run.over_budget():
                run.log("Time budget of %d s reached in the model-guess pass; the rest wait for the next run." % a.budget)
                break
            ai_n += 1
            title, _, dur = track_meta(f)
            g = guesses.get(f.stem, a.ai_min_confidence)
            label = '[AI %d/%d] tag="%s" ai-artist="%s" ai-title="%s" dur=%.0fs' % (ai_n, len(pending), title, g["primary"], g["title"], dur)
            ai = ai_fallback(run, f, g, dur, label, ai_tried, variant_marks(title))
            if ai == "error":
                net_row += 1
                net_total += 1
                if net_row >= 3:
                    run.log("Three network errors in a row, stopping. Re-run later.")
                    break
                if net_total >= 4:
                    run.log("Four network errors this run, stopping. Re-run later.")
                    break
                continue
            net_row = 0
            n["ai-" + (ai if ai in ("synced", "plain") else "miss")] += 1
    if not a.dry_run and (todo or ai_n):
        run.log("Done. synced=%(synced)d plain=%(plain)d no-match=%(miss)d ai-synced=%(ai-synced)d ai-plain=%(ai-plain)d "
                "ai-no-match=%(ai-miss)d" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
