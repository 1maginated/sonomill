"""Settings > Lyrics (9 Dec 2026, roadmap 16): every option of lyrics transcription and the lyrics similarity signal, which
engines are installed, what has been transcribed, and Undo for one transcription.

Settings live in lyrics_settings.py (config.json "lyrics" block + the extras "lyrics_transcribe" and "lyrics_similarity");
the transcriptions in lyrics-transcribed.tsv (lyrics_marks.Ledger). Shown on the Admin tab too (Navidrome admins), so
nothing here is owner-only, and no file path leaves the server except the song's file name.
Actions: save {changes} (asks first); undo {file} (asks first; only an unchanged transcription of ours).
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import importlib.util
from pathlib import Path

import lyrics_marks
import lyrics_settings
import sonopaths

ID = "lyrics"
TITLE = "Lyrics"
ORDER = 14
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "lyrics", "main", "music"

LEDGER = Path(sonopaths.NAV) / lyrics_marks.LEDGER_NAME
STATE = Path(sonopaths.NAV) / "lyrics-transcribe.tsv"
SET_ASIDE = Path(sonopaths.AI) / "lyrics-transcribe" / "undone"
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


def _recent(led):
    # newest first; rows written in the same second keep the ledger's order (later line = newer)
    rows = sorted([r for r in led.rows.values() if r[2]][::-1], key=lambda r: r[0], reverse=True)
    out = []
    for r in rows[:RECENT]:
        p = Path(r[1])
        out.append({"name": p.name, "file": str(p), "when": r[0], "engine": r[3] if len(r) > 3 else "",
                    "ours": lyrics_marks.is_ours(p, led), "exists": p.exists()})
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
            "data": {"settings": s, "fields": _fields(), "counts": counts, "engines": engines, "recent": recent}}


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
    if action == "undo":
        name = str(body.get("file") or "")
        led = lyrics_marks.Ledger(LEDGER)
        match = [p for p in led.files() if str(p) == name or p.name == Path(name).name]
        if not match:
            return 404, {"error": "That file is not a Sonomill transcription."}
        path = match[0]
        if not lyrics_marks.is_ours(path, led):
            return 409, {"error": "Someone edited %s, so it counts as theirs and stays." % path.name}
        ctx.need_confirm(body, "Remove the AI lyrics of %s? A copy is kept on the server." % path.name)
        if not lyrics_marks.set_aside(path, led, SET_ASIDE, "undo from the dashboard"):
            return 409, {"error": "%s changed meanwhile and was kept." % path.name}
        ctx.log("lyrics transcription removed: %s" % path.name)
        return 200, {"ok": True, "message": "Removed. The song can get real lyrics or a new transcription."}
    return 400, {"error": "unknown action"}
