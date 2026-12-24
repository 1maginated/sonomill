r"""sonomill/lyrics/align.py, was lyrics-align.py - move each song's synced lyrics to where the singing really starts (extra "lyrics_align", off by default).

Why (9 Dec 2026, roadmap item 4): LRCLIB's synced lyrics are timed by the community against their own copy of a song.
A YouTube upload often has a slightly longer or shorter intro, so even a record of the right length can run a second
early or late (owner's examples: 505, Arabella, Under the Tree late; HOPE early).

How: stable-ts (MIT, https://github.com/jianfch/stable-ts) aligns the lyric lines with OUR audio file using a small
Whisper model on the CPU. Line-by-line timing from music is noisy, so only ONE offset per song is used: the median of
(where the line is sung - where the .lrc says), and only when most lines agree on it. The whole .lrc is then shifted by
that offset; the words and their spacing stay as LRCLIB has them.

Switch on in config.json:  "extras": {"lyrics_align": true}   (or SONO_EXTRAS_LYRICS_ALIGN=1)
Needs:  pip install stable-ts   (pulls in openai-whisper and torch; CPU is fine). The Whisper model (--model, default
"base", about 140 MB) downloads on the first run, only once the switch is on.

Safe by design:
  * The original .lrc is copied to <ai folder>/lyrics-align/originals/ before it is changed (never into the music folder).
  * Every song is tried once; the result is in lyrics-align.tsv next to this script (offset, lines that agreed).
  * --undo restores every original that is still unchanged since we shifted it (or --undo-file NAME for one song).
  * Songs whose lines do not agree, or that would move by less than --min-shift or more than --max-shift seconds, are
    left alone.

  python -m sonomill.lyrics.align --limit 5 --dry-run    align 5 songs and print the offsets, change nothing
  python -m sonomill.lyrics.align --budget 900           nightly: as many songs as fit in 900 s
  python -m sonomill.lyrics.align --undo                 put every original back
Exit 0 = fine (including "switched off" and "stable-ts not installed").
"""
import argparse
import os
import re
import shutil
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import sonomill.lyrics  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths  # noqa: E402
from sonomill.lyrics import marks as lyrics_marks  # noqa: E402  (roadmap 16: never shift our own transcriptions)

HERE = Path(sonopaths.NAV)
STATE_FILE = HERE / "lyrics-align.tsv"
ORIGINALS = Path(sonopaths.AI) / "lyrics-align" / "originals"
TRANSCRIBED_LEDGER = HERE / lyrics_marks.LEDGER_NAME
AUDIO_EXTS = (".mp3", ".m4a", ".flac", ".opus", ".ogg", ".wav")
HEADER = "time\tfile\tstatus\toffset_s\tagreeing\tlines\tnote"

STAMP = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
AGREE_WITHIN = 0.6      # seconds a line may differ from the median and still count as agreeing


# ---------------------------------------------------------------------------------------------------- LRC text
def _secs(m):
    return int(m.group(1)) * 60 + float(m.group(2).replace(":", "."))


def _fmt(t):
    t = max(0.0, t)
    m = int(t // 60)
    return "[%02d:%05.2f]" % (m, t - m * 60)


def parse_lrc(text):
    """[(seconds, line text)] for every timed line that has words, in file order (a line with two stamps counts once,
    at its first)."""
    out = []
    for raw in text.splitlines():
        stamps = list(STAMP.finditer(raw))
        if not stamps:
            continue
        words = STAMP.sub("", raw)
        words = re.sub(r"<\d{1,3}:\d{1,2}(?:\.\d{1,3})?>", "", words).strip()
        if words:
            out.append((_secs(stamps[0]), words))
    return out


def shift_lrc(text, offset):
    """Every [mm:ss.xx] stamp (and word-level <mm:ss.xx>) moved by offset seconds, never below 0. Header tags like
    [ar:...] and [offset:...] are kept as they are."""
    def line_stamp(m):
        return _fmt(_secs(m) + offset)

    def word_stamp(m):
        return "<" + _fmt(int(m.group(1)) * 60 + float(m.group(2)) + offset)[1:-1] + ">"
    text = STAMP.sub(line_stamp, text)
    return re.sub(r"<(\d{1,3}):(\d{1,2}(?:\.\d{1,3})?)>", word_stamp, text)


def decide_offset(pairs, min_lines=5, min_agree=0.6, min_shift=0.3, max_shift=15.0):
    """pairs = [(lrc_time, sung_time)]. Returns (status, offset, agreeing): status "shift", "fine" (already within
    min_shift), or "unsure" (too few lines, lines disagree, or an implausible jump)."""
    deltas = [s - t for t, s in pairs if s is not None and t is not None]
    if len(deltas) < min_lines:
        return "unsure", None, 0
    med = statistics.median(deltas)
    agreeing = sum(1 for d in deltas if abs(d - med) <= AGREE_WITHIN)
    if agreeing < max(min_lines, min_agree * len(deltas)):
        return "unsure", round(med, 2), agreeing
    if abs(med) > max_shift:
        return "unsure", round(med, 2), agreeing
    if abs(med) < min_shift:
        return "fine", round(med, 2), agreeing
    return "shift", round(med, 2), agreeing


# ---------------------------------------------------------------------------------------------------- the aligner
def extra_on():
    try:
        from sonomill.ops import scheduler
        return bool(scheduler.extra_on("lyrics_align"))
    except Exception:
        return False


SCRIPTS = (("ja", r"[\u3040-\u30ff]"), ("ko", r"[\uac00-\ud7af]"), ("zh", r"[\u4e00-\u9fff]"), ("ru", r"[\u0400-\u04ff]"),
           ("ar", r"[\u0600-\u06ff]"), ("he", r"[\u0590-\u05ff]"), ("th", r"[\u0e00-\u0e7f]"), ("hi", r"[\u0900-\u097f]"),
           ("el", r"[\u0370-\u03ff]"))


def language_from_text(lines):
    """Whisper language code from the lyrics' own script ("ja" for kana, ...), or None for Latin letters, where the
    words alone do not say which language it is."""
    text = "".join(lines)
    letters = sum(1 for ch in text if ch.isalpha()) or 1
    for code, rx in SCRIPTS:
        if len(re.findall(rx, text)) >= 0.2 * letters:
            return code
    return None


def load_aligner(model_name):
    """A function (audio path, [line texts], first line's time) -> [start seconds or None per line], or None when
    stable-ts is missing."""
    try:
        import stable_whisper
    except ImportError:
        return None
    model = stable_whisper.load_model(model_name, device="cpu")

    def heard_language(audio, start):
        """Whisper's own guess from 30 s of singing (from the first lyric line, so a long intro does not fool it)."""
        try:
            import whisper
            wav = whisper.load_audio(str(audio))[int(max(0.0, start) * 16000):][:30 * 16000]
            mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(wav), model.dims.n_mels).to(model.device)
            _, probs = model.detect_language(mel)
            return max(probs, key=probs.get)
        except Exception:
            return "en"

    def align(audio, lines, first=0.0):
        lang = language_from_text(lines) or heard_language(audio, first)     # stable-ts needs a language to align
        res = model.align(str(audio), "\n".join(lines), language=lang, original_split=True, fast_mode=True, verbose=None)
        segs = list(getattr(res, "segments", []) or [])
        starts = [float(s.start) if getattr(s, "words", None) else None for s in segs]
        return starts if len(starts) == len(lines) else None
    return align


# ---------------------------------------------------------------------------------------------------- state
def read_state():
    done = {}
    try:
        for line in STATE_FILE.read_text(encoding="utf-8-sig").splitlines()[1:]:
            parts = line.split("\t")
            if len(parts) >= 3:
                done[parts[1]] = parts
    except OSError:
        pass
    return done


def write_state(row):
    new = not STATE_FILE.exists()
    with open(STATE_FILE, "a", encoding="utf-8") as f:
        if new:
            f.write(HEADER + "\n")
        f.write("\t".join(str(x) for x in row) + "\n")


def audio_for(lrc):
    for ext in AUDIO_EXTS:
        p = lrc.with_suffix(ext)
        if p.exists():
            return p
    return None


def original_path(lrc, music):
    try:
        rel = lrc.relative_to(music)
    except ValueError:
        rel = Path(lrc.name)
    return ORIGINALS / rel


# ---------------------------------------------------------------------------------------------------- run
def align_one(lrc, audio, aligner, a):
    text = lrc.read_text(encoding="utf-8-sig", errors="replace")
    lines = parse_lrc(text)
    if len(lines) < a.min_lines:
        return "skip", None, 0, len(lines), "too few timed lines", text
    starts = aligner(audio, [w for _, w in lines], lines[0][0])
    if not starts:
        return "unsure", None, 0, len(lines), "aligner gave no line timing", text
    status, off, agree = decide_offset(list(zip([t for t, _ in lines], starts)), a.min_lines, a.min_agree,
                                       a.min_shift, a.max_shift)
    return status, off, agree, len(lines), "", text


def undo(music, only=None):
    done, n = read_state(), 0
    for name, parts in done.items():
        if parts[2] != "shifted" or (only and name != only):
            continue
        for lrc in Path(music).rglob(name):
            orig = original_path(lrc, Path(music))
            if orig.exists():
                shutil.copy2(orig, lrc)
                n += 1
                write_state([datetime.now().astimezone().isoformat(), name, "undone", "", "", "", ""])
                print("restored", lrc)
    print("%d original(s) restored" % n)
    return 0


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limit", type=int, default=0, help="songs per run (0 = no limit)")
    p.add_argument("--budget", type=int, default=900, help="stop starting new songs after this many seconds")
    p.add_argument("--model", default=os.environ.get("SONO_LYRICS_ALIGN_MODEL", "base"),
                   help="Whisper model: tiny, base (default), small (better on singing, ~460 MB, slower)")
    p.add_argument("--dry-run", action="store_true", help="align and print, change nothing")
    p.add_argument("--force", action="store_true", help="run even when the extra is switched off (for a test)")
    p.add_argument("--min-lines", type=int, default=5)
    p.add_argument("--min-agree", type=float, default=0.6, help="share of lines that must agree on the offset")
    p.add_argument("--min-shift", type=float, default=0.3, help="smaller offsets are left alone (seconds)")
    p.add_argument("--max-shift", type=float, default=15.0, help="larger offsets are distrusted (seconds)")
    p.add_argument("--undo", action="store_true", help="restore every shifted .lrc from its saved original")
    p.add_argument("--undo-file", default="", help="restore one .lrc by file name")
    return p.parse_args(argv)


def main(argv=None, aligner=None):
    a = parse_args(argv)
    music = Path(sonopaths.LIB)
    if a.undo or a.undo_file:
        return undo(music, a.undo_file or None)
    if not (a.force or extra_on()):
        print('lyrics_align is switched off (config.json "extras": {"lyrics_align": true} to use it); nothing to do')
        return 0
    if aligner is None:
        aligner = load_aligner(a.model)
        if aligner is None:
            print("stable-ts is not installed (pip install stable-ts); nothing to do")
            return 0
    done = read_state()
    led = lyrics_marks.Ledger(TRANSCRIBED_LEDGER)       # transcriptions are timed against our audio already
    todo = [p for p in sorted(music.rglob("*.lrc")) if p.name not in done and audio_for(p) and not lyrics_marks.is_ours(p, led)]
    if a.limit:
        todo = todo[:a.limit]
    print("%d .lrc file(s) not yet aligned; processing up to %d" % (len(todo), len(todo)))
    t0, n = time.monotonic(), {"shifted": 0, "fine": 0, "unsure": 0, "skip": 0}
    for i, lrc in enumerate(todo, 1):
        if time.monotonic() - t0 > a.budget:
            print("time budget of %d s reached after %d songs; the rest wait for the next run" % (a.budget, i - 1))
            break
        try:
            status, off, agree, total, note, text = align_one(lrc, audio_for(lrc), aligner, a)
        except Exception as e:                       # one odd file never stops the run
            status, off, agree, total, note, text = "unsure", None, 0, 0, "error: %s" % type(e).__name__, ""
        label = "[%d/%d] %s" % (i, len(todo), lrc.name)
        if status == "shift":
            if a.dry_run:
                print("%s -> WOULD SHIFT by %+.2f s (%d of %d lines agree)" % (label, off, agree, total))
                continue
            orig = original_path(lrc, music)
            orig.parent.mkdir(parents=True, exist_ok=True)
            if not orig.exists():
                shutil.copy2(lrc, orig)
            with open(lrc, "w", encoding="utf-8", newline="\n") as f:
                f.write(shift_lrc(text, off))
            status = "shifted"
            print("%s -> shifted by %+.2f s (%d of %d lines agree)" % (label, off, agree, total))
        else:
            print("%s -> %s%s%s" % (label, status, "" if off is None else " (%+.2f s, %d of %d agree)" % (off, agree, total),
                                     (" " + note) if note else ""))
            if a.dry_run:
                continue
        n[status] = n.get(status, 0) + 1
        write_state([datetime.now().astimezone().isoformat(), lrc.name, status, "" if off is None else "%.2f" % off,
                     agree, total, note])
    if not a.dry_run:
        print("Done. shifted=%(shifted)d already-fine=%(fine)d unsure=%(unsure)d skipped=%(skip)d" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
