r"""sonomill/lyrics/second.py, was lyrics-second.py - a second lyrics source behind LRCLIB (20 Nov 2026, report issue 1, backlog lyrics-source).

LRCLIB (lyrics-sync.py) finds lyrics for about 60% of the library. This looks up the songs that still have NO sidecar
(.lrc/.txt/...) on lyrics.ovh, a free public lyrics API (plain text, by artist and title), and saves plain .txt next to the
song, which Navidrome already serves (ND_LYRICSPRIORITY includes .txt). Plain text suits this library: slowed and sped-up
versions keep the same words, while synced timestamps would drift.
Writes ONLY <song>.txt sidecars and its own state file lyrics-second.tsv (C:\navidrome). Never touches an MP3 or its tags.
Never overwrites an existing sidecar. Sends only artist and title text.
Lookups, in order, stopping at the first hit: (tag artist, cleaned title), (left, right) of an "Artist - Title" title,
(the first credited artist alone). Cleaning removes brackets, "official video / lyrics / audio", tempo and effect words
(slowed, sped up, reverb, nightcore, 8d, bass boosted) and "feat. ..." tails. Mashups ("A x B", "×") are skipped: two songs.
A hit must be at least 80 characters and not just "instrumental". Misses are retried after 30 days.
Tuned 25 Nov 2026 (top-20 item 12): first copies plain text from another version of the same song that has lyrics (songid
family); then asks LRCLIB's search with the cleaned title, and lyrics.ovh for the best candidate only; songs LRCLIB marks
instrumental are never asked again; instrumental genres and video audio (phonk, montagem, hardstyle, OST...) are skipped.
Measured on 48 songs (dry run): about 1 in 30 lookups finds words; the rest of this library mostly has none to find.
  python -m sonomill.lyrics.second --limit 50 --dry-run    look up 50, print what would be saved, write nothing
  python -m sonomill.lyrics.second --limit 50              look up and save
  python -m sonomill.lyrics.second --budget 240            stop after 240 s (for the nightly digest)
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

import sonomill.lyrics  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths   # 27 Nov 2026 (REL-01)
from sonomill.core import sonokeys    # 2 Dec 2026: LRCLIB and lyrics.ovh get this install's own contact in the User-Agent
from sonomill.lyrics import marks as lyrics_marks  # 9 Dec 2026 (roadmap 16): our own transcriptions give way to real lyrics and are never copied on


def _ua():
    return sonokeys.user_agent("lyrics")


HERE = sonopaths.NAV
STATE = HERE / "lyrics-second.tsv"
LIB = str(sonopaths.LIB)
SIDE = (".lrc", ".elrc", ".ttml", ".srt", ".yaml", ".yml", ".txt")
RETRY_DAYS = 30
TRANSCRIBED_LEDGER = HERE / lyrics_marks.LEDGER_NAME
TRANSCRIBED_REPLACED = Path(sonopaths.AI) / "lyrics-transcribe" / "replaced"
NOISE = re.compile(r"\b(official( music)?( video| audio| visuali[sz]er| lyric video)?|music video|lyric video|lyrics?|audio|video|"
                   r"visuali[sz]er|hd|hq|4k|mv|amv|explicit|clean|remaster(ed)?|"
                   r"(ultra |super )?slowed|sped ?up|speed ?up|nightcore|daycore|reverb(ed)?|bass ?boost(ed)?|8d( audio)?|"
                   r"tiktok( version)?|best part|loop(ed)?)\b", re.I)


NO_WORDS = re.compile(r"\b(phonk|montagem|hardstyle|jumpstyle|hardtekk|hard ?tekk|ost|soundtrack|ambien[ct]e|ambiance|"
                      r"\d+ ?hours?|character demo|instrumental|beat|type beat|bgm)\b", re.I)


def clean(t):
    t = unicodedata.normalize("NFKC", t or "")
    t = re.sub(r"[\(\[\{【「][^\)\]\}】」]*[\)\]\}】」]", " ", t)
    t = re.split(r"\s(?:feat\.?|ft\.?|featuring|prod\.?)\s", t, flags=re.I)[0]
    t = NOISE.sub(" ", t)
    t = re.sub(r"[|/•+]+", " ", t)
    return re.sub(r"\s+", " ", t).strip(" -_.,")


def first_artist(a):
    return re.split(r"\s*[•,&]\s*|\s+x\s+|\s+feat\.?\s+|\s+ft\.?\s+", unicodedata.normalize("NFKC", a or ""), flags=re.I)[0].strip()


def candidates(title, artist):
    raw = unicodedata.normalize("NFKC", title or "")
    song_part = raw.split(" - ", 1)[1] if " - " in raw else raw     # "A x B - Song" is a collaboration, not a mashup
    if re.search(r"\s(x|×)\s", clean(song_part), re.I) or "×" in song_part:
        return []
    # 25 Nov 2026 (top-20 item 12): most misses were instrumental genres and video audio that no lyrics site holds (phonk,
    # montagem, hardstyle remixes, OSTs, hour-long ambience, character demos). They are skipped (asked again after RETRY_DAYS),
    # so the nightly time budget goes to songs that can have words.
    if NO_WORDS.search(raw):
        return []
    out = []
    a = first_artist(artist)
    if " - " in raw:
        left, right = raw.split(" - ", 1)
        l, r = clean(left), clean(right)
        if l and r:
            out += [(first_artist(l), r), (a, r)]
    t = clean(raw)
    if a and t:
        out.append((a, t))
    seen, uniq = set(), []
    for x in out:
        k = (x[0].lower(), x[1].lower())
        if x[0] and x[1] and k not in seen and len(x[1]) >= 2:
            seen.add(k)
            uniq.append(x)
    return uniq[:3]


def lookup(artist, title, clock):
    time.sleep(max(0, clock["last"] + 1.0 - time.time()))
    clock["last"] = time.time()
    url = "https://api.lyrics.ovh/v1/%s/%s" % (urllib.parse.quote(artist, safe=""), urllib.parse.quote(title, safe=""))
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": _ua()}), timeout=20) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        return None if e.code == 404 else "error"
    except Exception:
        return "error"
    text = (d.get("lyrics") or "").replace("\r\n", "\n").strip()
    text = re.sub(r"^Paroles de la chanson .*?\n", "", text)          # lyrics.ovh sometimes prefixes a French header line
    if len(text) < 80 or text.lower().strip(" .") in ("instrumental", "[instrumental]"):
        return None
    return text


def _fold(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


def lrclib_search(artist, title, clock):
    """25 Nov 2026 (top-20 item 12): LRCLIB's search, with the CLEANED title (lyrics-sync.py asks LRCLIB with the raw tags, so
    "Song (slowed + reverb)" never matched). A hit needs the same folded title and the artist inside the result's artist.
    -> lyrics text | "instrumental" | None | "error"."""
    time.sleep(max(0, clock["last"] + 1.0 - time.time()))
    clock["last"] = time.time()
    url = "https://lrclib.net/api/search?" + urllib.parse.urlencode({"track_name": title, "artist_name": artist})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": _ua()}),
                                    timeout=20) as r:
            rows = json.load(r)
    except urllib.error.HTTPError as e:
        return None if e.code == 404 else "error"
    except Exception:
        return "error"
    ft, fa = _fold(title), _fold(artist)
    instrumental = False
    for d in rows if isinstance(rows, list) else []:
        if _fold(d.get("trackName")) != ft or not fa or fa not in _fold(d.get("artistName")):
            continue
        if d.get("instrumental"):
            instrumental = True
            continue
        text = (d.get("plainLyrics") or "").replace("\r\n", "\n").strip()
        if len(text) >= 80:
            return text
    return "instrumental" if instrumental else None


LRC_TIME = re.compile(r"^\s*(\[\d{1,2}:\d{2}(?:[.:]\d{1,3})?\])+\s*", re.M)
LRC_TAG = re.compile(r"^\s*\[(ar|ti|al|by|offset|length|re|ve|au|#):[^\]]*\]\s*$", re.I | re.M)


def sibling_lyrics(stem, fam, sidecars):
    """25 Nov 2026 (top-20 item 12): plain text from another version of the same song (songid family: slowed, sped up, remix...)
    that already has a .lrc or .txt. Slowed versions keep the words, so no lookup is needed. -> (text, source stem) or (None, None)."""
    for other in (fam.get(stem) or (None, 0, []))[2]:
        if other == stem or other not in sidecars:
            continue
        try:
            raw = Path(sidecars[other]).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text = LRC_TAG.sub("", LRC_TIME.sub("", raw)).strip()
        text = re.sub(r"\n{3,}", "\n\n", text)
        if len(text) >= 80:
            return text, other
    return None, None


def scan(lib, ledger):
    """-> (todo [(stem, mp3 path)], sidecars {stem: path of a .lrc/.txt with REAL lyrics}).
    A song whose only lyrics are our unchanged transcription is todo (real words may be found now), and that transcription is
    never a source for other versions of the song (9 Dec 2026, roadmap 16)."""
    todo, sidecars = [], {}
    for root, _d, fs in os.walk(lib):
        names = set(fs)
        for f in fs:
            if f.lower().endswith((".lrc", ".txt")) and not lyrics_marks.is_ours(os.path.join(root, f), ledger):
                sidecars.setdefault(f[:-4], os.path.join(root, f))
        for f in fs:
            if not f.lower().endswith(".mp3"):
                continue
            stem = f[:-4]
            if any(stem + e in names for e in SIDE) and lyrics_marks.has_real_lyrics(Path(root) / f, ledger):
                continue
            todo.append((stem, os.path.join(root, f)))
    return todo, sidecars


def save_plain(path, text, ledger, keep_dir):
    """<song>.txt with real lyrics; our own unchanged transcription of the song is set aside first."""
    for side in lyrics_marks.sidecars(path):
        lyrics_marks.set_aside(side, ledger, keep_dir, "replaced by lyrics-second")
    Path(str(path)[:-4] + ".txt").write_text(text + "\n", encoding="utf-8")


def load_state():
    st = {}
    if STATE.exists():
        for line in STATE.read_text(encoding="utf-8").splitlines()[1:]:
            p = line.split("\t")
            if len(p) >= 3:
                st[p[0]] = (p[1], float(p[2]))
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--budget", type=float, default=0)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.path.insert(0, str(HERE))
    from sonomill.core import ndread   # 26 Nov 2026 (OPS-08): ndread's shared snapshot instead of an own copy
    con = ndread.connect(row_factory=None)
    try:
        # all-libraries: lyrics lookup metadata by file stem for every library file, owner's and listeners'; feeds no list or score
        meta = {Path(p).stem: (t, ar) for p, t, ar in con.execute("select path, title, artist from media_file where missing = 0")}
    finally:
        con.close()
    state = load_state()
    now = time.time()
    ledger = lyrics_marks.Ledger(TRANSCRIBED_LEDGER)
    todo = []
    found, sidecars = scan(LIB, ledger)
    for stem, path in found:
        prev = state.get(stem)
        # 25 Nov 2026 (top-20 item 12): "miss" rows from before the family copy and LRCLIB search are tried once more;
        # new misses are "miss2" and wait RETRY_DAYS. Instrumentals are not looked up again.
        if prev and prev[0] == "instrumental":
            continue
        if prev and prev[0] in ("miss2", "skip") and now - prev[1] < RETRY_DAYS * 86400:
            continue
        if stem not in meta:
            continue                       # Navidrome hasn't read this song yet: no title to look up by, so the next night does it
        todo.append((stem, path))
    try:
        from sonomill.tags import songid
        fam = songid.family_map()
    except Exception:
        fam = {}
    # Family copies cost no network: do them first, so the time budget goes to lookups.
    todo.sort(key=lambda x: 0 if sibling_lyrics(x[0], fam, sidecars)[0] else 1)
    if a.limit:
        todo = todo[:a.limit]
    clock, t0, got, miss, skip, err = {"last": 0.0}, time.time(), 0, 0, 0, 0
    fam_n, inst, clock2 = 0, 0, {"last": 0.0}
    rows = []
    for stem, path in todo:
        if a.budget and time.time() - t0 > a.budget:
            break
        title, artist = meta.get(stem, ("", ""))
        hit, src = sibling_lyrics(stem, fam, sidecars)
        if hit:
            got += 1
            fam_n += 1
            print("FAM  %-45s <- other version %s (%d chars)" % (title[:45], src, len(hit)))
            if not a.dry_run:
                save_plain(path, hit, ledger, TRANSCRIBED_REPLACED)
            rows.append((stem, "hit", now, "family", src))
            continue
        cands = candidates(title, artist)
        if not cands:
            skip += 1
            rows.append((stem, "skip", now, "", ""))
            continue
        hit, used, failed, instrumental = None, ("", ""), False, False
        for n, (ar, ti) in enumerate(cands):
            # LRCLIB search answers more of this library (dry run 25 Nov); lyrics.ovh only for the best candidate. Each site has
            # its own 1 request/s clock, so one does not wait on the other.
            srcs = [("LRCLIB search", lrclib_search, clock2)] + ([("lyrics.ovh", lookup, clock)] if n == 0 else [])
            for source, fn, clk in srcs:
                res = fn(ar, ti, clk)
                if res == "error":
                    failed = True
                    continue
                if res == "instrumental":
                    instrumental = True
                    continue
                if res:
                    hit, used = res, (ar, ti, source)
                    break
            if hit:
                break
        if hit:
            got += 1
            print("HIT  %-45s <- %s - %s via %s (%d chars)" % (title[:45], used[0][:25], used[1][:30], used[2], len(hit)))
            if not a.dry_run:
                save_plain(path, hit, ledger, TRANSCRIBED_REPLACED)
            rows.append((stem, "hit", now, used[0], used[1]))
        elif instrumental:
            inst += 1                      # LRCLIB marks this song instrumental: nothing to save, never asked again
            rows.append((stem, "instrumental", now, cands[0][0], cands[0][1]))
        elif failed:
            err += 1                       # network or server trouble: not recorded, tried again next run
        else:
            miss += 1
            rows.append((stem, "miss2", now, cands[0][0], cands[0][1]))
    if not a.dry_run:
        for stem, status, t, ar, ti in rows:
            state[stem] = (status, t)
        lines = ["id\tstatus\ttime"] + ["%s\t%s\t%.0f" % (k, v[0], v[1]) for k, v in sorted(state.items())]
        STATE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("lyrics-second: %d looked up; saved %d (%d from another version), not found %d, instrumental %d, mashups skipped %d, "
          "network errors %d%s" % (got + miss + skip + err + inst, got, fam_n, miss, inst, skip, err,
                                   " (dry run, nothing written)" if a.dry_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
