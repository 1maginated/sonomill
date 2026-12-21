r"""sonomill/lyrics/marks.py, was lyrics_marks.py - how Sonomill judges, marks, writes and later recognises lyrics it transcribed (roadmap 16, 9 Dec 2026).

Shared by lyrics-transcribe.py (writes them), lyrics-sync.py and lyrics-second.py (let real lyrics replace them) and
lyrics-embed.py (reads every song's words for the lyrics vector).

Rules this module keeps:
  * A transcription is written only where NO lyrics sidecar exists (exclusive create), never over anything.
  * Every transcription is marked three ways: hidden LRC tags ([re:...], [by:AI transcription]), a visible first line
    (NOTE, can be switched off) and a row in the ledger (lyrics-transcribed.tsv) with the sha256 of what was written.
  * A sidecar counts as ours only while it is in the ledger AND its bytes still match. Edited by a person = theirs, and
    nothing in Sonomill touches it again.
  * judge() rejects text that is more likely a model's invention than singing: a wrong lyric is worse than none.
"""
import hashlib
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

NOTE = "(Lyrics transcribed by AI, may contain mistakes)"
TAG_RE = "[re:Sonomill lyrics-transcribe]"
TAG_BY = "[by:AI transcription]"
SIDECAR_EXTS = (".lrc", ".elrc", ".ttml", ".srt", ".yaml", ".yml", ".txt")
LEDGER_NAME = "lyrics-transcribed.tsv"   # next to the scripts (sonopaths.NAV)
HEADER = "time\tfile\tsha256\tengine\tmodel\tnote"

MIN_WORDS = 25
MIN_DISTINCT = 8
MAX_REPEAT = 0.6            # share of lines that repeat an earlier line
WPM_RANGE = (15, 350)       # sung words per minute; rap tops out around 300
# Phrases Whisper-style models write over music without words (YouTube captions in their training data).
FILLER = re.compile(r"thank(s| you) for watching|please subscribe|subscribe to (my|our|the) channel|like and subscribe|"
                    r"subtitles? by|captions? by|amara\.org|transcribed by|www\.|\.com\b", re.I)

_STAMP = re.compile(r"\[\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?\]")
_WORD_STAMP = re.compile(r"<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>")
_TAG_LINE = re.compile(r"^\[[a-z]{1,8}:[^\]]*\]\s*$", re.I)
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?", re.U)


# ------------------------------------------------------------------------------------------------ judging
def _words(text):
    return _WORD.findall(text.lower())


def judge(lines, duration):
    """(True, "") when the transcribed lines look like real singing, else (False, reason)."""
    lines = [l.strip() for l in lines if l and l.strip()]
    text = "\n".join(lines)
    if FILLER.search(text):
        return False, "filler text"
    words = _words(text)
    if len(words) < MIN_WORDS:
        return False, "too few words"
    if len(set(words)) < MIN_DISTINCT:
        return False, "too few distinct words"
    minutes = max(float(duration or 0), 1.0) / 60.0
    wpm = len(words) / minutes
    if not WPM_RANGE[0] <= wpm <= WPM_RANGE[1]:
        return False, "implausible words per minute"
    seen, repeats = set(), 0
    for l in lines:
        key = " ".join(_words(l))
        repeats += key in seen
        seen.add(key)
    if repeats / len(lines) > MAX_REPEAT:
        return False, "too repetitive"
    return True, ""


# ------------------------------------------------------------------------------------------------ text
def _stamp(t):
    t = max(0.0, float(t))
    m = int(t // 60)
    return "[%02d:%05.2f]" % (m, t - m * 60)


def render(lines, visible_note=True):
    """[(seconds or None, words)] -> sidecar text. Synced (LRC) when every line has a time, plain otherwise."""
    synced = bool(lines) and all(t is not None for t, _ in lines)
    out = []
    if synced:
        out += [TAG_RE, TAG_BY]
        if visible_note:
            out.append("[00:00.00]" + NOTE)
        out += [_stamp(t) + w.strip() for t, w in lines]
    else:
        if visible_note:
            out += [NOTE, ""]
        out += [w.strip() for _t, w in lines]
    return "\n".join(out) + "\n"


def words_only(text):
    """The sung lines of any sidecar text: no tags, stamps, empty lines or our NOTE."""
    out = []
    for raw in str(text).splitlines():
        if _TAG_LINE.match(raw.strip()):
            continue
        line = _WORD_STAMP.sub("", _STAMP.sub("", raw)).strip()
        line = re.sub(r"\s{2,}", " ", line)
        if line and line != NOTE:
            out.append(line)
    return out


# ------------------------------------------------------------------------------------------------ ledger
def _sha(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def _key(path):
    return os.path.normcase(str(Path(path).resolve()))


class Ledger:
    """lyrics-transcribed.tsv: one row per sidecar we wrote (latest row per file wins; sha256 "" = no longer ours)."""

    def __init__(self, path):
        self.path = Path(path)
        self.rows = {}
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines()[1:]:
                f = line.split("\t")
                if len(f) >= 3:
                    self.rows[_key(f[1])] = f
        except OSError:
            pass

    def _append(self, fields):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
            if new:
                fh.write(HEADER + "\n")
            fh.write("\t".join(str(x).replace("\t", " ").replace("\n", " ") for x in fields) + "\n")
        self.rows[_key(fields[1])] = [str(x) for x in fields]

    def record(self, path, engine="", model="", note=""):
        self._append([datetime.now().isoformat(timespec="seconds"), str(Path(path).resolve()), _sha(path), engine, model, note])

    def forget(self, path, note="removed"):
        self._append([datetime.now().isoformat(timespec="seconds"), str(Path(path).resolve()), "", "", "", note])

    def sha(self, path):
        row = self.rows.get(_key(path))
        return row[2] if row else ""

    def files(self):
        return [Path(r[1]) for r in self.rows.values() if r[2]]


def is_ours(path, ledger):
    """True while the sidecar is one we wrote and nobody has changed it since."""
    want = ledger.sha(path)
    return bool(want) and Path(path).is_file() and _sha(path) == want


def sidecars(audio):
    audio = Path(audio)
    return [audio.with_suffix(e) for e in SIDECAR_EXTS if audio.with_suffix(e).exists()]


def has_real_lyrics(audio, ledger):
    """True when the song has a lyrics sidecar that is NOT an unchanged transcription of ours."""
    return any(not is_ours(p, ledger) for p in sidecars(audio))


def write_new(audio, ext, text, ledger, engine="", model=""):
    """Write <audio stem><ext> only when the song has no lyrics sidecar at all. Returns the path, or None."""
    if sidecars(audio):
        return None
    path = Path(audio).with_suffix(ext)
    try:
        with open(path, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    except FileExistsError:
        return None
    ledger.record(path, engine, model)
    return path


def set_aside(path, ledger, keep_dir, note="replaced"):
    """Move an unchanged transcription of ours out of the music folder (into keep_dir). Refuses anything else."""
    path = Path(path)
    if not is_ours(path, ledger):
        return False
    keep_dir = Path(keep_dir)
    keep_dir.mkdir(parents=True, exist_ok=True)
    dest = keep_dir / path.name
    if dest.exists():
        dest = keep_dir / ("%s.%s%s" % (path.stem, datetime.now().strftime("%Y%m%d-%H%M%S"), path.suffix))
    shutil.move(str(path), str(dest))
    ledger.forget(path, note)
    return True


# ------------------------------------------------------------------------------------------------ run state
# lyrics-transcribe.tsv: one row per attempt (time, audio file name, status, note); the latest row per song counts.
STATE_HEADER = "time\tfile\tstatus\tnote"
AUDIO_EXTS = (".mp3", ".m4a", ".flac", ".opus", ".ogg", ".wav")


def audio_for(lyrics_file):
    """The audio file a lyrics sidecar belongs to (same folder and stem), or a .mp3 name when none is found."""
    p = Path(lyrics_file)
    for ext in AUDIO_EXTS:
        for cand in (p.with_suffix(ext), p.with_suffix(ext.upper())):
            if cand.exists():
                return cand
    return p.with_suffix(".mp3")


def append_state(state_file, name, status, note=""):
    state_file = Path(state_file)
    new = not state_file.exists()
    with open(state_file, "a", encoding="utf-8", newline="\n") as fh:
        if new:
            fh.write(STATE_HEADER + "\n")
        fh.write("\t".join([datetime.now().isoformat(timespec="seconds"), name, status,
                            str(note).replace("\t", " ").replace("\n", " ")[:300]]) + "\n")
