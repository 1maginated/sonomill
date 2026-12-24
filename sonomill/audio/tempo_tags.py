r"""tempo_tags.py - Slowed / Sped Up / Nightcore in the Genre field, decided by the song title (9 Dec 2026).

Roadmap item 15 / TODO-02. Owner decisions of 9 Dec 2026 (docs/TEMPO-TAGS.md):
  * the tag values are "Slowed", "Sped Up" and "Nightcore" (config.json "tempo_tags" -> "names" can rename them);
  * the TITLE decides: songid.parse() (the same rules song matching uses) plus a few extra spellings found on the original
    server ("(slow + reverb)", "- Slower & Harder", "( s l o w e d )", small capitals). "Slowed + Reverb" becomes "Slowed".
    Where the title says nothing, a tempo value already in the file (an AI genre guess) is removed (owner, 10 Dec 2026);
    "title_only": false keeps it under the new name instead;
  * a file carries at most ONE tempo value; every other Genre value stays where it was;
  * owner, 11 Dec 2026 (replaces the 9 Dec "tiers stay out" rule): a song whose speed was MEASURED against its original
    also gets its tier next to the family value, "Slowed" and "Slowed (Heavy)", so a filter on either finds it. The
    tier comes from the measured speed (digest\song-tiers.json, songid.TIER_BANDS), never from words like "ultra" in
    the title. No measurement, or measured at normal speed: no tier. "tiers": false keeps tiers out (and removes them).

Safety:
  * Dry run unless --apply. The switch ("enabled": false) makes every run do nothing.
  * Every change is appended to tempo\changes.jsonl (time, song, file, before, after). --undo puts the "before" values
    back on every file whose Genre field is still what this tool wrote, newest first, then sets the log aside.
    Turn the switch off first, or the next nightly run tags the songs again.
  * Holds genre-tagger.lock, like activity_tags.py, so two writers never rewrite one file at the same moment.
  * Reports for the Admin tab: tempo\preview.json (dry run) and tempo\last-run.json (--apply): counts and a few
    example titles, no file paths.

Run:  python -m sonomill.audio.tempo_tags              (dry run)
      python -m sonomill.audio.tempo_tags --apply      (scheduler: nightly, before the activity-tags step)
      python -m sonomill.audio.tempo_tags --undo       (put back what --apply changed)
      python -m sonomill.audio.tempo_tags --nightly    (Windows run-digest.ps1: --apply once tempo\last-run.json exists, else a dry run)
"""
from __future__ import annotations

import sonomill.audio  # noqa: F401,E402  (puts the app folder on the import path)
import argparse
import json
import re
import sys
import time
from pathlib import Path

FAMILIES = ("slowed", "sped", "nightcore")
DEFAULT_NAMES = {"slowed": "Slowed", "sped": "Sped Up", "nightcore": "Nightcore"}
MIX_MODES = ("mixed", "fewer", "none")
DEFAULTS = {"enabled": True, "names": DEFAULT_NAMES, "mixes": "mixed", "fewer_share": 0.25, "own_mix": False,
            "title_only": True, "tiers": True}
# songid.TIER_BANDS names ("slowed, heavy") to the word in the Genre value ("Slowed (Heavy)"). "normal speed" has none.
TIER_WORDS = {"light": "Light", "heavy": "Heavy", "extreme": "Extreme"}
# Values earlier tools wrote (genre-tagger.py STYLE_ALIASES) or people typed, by family. Lower case.
LEGACY = {"slowed + reverb": "slowed", "slowed & reverb": "slowed", "slowed and reverb": "slowed",
          "slowed reverb": "slowed", "slowed": "slowed", "ultra slowed": "slowed", "super slowed": "slowed",
          "sped up": "sped", "sped-up": "sped", "speed up": "sped", "spedup": "sped", "nightcore": "nightcore"}
_NAME_OK = re.compile(r"^[\w&+' .-]{1,40}$", re.U)
# Extra spellings, only inside brackets or after " - ", " | ", " : " ("Slow Dancing in the Dark" is a real title).
_SEGMENTS = re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]|\s[-|:–—]\s(.*)$")
# "slow" alone after a dash is often the song's own name ("ODETARI - YOU'RE TOO SLOW", preview 10 Dec 2026), so the extra
# spellings need an edit word with it: "slow + reverb", "slower & harder", "slow version".
_EXTRA_SLOW = re.compile(r"\bslower\b|\bslow(?:ed)?\s*(?:[+&x]|and\b|reverb|version|ver\b|edit\b|down\b|mix\b)")
# Small capitals that Unicode folding leaves alone ("ᴠɪꜱɪᴏɴ (ꜱʟᴏᴡᴇᴅ)", preview 10 Dec 2026).
_SMALL_CAPS = str.maketrans("ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘʀꜱᴛᴜᴠᴡʏᴢ", "abcdefghijklmnoprstuvwyz")
_SPACED = re.compile(r"(?<!\S)(?:\w ){3,}\w(?!\S)")
EXAMPLES = 15


# ---------------------------------------------------------------- settings
def settings(cfg):
    """config.json "tempo_tags" with defaults; bad values fall back, never raise."""
    raw = (cfg or {}).get("tempo_tags") if isinstance(cfg, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    names = dict(DEFAULT_NAMES)
    for fam, v in (raw.get("names") or {}).items() if isinstance(raw.get("names"), dict) else ():
        v = str(v or "").strip()
        if fam in names and _NAME_OK.match(v):
            names[fam] = v
    mode = str(raw.get("mixes") or "mixed").lower()
    try:
        share = max(0.05, min(0.9, float(raw.get("fewer_share", DEFAULTS["fewer_share"]))))
    except (TypeError, ValueError):
        share = DEFAULTS["fewer_share"]
    return {"enabled": bool(raw.get("enabled", True)), "names": names, "mixes": mode if mode in MIX_MODES else "mixed",
            "fewer_share": share, "own_mix": bool(raw.get("own_mix", False)),
            "title_only": bool(raw.get("title_only", True)), "tiers": bool(raw.get("tiers", True))}


def tempo_values(st):
    """{lower-case Genre value: family} for every value this tool owns: the configured names and the legacy spellings."""
    out = dict(LEGACY)
    out.update({v.casefold(): fam for fam, v in st["names"].items()})
    # tier values under the configured names and the default ones, so renaming a family also renames its tiers
    for names in (DEFAULT_NAMES, st["names"]):
        out.update({tier_value(v, w).casefold(): fam for fam, v in names.items() for w in TIER_WORDS.values()})
    return out


def tier_value(name, word):
    """The Genre value for a tier: tier_value("Slowed", "Heavy") -> "Slowed (Heavy)"."""
    return "%s (%s)" % (name, word)


def tier_for(stem, fam, tiers):
    """'Light' | 'Heavy' | 'Extreme' | '' for a song (file stem) whose title says family fam, from the measured speeds
    in tiers ({stem: {"speed", "family"}}, songid.load_tiers()). Only a measurement of the same family counts."""
    from sonomill.tags import songid
    t = (tiers or {}).get(stem) or {}
    if not fam or t.get("family") != fam:
        return ""
    try:
        speed = float(t.get("speed"))
    except (TypeError, ValueError):
        return ""
    band = songid.tempo_tier(fam, speed)
    return TIER_WORDS.get(band.split(", ")[-1], "") if ", " in band else ""


def is_tagged(genres, st):
    vals = tempo_values(st)
    return any(str(g).casefold() in vals for g in genres or ())


# ---------------------------------------------------------------- the title
def family(title, artist=""):
    """'slowed' | 'sped' | 'nightcore' | None, from the title (and artist) words."""
    from sonomill.tags import songid
    title, artist = _plain(title), _plain(artist)
    fam = songid.parse(title, artist)["tempo"]
    if fam in FAMILIES:
        return fam
    text = songid.fold(title or "")
    for a, b in _SEGMENTS.findall(text):
        if _EXTRA_SLOW.search(a or b):
            return "slowed"
    return None


def _plain(s):
    """Small capitals to letters and spaced-out words ("s l o w e d") joined, before the title rules read it."""
    s = (s or "").translate(_SMALL_CAPS)
    return _SPACED.sub(lambda m: m.group(0).replace(" ", ""), s)


def target_genres(genres, fam, st, tier=""):
    """The Genre list this song should have: other values untouched, then one tempo value from the title, or none,
    then its measured tier ("Slowed (Heavy)") when there is one and "tiers" is on.
    "title_only": false keeps the family of the first tempo value already in the file when the title says nothing
    (owner, 10 Dec 2026: default true, because those were mostly wrong AI guesses)."""
    vals = tempo_values(st)
    rest = [g for g in genres if str(g).casefold() not in vals]
    if fam is None and not st.get("title_only", True):
        fam = next((vals[str(g).casefold()] for g in genres if str(g).casefold() in vals), None)
    if not fam:
        return rest
    tier = tier if st.get("tiers", True) and tier in TIER_WORDS.values() else ""
    return rest + [st["names"][fam]] + ([tier_value(st["names"][fam], tier)] if tier else [])


# ---------------------------------------------------------------- tags
def read_tags(path):
    from sonomill.tags import formats   # 17 Dec 2026 (48b)
    return formats.read(path)


def write_genres(path, genres):
    from sonomill.tags import activity_tags
    activity_tags.write_genres(path, genres)


def _key(path):
    from sonomill.core import songkey   # an MP3 keeps its file name as before; other formats get songkey's key (48a)
    return songkey.of(path)


# ---------------------------------------------------------------- whole run
def plan(files, st, tiers=None):
    """files: [song paths] -> (changes [{id, file, title, before, after, why}], counts {name: songs}, renamed n,
    tier counts {"Slowed (Heavy)": songs}). tiers: measured speeds by file stem (songid.load_tiers())."""
    vals = tempo_values(st)
    changes, counts, renamed, tier_counts = [], {v: 0 for v in st["names"].values()}, 0, {}
    for path in files:
        try:
            t = read_tags(path)
        except Exception:
            continue
        fam = family(t["title"], t["artist"])
        tier = tier_for(_key(path), fam, tiers)
        want = target_genres(t["genre"], fam, st, tier)
        name = next((g for g in want if g in counts), None)
        if name:
            counts[name] += 1
            tv = want[-1] if want[-1] != name else None
            if tv:
                tier_counts[tv] = tier_counts.get(tv, 0) + 1
        if want == t["genre"]:
            continue
        had = [vals[g.casefold()] for g in t["genre"] if g.casefold() in vals]
        if fam is None and not name:
            why = "not in the title"
        elif name and name in t["genre"] and [g for g in want if g not in t["genre"]] and \
                all(vals.get(g.casefold()) == fam for g in t["genre"] if g.casefold() in vals):
            why = "measured tier"
        elif fam is None or (had and had[0] == fam):
            why = "renamed"
            renamed += 1
        elif had:
            why = "title disagrees"
        else:
            why = "added from title"
        changes.append({"id": _key(path), "file": str(path), "title": t["title"], "before": t["genre"],
                        "after": want, "why": why})
    return changes, counts, renamed, tier_counts


def _undo(folder, log):
    log_f = folder / "changes.jsonl"
    try:
        rows = [json.loads(l) for l in log_f.read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        log("nothing to undo (no tempo\\changes.jsonl)")
        return 0
    done = 0
    for r in reversed(rows):
        try:
            have = read_tags(r["file"])["genre"]
        except Exception as e:
            log("could not read %s: %s" % (r.get("file"), e))
            continue
        if have != r["after"]:
            log("%s: Genre changed since; left as it is" % r.get("id"))
            continue
        try:
            write_genres(r["file"], r["before"])
            done += 1
        except Exception as e:
            log("could not write %s: %s" % (r.get("file"), e))
    log_f.replace(folder / ("changes-undone-%d.jsonl" % int(time.time())))
    log("undo: %d file(s) put back. Turn the switch off, or the next run tags them again." % done)
    return done


def _run(cfg, lib, folder, apply, undo, log, tiers=None):
    """-> the report dict (also written to preview.json / last-run.json). lib: the library folder.
    tiers: measured speeds by file stem; None reads digest\\song-tiers.json (songid.load_tiers())."""
    folder = Path(folder)
    if undo:
        folder.mkdir(parents=True, exist_ok=True)
        return {"undone": _undo(folder, log)}
    st = settings(cfg)
    from sonomill.tags import formats   # roadmap 48a (18 Dec 2026): every format, not only MP3
    files = formats.audio_files(lib)
    if not st["enabled"]:
        log("tempo tags are off (Admin > Library > Overview); nothing changed")
        return {"time": int(time.time()), "enabled": False, "applied": False, "library": len(files), "changes": 0}
    if tiers is None and st["tiers"]:
        try:
            from sonomill.tags import songid
            tiers = songid.load_tiers()
        except Exception as e:
            log("measured tiers not read (%s); songs get no tier this run" % e)
            tiers = {}
    from sonomill.tags import ownership   # roadmap 48c: songs Sonomill didn't add are written only when the switch is on
    may_write = ownership.writable_filter(lib)
    changes, counts, renamed, tier_counts = plan(files, st, tiers)
    alone = sum(1 for ch in changes if not may_write(ch["file"]))
    changes = [ch for ch in changes if may_write(ch["file"])]
    if alone:
        log(ownership.note(alone))
    written = []
    if apply:
        for ch in changes:
            try:
                write_genres(ch["file"], ch["after"])
                written.append(ch)
            except Exception as e:
                log("could not write %s: %s" % (ch["file"], e))
        if written:
            folder.mkdir(parents=True, exist_ok=True)
            with open(folder / "changes.jsonl", "a", encoding="utf-8") as f:
                for ch in written:
                    f.write(json.dumps({"ts": int(time.time()), **{k: ch[k] for k in ("id", "file", "before", "after", "why")}},
                                       ensure_ascii=False) + "\n")
    examples = {}
    for ch in changes:
        lst = examples.setdefault(ch["why"], [])
        if len(lst) < EXAMPLES:
            lst.append({"title": ch["title"], "before": ch["before"], "after": ch["after"]})
    why = {}
    for ch in changes:
        why[ch["why"]] = why.get(ch["why"], 0) + 1
    rep = {"time": int(time.time()), "enabled": True, "applied": bool(apply), "library": len(files),
           "changes": len(written) if apply else len(changes), "counts": counts, "tiers": tier_counts,
           "renamed": renamed, "why": why, "left_alone": alone,
           "examples": examples}
    try:
        from sonomill.core import durable
        folder.mkdir(parents=True, exist_ok=True)
        durable.atomic_write_json(str(folder / ("last-run.json" if apply else "preview.json")), rep)
    except Exception as e:
        log("report not written (%s)" % e)
    log("tempo tags: %s %d file(s) (%s); songs per tag: %s" % (
        "changed" if apply else "would change", rep["changes"], ", ".join("%s %d" % kv for kv in sorted(why.items())) or "none",
        ", ".join("%s %d" % kv for kv in counts.items())))
    return rep


def run(apply=False, undo=False, as_json=False, log=print, nightly=False):
    from sonomill.tags import activity_tags
    from sonomill.mixes import plan as mixplan
    import sonopaths as sp
    if nightly:
        apply = activity_tags.nightly_apply(sp.NAV / "tempo", "tempo tags", "python -m sonomill.audio.tempo_tags --apply", log)
    lock = sp.NAV / "genre-tagger.lock"
    writes = apply or undo
    if writes and not activity_tags.take_lock(lock, log=log):
        return 0
    try:
        rep = _run(mixplan.read_config(sp.CONFIG_FILE), sp.LIB, sp.NAV / "tempo", apply, undo, log)
    finally:
        if writes:
            try:
                lock.unlink()
            except OSError:
                pass
    if as_json:
        print(json.dumps(rep, indent=1, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Slowed / Sped Up / Nightcore in the Genre field, from song titles.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="write the Genre field (default: dry run)")
    g.add_argument("--undo", action="store_true", help="put back what --apply changed")
    g.add_argument("--nightly", action="store_true",
                   help="write only after one --apply by hand (tempo\\last-run.json); a dry run until then")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    return run(a.apply, a.undo, a.json, nightly=a.nightly)


if __name__ == "__main__":
    sys.exit(main())
