r"""sonomill/lyrics/transcribe.py, was lyrics-transcribe.py - write lyrics for songs that have none, from the singing itself (extra "lyrics_transcribe", off by default).

Why (roadmap 16, 9 Dec 2026): after LRCLIB (lyrics-sync.py) and lyrics.ovh (lyrics-second.py) about 40% of the library still has
no words: YouTube-only uploads, small artists, versions no lyrics site lists.

How: lyrics_asr.py cuts each song into sung phrases and Qwen3-ASR-1.7B (Apache-2.0; Whisper large-v3 as the fallback) writes
the words of each phrase, timed by where the phrase starts. lyrics_marks.judge() throws away text that is more likely made up
than sung (Whisper's "thank you for watching" over a beat), because a wrong lyric is worse than none.

Safe by design:
  * Only songs with NO lyrics sidecar at all; the file is created exclusively, never over anything.
  * Marked three ways: hidden LRC tags, a visible first line "(Lyrics transcribed by AI, may contain mistakes)" (Settings >
    Lyrics can hide it) and lyrics-transcribed.tsv with the sha256 of what was written.
  * Real lyrics win: lyrics-sync.py and lyrics-second.py set an unchanged transcription aside when they find the real words.
    A transcription a person edited is theirs and is never touched again.
  * Instrumentals (phonk, montagem, OST...; songs LRCLIB marks instrumental) are skipped without any audio work.
  * --undo removes every transcription that is still unchanged.
  * GPU runs (the laptop/Worker) wait out "avoid_window" (01:00-03:00 by default: the nightly cover job). Nothing starts while
    the pipeline or another heavy model job runs.

Settings: config.json "lyrics" block + "extras": {"lyrics_transcribe": true}; edit them in Admin > Settings > Lyrics.
Needs:  pip install qwen-asr   (or stable-ts for Whisper). The model downloads on the first run with the switch on.

  python -m sonomill.lyrics.transcribe --limit 3 --dry-run   transcribe 3 songs and print the lines, write nothing
  python -m sonomill.lyrics.transcribe --budget 1800         nightly: as many songs as fit in 30 minutes
  python -m sonomill.lyrics.transcribe --undo                remove every unchanged transcription
Exit 0 = fine (including "switched off", "busy" and "no engine installed").
"""
import argparse
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import sonomill.lyrics  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths  # noqa: E402
from sonomill.lyrics import marks as lyrics_marks  # noqa: E402
from sonomill.lyrics import settings as lyrics_settings  # noqa: E402

HERE = Path(sonopaths.NAV)
STATE_FILE = HERE / "lyrics-transcribe.tsv"
LEDGER_FILE = HERE / lyrics_marks.LEDGER_NAME
SECOND_STATE = HERE / "lyrics-second.tsv"
LOCK_FILE = HERE / "lyrics-transcribe.lock"
UNDO_DIR = Path(sonopaths.AI) / "lyrics-transcribe" / "undone"
# Its own Python, used when it exists: qwen-asr pins transformers 4.57.6, which can clash with what the rest of Sonomill
# needs (sentence-transformers 6 wants transformers 5). docs/LYRICS.md says how to make it.
VENV = Path(sonopaths.AI) / "lyrics-venv"
HEADER = lyrics_marks.STATE_HEADER
AUDIO_EXTS = lyrics_marks.AUDIO_EXTS
MAX_ERRORS_IN_A_ROW = 3     # errors on this many songs in a row = the engine or ffmpeg is broken, not the songs
SR = 16000
RETRY = ("rejected", "error", "too-short", "too-long")
NO_SINGING = "no singing found"          # the note of a song whose sound holds no voice
NEVER = ("instrumental", "removed")     # removed = an admin took the AI lyrics away; never transcribe again
# Same list lyrics-second.py uses: kinds of track that almost never have words.
NO_WORDS = re.compile(r"\b(phonk|montagem|hardstyle|jumpstyle|hardtekk|hard ?tekk|ost|soundtrack|ambien[ct]e|ambiance|"
                      r"\d+ ?hours?|character demo|instrumental|beat|type beat|bgm)\b", re.I)
HEAVY = ("task-wrapper.ps1", "genre-tagger.py", "model-compare.py", "embed-compare.py", "embed-songs.py",
         "sonomill.tags.genre_tagger", "sonomill.models.compare", "sonomill.audio.embed_compare", "sonomill.audio.embed_songs")


# ------------------------------------------------------------------------------------------------ state
def read_state(path=None):
    """{file name: (status, datetime)} (latest row per file)."""
    out = {}
    try:
        for line in Path(path or STATE_FILE).read_text(encoding="utf-8").splitlines()[1:]:
            f = line.split("\t")
            if len(f) >= 3:
                try:
                    out[f[1]] = (f[2], datetime.fromisoformat(f[0]))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def write_state(name, status, note=""):
    lyrics_marks.append_state(STATE_FILE, name, status, note)


def instrumentals():
    """Song stems lyrics-second.py found marked instrumental on LRCLIB."""
    out = set()
    try:
        for line in SECOND_STATE.read_text(encoding="utf-8").splitlines()[1:]:
            f = line.split("\t")
            if len(f) >= 2 and f[1] == "instrumental":
                out.add(f[0])
    except OSError:
        pass
    return out


def wordless():
    """Song keys known to have no words: marked instrumental on LRCLIB, or no voice found when this looked for one."""
    from sonomill.core import songkey
    last = {}
    try:
        for line in Path(STATE_FILE).read_text(encoding="utf-8").splitlines()[1:]:
            f = line.split("\t")
            if len(f) >= 4:
                last[f[1]] = f[3]
    except OSError:
        pass
    return instrumentals() | {songkey.of(name) for name, note in last.items() if note == NO_SINGING}


def title_of(path):
    try:
        import mutagen
        tags = mutagen.File(str(path), easy=True)
        if tags and tags.get("title"):
            return " ".join(tags.get("title") + (tags.get("genre") or []))
    except Exception:
        pass
    return Path(path).stem


def candidates(music, settings, now, state=None):
    """Songs to transcribe, in folder order: no sidecar at all, not instrumental, not recently rejected."""
    state = read_state() if state is None else state
    inst = instrumentals()
    wait = timedelta(days=settings["retry_days"])
    out = []
    for dp, _d, fs in os.walk(music):
        for name in sorted(fs):
            f = Path(dp) / name
            if f.suffix.lower() not in AUDIO_EXTS or lyrics_marks.sidecars(f) or f.stem in inst:
                continue
            prev = state.get(name)
            if prev and prev[0] in RETRY and now - prev[1] < wait:
                continue
            if prev and prev[0] in NEVER:
                continue
            if NO_WORDS.search(title_of(f)):
                continue
            out.append(f)
    return out


# ------------------------------------------------------------------------------------------------ one song
def transcribe_one(path, engine, settings, loader):
    """-> (status, note, lines). status: written-ready | rejected | too-short | too-long | error."""
    try:
        samples = loader(path)
    except Exception as e:
        return "error", str(e)[:200], None
    secs = len(samples) / float(SR)
    if secs < settings["min_seconds"]:
        return "too-short", "%.0f s" % secs, None
    if secs > settings["max_seconds"]:
        return "too-long", "%.0f s" % secs, None
    from sonomill.lyrics import asr as lyrics_asr
    voice = samples
    if settings.get("separate_vocals"):
        try:
            voice = lyrics_asr.separate_vocals(samples, SR, getattr(engine, "device", "cpu"))
        except lyrics_asr.EngineMissing as e:
            print("  %s; transcribing the full mix" % e)
    segs = lyrics_asr.phrases(voice, SR)
    if not segs:
        return "rejected", NO_SINGING, None
    texts, lang = engine.transcribe(voice, SR, segs)
    lines = lyrics_asr.to_lines(segs, texts)
    ok, why = lyrics_marks.judge([w for _t, w in lines], secs)
    if not ok:
        return "rejected", why, None
    return "ready", lang or "", lines


# ------------------------------------------------------------------------------------------------ undo
def undo(music):
    led = lyrics_marks.Ledger(LEDGER_FILE)
    keep = UNDO_DIR
    n = kept = 0
    for p in led.files():
        if lyrics_marks.set_aside(p, led, keep, "undo"):
            n += 1
            write_state(lyrics_marks.audio_for(p).name, "removed", "undo")
        elif p.exists():
            kept += 1
    print("%d transcription(s) removed (copies in %s); %d edited by a person were kept" % (n, keep, kept))
    return 0


# ------------------------------------------------------------------------------------------------ main
def pipeline_busy():
    """True while the scheduled pipeline or another heavy model job runs (the same check embed-songs.py makes)."""
    try:
        import psutil
    except ImportError:
        return False
    me = os.getpid()
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        if p.info["pid"] == me:
            continue
        name = (p.info.get("name") or "").lower()
        if not (name.startswith("python") or name in ("powershell.exe", "pwsh.exe", "pwsh")):
            continue                                 # an editor or grep naming a script is not a running job
        for a in (p.info.get("cmdline") or []):
            if a and any(h in a for h in HEAVY):
                return True
    return False


def lock_live():
    """True while another run holds the lock (its PID is alive)."""
    try:
        pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    try:
        import psutil
        return psutil.pid_exists(pid)
    except ImportError:
        return time.time() - LOCK_FILE.stat().st_mtime < 6 * 3600


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--music-dir", default=str(sonopaths.LIB))
    p.add_argument("--limit", type=int, default=0, help="songs per run (0 = no limit)")
    p.add_argument("--budget", type=int, default=0, help="stop starting new songs after this many seconds (0 = setting)")
    p.add_argument("--cap", type=int, default=0,
                   help="never more than this many seconds, whatever the setting says (the nightly digest's time left; 0 = no cap)")
    p.add_argument("--engine", choices=("qwen", "whisper"), help="override the engine setting for this run")
    p.add_argument("--dry-run", action="store_true", help="transcribe and print, write nothing")
    p.add_argument("--force", action="store_true", help="run even when the extra is switched off (for a test)")
    p.add_argument("--undo", action="store_true", help="remove every transcription that is still unchanged")
    return p.parse_args(argv)


def venv_python():
    """The lyrics venv's python, or None when there is no venv."""
    p = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return p if p.exists() else None


# The lyrics venv has its own packages, not Sonomill's. It starts in the app folder (sonopaths), and the folder that holds the
# sonomill package goes at the END of its import path: in a git copy that is the app folder itself, in a pipx install it is
# pipx's site-packages, which must never shadow the venv's own transformers.
_VENV_BOOT = ("import sys, runpy; sys.path.append(%r); "
              "runpy.run_module('sonomill.lyrics.transcribe', run_name='__main__', alter_sys=True)")


def venv_command(py, args):
    """argv that runs this module again in the lyrics venv (15 Dec 2026, cleanup stage 4: a module, no longer a file)."""
    pkg_parent = str(Path(sonomill.lyrics.__file__).resolve().parents[2])
    return [str(py), "-c", _VENV_BOOT % pkg_parent] + list(args)


def venv_env():
    return dict(os.environ, SONO_LYRICS_IN_VENV="1")


def _inside_quiet_hours(settings, engine, now):
    """True when this run uses the GPU and now is inside the GPU quiet hours (the nightly cover job)."""
    return getattr(engine, "device", "cpu") == "cuda" and lyrics_settings.in_window(settings["avoid_window"], now)


def main(argv=None, engine=None, settings=None, loader=None, busy=None, now=None, clock=None):
    a = parse_args(argv)
    music = Path(a.music_dir)
    if a.undo:
        return undo(music)
    settings = dict(settings or lyrics_settings.load())
    if a.engine:
        settings["engine"] = a.engine
    if not (a.force or settings["transcribe_on"]):
        print("lyrics transcription is switched off (Admin > Settings > Lyrics); nothing to do")
        return 0
    py = venv_python() if engine is None and not os.environ.get("SONO_LYRICS_IN_VENV") else None
    if py is not None and os.path.normcase(str(py.resolve())) != os.path.normcase(str(Path(sys.executable).resolve())):
        print("running in the lyrics Python: %s" % py)
        args = list(sys.argv[1:] if argv is None else argv)
        return subprocess.run(venv_command(py, args), env=venv_env(), cwd=str(HERE)).returncode
    now = now or datetime.now()
    if (busy or pipeline_busy)():
        print("the pipeline or another model job is running; trying again next time")
        return 0
    if engine is None:
        from sonomill.lyrics import asr as lyrics_asr
        try:
            engine = lyrics_asr.make_engine(settings)
        except lyrics_asr.EngineMissing as e:
            print("%s; nothing to do" % e)
            return 0
    if _inside_quiet_hours(settings, engine, now):
        print("inside the GPU quiet hours %s (cover job); trying again later" % settings["avoid_window"])
        return 0
    if loader is None:
        from sonomill.lyrics import asr as lyrics_asr
        loader = lyrics_asr.load_audio
    if not a.dry_run:
        if lock_live():
            print("another lyrics-transcribe run is active; exiting")
            return 0
        LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    try:
        return _run(a, music, engine, settings, loader, now, clock or datetime.now)
    finally:
        if not a.dry_run:
            try:
                LOCK_FILE.unlink()
            except OSError:
                pass


def _run(a, music, engine, settings, loader, now, clock):
    todo = candidates(music, settings, now)
    if a.limit:
        todo = todo[:a.limit]
    budget = a.budget or settings["budget_s"]
    if a.cap > 0:
        budget = min(budget, a.cap)      # 17 Dec 2026: run-digest.ps1 passes the night's time left, so the run ends inside its hour
    print("%d song(s) need lyrics; engine %s on %s; budget %d s" % (len(todo), engine.name, getattr(engine, "device", "?"), budget))
    led = lyrics_marks.Ledger(LEDGER_FILE)
    t0, n = time.monotonic(), {}
    errors = []                                      # (file name, note) of the errors since the last song that worked
    for i, f in enumerate(todo, 1):
        if time.monotonic() - t0 > budget:
            print("time budget reached after %d songs; the rest wait for the next run" % (i - 1))
            break
        if _inside_quiet_hours(settings, engine, clock()):
            print("the GPU quiet hours %s began; the rest wait for the next run" % settings["avoid_window"])
            break
        label = "[%d/%d] %s" % (i, len(todo), f.name)
        try:
            status, note, lines = transcribe_one(f, engine, settings, loader)
        except Exception as e:                       # one odd file never stops the run
            status, note, lines = "error", "%s: %s" % (type(e).__name__, str(e)[:150]), None
        if status == "ready":
            text = lyrics_marks.render(lines, visible_note=settings["visible_note"])
            if a.dry_run:
                print("%s -> WOULD WRITE %d lines (%s):\n  %s" % (label, len(lines), note, "\n  ".join(w for _t, w in lines[:8])))
                continue
            path = lyrics_marks.write_new(f, ".lrc", text, led, engine=engine.name,
                                          model=getattr(engine, "model_name", ""))
            status = "written" if path else "skipped"
            note = note if path else "a lyrics file appeared meanwhile"
        print("%s -> %s%s" % (label, status, (" (%s)" % note) if note else ""))
        n[status] = n.get(status, 0) + 1
        if status == "error":
            errors.append((f.name, note))
            if len(errors) >= MAX_ERRORS_IN_A_ROW:
                # Not these songs' fault: the engine, the GPU or ffmpeg is broken. Record nothing, so they are tried
                # again next run instead of waiting retry_days.
                print("%d errors in a row: the engine or ffmpeg is not working (%s). Stopping; nothing recorded."
                      % (len(errors), note))
                errors = []
                break
            continue
        if not a.dry_run:
            for name, why in errors:                 # a song worked after them, so those files really are bad
                write_state(name, "error", why)
            errors = []
            write_state(f.name, status, note)
    if not a.dry_run:
        for name, why in errors:
            write_state(name, "error", why)
    if not a.dry_run and n:
        print("Done. " + " ".join("%s=%d" % kv for kv in sorted(n.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
