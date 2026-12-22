r"""sonomill/lyrics/settings.py, was lyrics_settings.py - settings for lyrics transcription and the lyrics similarity signal (roadmap 16, 9 Dec 2026).

Lives in config.json: the "lyrics" block for the options, and the two heavy extras switches
"extras": {"lyrics_transcribe": ..., "lyrics_similarity": ...} (off on a new install; models download only once on).
Settings > Lyrics in the Admin dashboard edits all of it through save(). Only values that differ from the defaults are
stored, so a later default change reaches installs that never touched that option. Standard library only.

    python lyrics_settings.py                 print the settings in force
"""
import json
import os
import re
import time
from pathlib import Path

import sonomill.lyrics  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
from sonomill.core.config_lock import lock_config  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

BLOCK = "lyrics"
SWITCHES = {"transcribe_on": "lyrics_transcribe", "similarity_on": "lyrics_similarity"}
ENGINES = ("qwen", "whisper")
DEVICES = ("auto", "cpu", "cuda")

# key -> how the dashboard shows and checks it. Order is the page's order.
EDITABLE = {
    "transcribe_on": {"kind": "bool", "label": "Transcribe lyrics for songs that have none", "default": False},
    "engine": {"kind": "choice", "label": "Engine", "choices": ENGINES, "default": "qwen",
               "help": "Qwen3-ASR is the most accurate on songs with music; Whisper is the fallback."},
    "qwen_model": {"kind": "text", "label": "Qwen3-ASR model", "default": "Qwen/Qwen3-ASR-1.7B",
                   "help": "Qwen/Qwen3-ASR-0.6B is faster on slow CPUs but makes about twice the mistakes."},
    "whisper_model": {"kind": "text", "label": "Whisper model", "default": "large-v3"},
    "device": {"kind": "choice", "label": "Run on", "choices": DEVICES, "default": "auto",
               "help": "auto uses an NVIDIA GPU when there is one, else the CPU."},
    "separate_vocals": {"kind": "bool", "label": "Separate the voice from the music first (Demucs, slower)", "default": False},
    "visible_note": {"kind": "bool", "label": "Show \"transcribed by AI\" as the first lyrics line", "default": True},
    "min_seconds": {"kind": "int", "label": "Shortest song to transcribe (seconds)", "range": (10, 600), "default": 45},
    "max_seconds": {"kind": "int", "label": "Longest song to transcribe (seconds)", "range": (60, 3600), "default": 720},
    "budget_s": {"kind": "int", "label": "Time per night (seconds)", "range": (60, 2100), "default": 1800,
                 "help": "At most 2100: the nightly step is stopped after 40 minutes."},
    "retry_days": {"kind": "int", "label": "Days before a rejected song is tried again", "range": (1, 3650), "default": 90},
    "avoid_window": {"kind": "window", "label": "Never use the Worker between (HH:MM-HH:MM)", "default": "01:00-03:00",
                     "help": "Keeps GPU work away from the nightly cover job. Empty = any time."},
    "similarity_on": {"kind": "bool", "label": "Use lyrics to find similar songs", "default": False},
    "weight": {"kind": "float", "label": "Lyrics share of song similarity in recommendations", "range": (0.0, 0.6), "default": 0.0,
               "help": "0 = lyrics vectors are made but not used yet."},
    "embed_model": {"kind": "text", "label": "Text embedding model", "default": "text-embedding-qwen3-embedding-0.6b",
                    "help": "Name in LM Studio; without LM Studio, Qwen/Qwen3-Embedding-0.6B runs on the CPU."},
}
DEFAULTS = {k: v["default"] for k, v in EDITABLE.items()}
_WINDOW = re.compile(r"^\s*([01]\d|2[0-3]):([0-5]\d)\s*-\s*([01]\d|2[0-3]):([0-5]\d)\s*$")


def _config_path(path=None):
    if path:
        return Path(path)
    import sonopaths
    return Path(sonopaths.CONFIG_FILE)


def _read(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _check(key, value):
    """-> (ok, cleaned value or error text)."""
    spec = EDITABLE.get(key)
    if spec is None:
        return False, "%s is not a lyrics setting" % key
    kind = spec["kind"]
    if kind == "bool":
        if isinstance(value, bool):
            return True, value
        s = str(value).strip().lower()
        if s in ("1", "true", "on", "yes", "0", "false", "off", "no"):
            return True, s in ("1", "true", "on", "yes")
        return False, "%s must be on or off" % spec["label"]
    if kind == "choice":
        if value in spec["choices"]:
            return True, value
        return False, "%s must be one of %s" % (spec["label"], ", ".join(spec["choices"]))
    if kind in ("int", "float"):
        if isinstance(value, bool):
            return False, "%s must be a number" % spec["label"]
        try:
            x = float(value)
        except (TypeError, ValueError):
            return False, "%s must be a number" % spec["label"]
        lo, hi = spec["range"]
        if not lo <= x <= hi:
            return False, "%s must be between %s and %s" % (spec["label"], lo, hi)
        return True, int(round(x)) if kind == "int" else round(x, 3)
    if kind == "window":
        if value == "" or (isinstance(value, str) and _WINDOW.match(value)):
            return True, value.strip() if value else ""
        return False, "%s must look like 01:00-03:00 (or be empty)" % spec["label"]
    if isinstance(value, str) and value.strip() and len(value) <= 200 and "\n" not in value:
        return True, value.strip()
    return False, "%s must be a short name" % spec["label"]


def validate(changes):
    """-> (clean {key: value} of the good changes, [error texts for the rest])."""
    clean, errors = {}, []
    for k, v in (changes or {}).items():
        ok, out = _check(k, v)
        if ok:
            clean[k] = out
        else:
            errors.append(out)
    if "min_seconds" in clean and "max_seconds" in clean and clean["min_seconds"] >= clean["max_seconds"]:
        errors.append("The shortest song must be shorter than the longest song")
        clean.pop("min_seconds")
        clean.pop("max_seconds")
    return clean, errors


def load(path=None):
    """The settings in force: defaults, overlaid by the stored block and the extras switches (bad stored values ignored)."""
    raw = _read(_config_path(path))
    blk = raw.get(BLOCK) if isinstance(raw.get(BLOCK), dict) else {}
    extras = raw.get("extras") if isinstance(raw.get("extras"), dict) else {}
    out = dict(DEFAULTS)
    for k, v in blk.items():
        if k in DEFAULTS and k not in SWITCHES:
            ok, val = _check(k, v)
            if ok:
                out[k] = val
    for k, name in SWITCHES.items():
        env = os.environ.get("SONO_EXTRAS_" + name.upper())
        v = env if env is not None and env.strip() else extras.get(name, False)
        ok, val = _check(k, v)
        out[k] = val if ok else False
    if out["min_seconds"] >= out["max_seconds"]:
        out["min_seconds"], out["max_seconds"] = DEFAULTS["min_seconds"], DEFAULTS["max_seconds"]
    return out


def save(changes, path=None):
    """Store admin changes. Nothing is written when any change is bad. -> (settings in force, [errors])."""
    path = _config_path(path)
    clean, errors = validate(changes)
    if errors:
        return load(path), errors
    if not clean:
        return load(path), []
    cur = load(path)
    lo, hi = clean.get("min_seconds", cur["min_seconds"]), clean.get("max_seconds", cur["max_seconds"])
    if lo >= hi:
        return cur, ["The shortest song (%d s) must be shorter than the longest song (%d s)" % (lo, hi)]
    with lock_config(path):
        raw = _read(path)
        blk = dict(raw.get(BLOCK)) if isinstance(raw.get(BLOCK), dict) else {}
        extras = dict(raw.get("extras")) if isinstance(raw.get("extras"), dict) else {}
        for k, v in clean.items():
            if k in SWITCHES:
                extras[SWITCHES[k]] = v
            elif v == DEFAULTS[k]:
                blk.pop(k, None)
            else:
                blk[k] = v
        raw[BLOCK], raw["extras"] = blk, extras
        if path.exists():
            path.with_name(path.name + ".bak-lyrics-" + time.strftime("%Y%m%d-%H%M%S")).write_bytes(path.read_bytes())
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, path)
    return load(path), []


def in_window(window, now):
    """True when now (a datetime) falls inside "HH:MM-HH:MM" (start included, end not; may wrap midnight)."""
    m = _WINDOW.match(window or "")
    if not m:
        return False
    a, b = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
    t = now.hour * 60 + now.minute
    return a <= t < b if a <= b else (t >= a or t < b)


if __name__ == "__main__":
    print(json.dumps(load(), indent=2))
