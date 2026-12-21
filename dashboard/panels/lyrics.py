"""Settings > Lyrics (9 Dec 2026, roadmap 16): every option of lyrics transcription and the lyrics similarity signal, which
engines are installed, what has been transcribed, and Undo for one transcription.

Settings live in sonomill/lyrics/settings.py (config.json "lyrics" block + the extras "lyrics_transcribe" and "lyrics_similarity");
the transcriptions in lyrics-transcribed.tsv (lyrics_marks.Ledger). Shown on the Admin tab too (Navidrome admins), so
nothing here is owner-only, and no file path leaves the server except the song's file name.
Actions: save {changes} (asks first); undo {key} (asks first; only an unchanged transcription of ours; the song is then
never transcribed again).
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import hashlib
import re
import importlib.util
from pathlib import Path

from sonomill.lyrics import marks as lyrics_marks
from sonomill.lyrics import settings as lyrics_settings
import sonopaths

ID = "lyrics"
TITLE = "Lyrics"
ORDER = 14
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "lyrics", "main", "music"

LEDGER = Path(sonopaths.NAV) / lyrics_marks.LEDGER_NAME
STATE = Path(sonopaths.NAV) / "lyrics-transcribe.tsv"
SET_ASIDE = Path(sonopaths.AI) / "lyrics-transcribe" / "undone"
VENV = Path(sonopaths.AI) / "lyrics-venv"          # sonomill.lyrics.transcribe re-runs itself there when it exists
RECENT = 50


def _have(module):
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _fields():
    out = []
    for key, spec in lyrics_settings.EDITABLE.items():
        f = {"key": key, "kind": spec["kind"], "label": spec["label"], "help": spec.get("help", ""), "default": spec["default"]}
        if "choices" in spec:
            f["choices"] = list(spec["choices"])
        if "range" in spec:
            f["min"], f["max"] = spec["range"]
        out.append(f)
    return out


def _state_counts():
    """{status: songs} from lyrics-transcribe.tsv (latest row per song)."""
    last = {}
    try:
        for line in STATE.read_text(encoding="utf-8").splitlines()[1:]:
            f = line.split("\t")
            if len(f) >= 3:
                last[f[1]] = f[2]
    except OSError:
        pass
    counts = {}
    for status in last.values():
        counts[status] = counts.get(status, 0) + 1
    return counts


def _key(path):
    """A stable id for one ledger entry, so Remove acts on exactly the row clicked (two songs can share a name)."""
    return hashlib.sha1(lyrics_marks._key(path).encode("utf-8")).hexdigest()[:16]   # same spelling the ledger uses


def _song(lyrics_file):
    """(title, artist) from the tags of the song a lyrics file belongs to; ("", "") when they can't be read.
    19 Dec 2026: the list showed only the file name, which for Sonomill's own songs is a YouTube id."""
    try:
        from sonomill.tags import formats
        audio = lyrics_marks.audio_for(lyrics_file)
        if not audio.exists() or not formats.supported(audio):
            return "", ""
        t = formats.read(audio)
        return (t.get("title") or "").strip(), (t.get("artist") or "").strip()
    except Exception:
        return "", ""


TIMESTAMP = re.compile(r"\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]")
TAG_LINE = re.compile(r"^\[[a-z]{2,8}:.*\]$", re.I)
PREVIEW_MAX = 20000


def plain_lyrics(text):
    """The words of a .lrc or .txt sidecar, without timestamps or [ar:]/[ti:] header lines."""
    out = []
    for line in str(text).splitlines():
        s = line.strip()
        if TAG_LINE.match(s):
            continue
        s = TIMESTAMP.sub("", s).strip()
        s = re.sub(r"<\d{1,3}:\d{2}(?:[.:]\d{1,3})?>", "", s).strip()     # word-level times in enhanced LRC
        if s or (out and out[-1]):
            out.append(s)
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


def _recent(led):
    # newest first; rows written in the same second keep the ledger's order (later line = newer)
    rows = sorted([r for r in led.rows.values() if r[2]][::-1], key=lambda r: r[0], reverse=True)
    out = []
    for r in rows[:RECENT]:
        p = Path(r[1])
        exists = p.exists()
        title, artist = _song(p) if exists else ("", "")
        out.append({"name": p.name, "title": title, "artist": artist, "key": _key(p), "file": str(p), "when": r[0],
                    "engine": r[3] if len(r) > 3 else "", "ours": lyrics_marks.is_ours(p, led), "exists": exists})
    return out


def get():
    s = lyrics_settings.load()
    led = lyrics_marks.Ledger(LEDGER)
    files = led.files()
    ours = sum(1 for p in files if lyrics_marks.is_ours(p, led))
    edited = sum(1 for p in files if p.exists() and not lyrics_marks.is_ours(p, led))
    st = _state_counts()
    counts = {"transcribed": ours, "edited": edited, "rejected": st.get("rejected", 0),
              "errors": st.get("error", 0), "skipped": st.get("too-short", 0) + st.get("too-long", 0)}
    engines = {"qwen": _have("qwen_asr"), "whisper": _have("stable_whisper"), "demucs": _have("demucs"),
               "sentence_transformers": _have("sentence_transformers")}
    recent = _recent(led)
    for r in recent:
        r.pop("file")                       # the panel names songs by file name only
    on = [w for w, k in (("transcription", "transcribe_on"), ("similarity", "similarity_on")) if s[k]]
    summary = ("%d songs transcribed; %s on" % (ours, " and ".join(on))) if on else "Lyrics transcription and similarity are off"
    return {"status": "info" if on else "idle", "summary": summary, "blocks": [], "alerts": [],
            "data": {"settings": s, "fields": _fields(), "counts": counts, "engines": engines, "recent": recent,
                     "venv": VENV.is_dir()}}


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def act(action, body, ctx):
    if not _allowed(ctx):
        return 403, {"error": "Lyrics settings can only be changed from the server, its tailnet or the listener page's Admin tab."}
    if action == "save":
        changes = body.get("changes")
        if not isinstance(changes, dict):
            return 400, {"error": "bad changes"}
        clean, errors = lyrics_settings.validate(changes)
        if errors:
            return 400, {"error": "; ".join(errors)}
        cur = lyrics_settings.load()
        diff = sorted(k for k, v in clean.items() if cur.get(k) != v)
        if not diff:
            return 200, {"ok": True, "message": "Nothing changed."}
        names = ", ".join(lyrics_settings.EDITABLE[k]["label"].lower() for k in diff)
        ctx.need_confirm(body, "Save the lyrics settings (%s)? The next nightly run uses them." % names)
        _s, errors = lyrics_settings.save({k: clean[k] for k in diff})
        if errors:
            return 400, {"error": "; ".join(errors)}
        ctx.log("lyrics settings: %s" % ", ".join(diff))
        return 200, {"ok": True, "message": "Saved."}
    if action == "show":
        key = str(body.get("key") or "")
        led = lyrics_marks.Ledger(LEDGER)
        match = [p for p in led.files() if key and _key(p) == key]
        if not match or not match[0].is_file():
            return 404, {"error": "Those lyrics are gone."}
        try:
            text = plain_lyrics(match[0].read_text(encoding="utf-8", errors="replace")[:PREVIEW_MAX * 3])
        except OSError as e:
            return 409, {"error": "Couldn't read the lyrics (%s)." % type(e).__name__}
        return 200, {"ok": True, "lyrics": text[:PREVIEW_MAX], "cut": len(text) > PREVIEW_MAX}
    if action == "undo":
        key = str(body.get("key") or "")
        led = lyrics_marks.Ledger(LEDGER)
        match = [p for p in led.files() if key and _key(p) == key]
        if not match:
            return 404, {"error": "That file is not a Sonomill transcription."}
        path = match[0]
        if not lyrics_marks.is_ours(path, led):
            return 409, {"error": "Someone edited %s, so it counts as theirs and stays." % path.name}
        t, a = _song(path)
        ctx.need_confirm(body, "Remove the AI lyrics of %s? A copy is kept on the server." % (("%s by %s" % (t, a) if a else t) if t else path.name))
        if not lyrics_marks.set_aside(path, led, SET_ASIDE, "undo from the dashboard"):
            return 409, {"error": "%s changed meanwhile and was kept." % path.name}
        lyrics_marks.append_state(STATE, lyrics_marks.audio_for(path).name, "removed", "undo from the dashboard")
        ctx.log("lyrics transcription removed: %s" % path.name)
        return 200, {"ok": True, "message": "Removed. The song is not transcribed again, but can still get real lyrics."}
    return 400, {"error": "unknown action"}
