#!/usr/bin/env python3
r"""mix-detect.py - PL-02 dry run: which long tracks are multi-song video mixes, and which are just long songs? (20 Nov 2026)

Written on the laptop clone; run it on the server. READ-ONLY: it reads a dbsnap copy of navidrome.db and, with --audio, runs
ffmpeg's silencedetect on the long files (reading only). It writes nothing but digest\mix-candidates.tsv, digest\mix-candidates.md and,
since 22 Dec 2026, digest\mix-chapters.json (every mix, with its chapters' times and titles, for mixsongs.py and mixid.py: 48i).
No tag, playlist or database is changed. Applying a label is a later step that needs the owner's choice and approval.

Why: the owner's idea 3 (docs/BACKLOG.md PL-02). Tracks of 10 minutes or more are mostly video mixes, and a mix's single audio
vector, skip count and play count describe many songs at once, which skews song-level features (recommend, radio, daily mixes).
On 19 Nov the DB held 12 tracks of 10-20 minutes and 21 of 20 minutes or more, out of 2,372.

22 Dec 2026: every enabled listener's library is read, not only the owner's, so a mix only a listener has is handled the same way.

18 Dec 2026 (roadmap 48i step 1): every track of 6 min or more also has its chapter marks read from its tags (ID3 CHAP
frames, Vorbis CHAPTERnnn comments or MP4 chapters, through sonomill/tags/formats.py; reading only, any format). Two or
more chapters is the strongest mix signal: one file, many songs, each named. The chapters column holds the count.

Classes (first rule that fits wins; the reasons column says which signals fired):
  mix         2 or more chapters in the file's tags;
              or mix words in the title/album (mix, megamix, mixtape, compilation, playlist, nonstop, medley, full album, best of,
              top N, songs, DJ set, live set, ...) on a track of 6 min or more;
              or, with --audio, 3 or more silence gaps of 1.5 s or more inside the track (song boundaries)
  likely_mix  20 min or more with no words and no gap check (a long real song such as a prog epic lands here too)
  loop        one song stretched out: 1 hour / 10 hours / extended loop / "on repeat" words, no mix words
  long_song   10 min or more with no mix or loop signal (prog, live songs, DJ edits): needs the owner's eye, never auto-labelled
  (shorter tracks with mix words are listed as 'short_mix_word' for review only; remix/mashup alone never counts)
The 'remix' family is excluded on purpose: "remix", "remixed", "mixed by" in a 3-minute song is one song.

  python -m sonomill.audio.mix_detect                       DB-only pass (seconds)
  python -m sonomill.audio.mix_detect --audio               also count silence gaps in tracks of 6 min or more (about 1 s per minute of audio)
  python -m sonomill.audio.mix_detect --min-minutes 8       change the long-track threshold (default 10)
"""
import sonomill.audio  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse, csv, json, os, re, sqlite3, subprocess, shutil, sys, tempfile
from datetime import datetime
from pathlib import Path
from sonomill.core.durable import replace_retry  # noqa: E402

try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

HERE = sonomill.audio.app_folder()
NDB = str(_sp.NDB)
LIB = str(_sp.LIB)
OUT_TSV = HERE / "digest" / "mix-candidates.tsv"
OUT_MD = HERE / "digest" / "mix-candidates.md"
OUT_CHAPTERS = HERE / "digest" / "mix-chapters.json"
FFMPEG = shutil.which("ffmpeg") or next(iter(Path(os.environ.get("LOCALAPPDATA", "")).glob(
    "Microsoft/WinGet/Packages/*FFmpeg*/**/bin/ffmpeg.exe")), "ffmpeg")

MIX_WORDS = re.compile(
    r"(?<![a-z])(?:mega\s*mix|mixtape|mix\s*tape|(?<!re)mix(?!ed by)(?:es)?|compilation|playlist|non[\s-]?stop|medley|"
    r"full\s+album|full\s+ep|album\s+mix|best\s+of|greatest\s+hits|top\s+\d+|\d+\s+songs|songs\s+(?:to|for)|dj\s+set|live\s+set|"
    r"set\s+mix|continuous|mashup\s+mix|year\s*mix|\bvol(?:ume)?\.?\s*\d+)(?![a-z])", re.I)
REMIX_ONLY = re.compile(r"\bremix(?:ed|es)?\b|\bmixed\s+by\b", re.I)
LOOP_WORDS = re.compile(
    r"\b\d+\s*(?:hour|hr|hrs|hours)\b|\b(?:one|two|three|ten)\s+hours?\b|\bextended\s+(?:loop|version)\b|\bloop(?:ed)?\b|"
    r"\bon\s+repeat\b|\b\d+\s*min(?:ute)?s?\s+(?:loop|version)\b", re.I)


def db_copy(db):
    from sonomill.core import dbsnap
    tmp = os.path.join(tempfile.mkdtemp(prefix="mix-detect-"), "nd.db")
    dbsnap.snapshot(db, tmp)
    return tmp


def every_song(con):
    """[(id, path, title, artist, album, duration)] of the songs in every enabled user's library, the owner's first. A song that is in
    several libraries is listed once (by songkey, so by the key the lists look songs up with)."""
    from sonomill.core import ndread
    from sonomill.core import songkey
    from sonomill.core import users
    out = {}
    for u in users.all():
        lib, args = ndread.lib_sql("", u["uid"], con)
        for row in con.execute("SELECT id, path, title, artist, album, duration FROM media_file WHERE missing = 0 AND" + lib, args):
            out.setdefault(songkey.of(row[1]), tuple(row))
    return list(out.values())


def library_index(lib):
    """{file stem: path} for every song format Sonomill reads (the first path wins when two share a stem)."""
    from sonomill.tags import formats
    idx = {}
    for p in formats.audio_files(lib):
        idx.setdefault(p.stem, str(p))
    return idx


def find_file(path, lib, index):
    """The song file for a Navidrome path: as stored (absolute, or relative to the library), else by its file stem.
    index is a one-item list holding library_index(lib), built on first need."""
    if path:
        for cand in (path, os.path.join(lib, path)):
            if os.path.isabs(cand) and os.path.isfile(cand):
                return cand
    from sonomill.core import songkey
    if path and songkey.of(path).startswith("f-"):        # a brought-along file: its name alone can be another song's
        return None
    if index[0] is None:
        index[0] = library_index(lib)
    return index[0].get(os.path.splitext(os.path.basename(path or ""))[0])


def rel_path(path, lib):
    try:
        return Path(path).resolve().relative_to(Path(lib).resolve()).as_posix()
    except (TypeError, ValueError, OSError):
        return ""


def chapter_marks(path):
    """The file's chapter marks, [(start seconds, title)] ([] when none or unreadable)."""
    from sonomill.tags import formats
    return formats.chapters(path) if path else []


def write_chapters(marks):
    """digest/mix-chapters.json: {"items": {song key: {title, artist, seconds, path, chapters: [[start, title], ...]}}}.
    Every file with chapters, and every other mix with none ([]). path is relative to the library ("" when the file wasn't found)."""
    OUT_CHAPTERS.parent.mkdir(exist_ok=True)
    tmp = OUT_CHAPTERS.with_name(OUT_CHAPTERS.name + ".tmp")
    tmp.write_text(json.dumps({"built": datetime.now().isoformat(timespec="seconds"), "items": marks}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    replace_retry(tmp, OUT_CHAPTERS)


def silence_gaps(path, min_gap=1.5, noise_db=-45):
    """Silences of min_gap seconds or more strictly inside the track (the first and last 5 s are ignored). None if ffmpeg fails."""
    try:
        p = subprocess.run([str(FFMPEG), "-hide_banner", "-nostats", "-i", path, "-vn", "-af",
                            "silencedetect=noise=%ddB:d=%s" % (noise_db, min_gap), "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return None
    starts = [float(m) for m in re.findall(r"silence_start:\s*([\d.]+)", p.stderr)]
    dur = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", p.stderr)
    total = int(dur.group(1)) * 3600 + int(dur.group(2)) * 60 + float(dur.group(3)) if dur else None
    return [s for s in starts if s > 5 and (total is None or s < total - 5)]


def classify(title, album, minutes, gaps, min_minutes, chapters=0):
    text = " ".join(x for x in (title, album) if x)
    clean = REMIX_ONLY.sub(" ", text)
    mixw = sorted({m.group(0).strip().lower() for m in MIX_WORDS.finditer(clean)})
    loopw = sorted({m.group(0).strip().lower() for m in LOOP_WORDS.finditer(text)})
    why = []
    if chapters >= 2: why.append("%d chapters" % chapters)
    if mixw: why.append("mix words: " + ", ".join(mixw))
    if loopw: why.append("loop words: " + ", ".join(loopw))
    if gaps is not None and minutes >= 6: why.append("%d silence gaps" % len(gaps))
    many_gaps = gaps is not None and len(gaps) >= 3
    if chapters >= 2: return "mix", why
    if mixw and minutes >= 6: return "mix", why
    if many_gaps and not loopw: return "mix", why
    if loopw and not mixw and minutes >= 6: return "loop", why
    if minutes >= 20 and not loopw: return "likely_mix", why + ["20 min or more, no words: check by ear"]
    if minutes >= min_minutes: return "long_song", why or ["long, no other signal"]
    if mixw: return "short_mix_word", why
    return None, why


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=NDB)
    ap.add_argument("--lib", default=LIB)
    ap.add_argument("--audio", action="store_true", help="count silence gaps with ffmpeg in tracks of 6 min or more")
    ap.add_argument("--min-minutes", type=float, default=10)
    a = ap.parse_args(argv)

    tmp = db_copy(a.db)
    con = sqlite3.connect(Path(tmp).resolve().as_uri() + "?mode=ro", uri=True)
    rows = every_song(con)
    con.close()
    try: os.unlink(tmp); os.rmdir(os.path.dirname(tmp))
    except OSError: pass

    from sonomill.core import songkey
    index = [None]
    found, marks = [], {}
    chaptered = 0
    for mid, path, title, artist, album, dur in rows:
        minutes = (dur or 0) / 60.0
        gaps = None
        chapters = 0
        if minutes >= 6:
            f = find_file(path, a.lib, index)
            found_marks = chapter_marks(f)
            chapters = len(found_marks)
            chaptered += chapters >= 2
            if a.audio and f and chapters < 2: gaps = silence_gaps(f)
        cls, why = classify(title or "", album or "", minutes, gaps, a.min_minutes, chapters)
        if cls == "mix" and minutes >= 6:
            marks[songkey.of(path)] = {"title": title or "", "artist": artist or "", "seconds": round(dur or 0, 1), "path": rel_path(f, a.lib),
                                       "chapters": [[round(s, 1), t] for s, t in found_marks] if chapters >= 2 else []}
        if cls:
            found.append({"class": cls, "minutes": round(minutes, 1), "artist": artist or "", "title": title or "",
                          "album": album or "", "gaps": "" if gaps is None else len(gaps), "chapters": chapters,
                          "reasons": "; ".join(why), "id": mid})
    order = {"mix": 0, "likely_mix": 1, "loop": 2, "long_song": 3, "short_mix_word": 4}
    found.sort(key=lambda r: (order[r["class"]], -r["minutes"]))

    OUT_TSV.parent.mkdir(exist_ok=True)
    with open(OUT_TSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["class", "minutes", "artist", "title", "album", "gaps", "chapters", "reasons", "id"], delimiter="\t")
        w.writeheader(); w.writerows(found)
    counts = {k: sum(1 for r in found if r["class"] == k) for k in order}
    long_total = sum(1 for _, _, _, _, _, d in rows if (d or 0) >= a.min_minutes * 60)
    lines = ["# Mix candidates (dry run), %s" % datetime.now().strftime("%Y-%m-%d %H:%M"), "",
             "Songs in the libraries: %d; %d min or longer: %d. Audio gap check: %s. Files with 2 or more chapters: %d." % (
                 len(rows), a.min_minutes, long_total, "on" if a.audio else "off", chaptered),
             "Classes: " + ", ".join("%s %d" % kv for kv in counts.items()) + ".", "",
             "Nothing was written to any tag, playlist or database. Review the list; the owner then picks how mixes are served",
             "(docs/BACKLOG.md PL-02: Genre `Mix`, Album `Mixes`, a `Mixes` playlist, or kept out of Daily mixes and Radio).", ""]
    for k in order:
        part = [r for r in found if r["class"] == k]
        if not part: continue
        lines += ["## %s (%d)" % (k, len(part)), "", "| min | artist | title | why |", "|---:|---|---|---|"]
        for r in part[:60]:
            lines.append("| %s | %s | %s | %s |" % (r["minutes"], r["artist"][:30].replace("|", "/"), r["title"][:70].replace("|", "/"), r["reasons"].replace("|", "/")))
        lines.append("")
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    write_chapters(marks)
    print("\n".join(lines[:5]))
    print("Wrote %s, %s and %s" % (OUT_TSV, OUT_MD, OUT_CHAPTERS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
