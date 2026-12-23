r"""Rename and sort files from their tags: the preview (roadmap 48g step 1, 18 Dec 2026). Read-only.

48g is opt-in and off by default: it tidies the folder and file names of songs the person brought with them, from
their tags, with a preview first and an undo. This first step only writes the preview, so the owner can see what a
rename would do before anything moves:

    python -m sonomill.ops.rename_plan [--template "{albumartist}/{album}/{disc}{track} {title}"]

writes digest/rename-preview.json and digest/rename-preview.md. Nothing in the library is touched.

What it plans, for every audio file outside Sonomill's own folders (ownership.is_sonomills; Sonomill's songs are named
by their id, which is their song key, and never move):

  * the new path inside the library, from the template. Fields: {artist}, {albumartist} (the artist when empty),
    {album}, {title}, {track} (two digits, "01"), {disc} ("2-" when the song is on disc 2 or later,
    else empty), {year}. A song with no album uses the template's last part only, under "{albumartist}/Singles/".
  * names that work on Windows, macOS and Linux: \ / : * ? " < > | and control characters become "_", trailing dots
    and spaces go, reserved Windows names (CON, NUL, COM1...) get "_" after them, each folder or file name is cut to
    100 characters.
  * the files that move with a song: a lyrics file or any other file with the same name and another extension
    (".lrc", ".txt", ".cue").
  * the song key before and after (songkey.of). For an MP3 the key is its file name, and for other formats a hash of
    its path, so a rename changes it. Step 2 pins the old key to the new path (songkey) so the song keeps its plays,
    tags and mixes.

Each row gets one status:
    move       the file would move
    same       already where the template puts it
    no_tags    no title or no artist: left where it is
    clash      two songs would get the same path, a file the plan doesn't move is already there, or the path is inside
               one of Sonomill's folders: left where it is
    too_long   the new path is longer than Windows allows (240 characters with the library folder): left where it is

Navidrome keeps a moved song's plays, rating, star and playlist places when the file moves and its tags don't change in
the same scan (navidrome.org, "Missing files"); step 2 therefore never writes tags and renames in one run.
Standard library, plus mutagen when the file's tags are read.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import sonomill.tags  # noqa: F401  (puts the app folder on the import path)
from sonomill.core import songkey
import sonopaths
from sonomill.tags import formats, ownership
from sonomill.core.durable import replace_retry

TEMPLATE = "{albumartist}/{album}/{disc}{track} {title}"
SINGLES = "Singles"
PART_MAX = 100
PATH_MAX = 240
SIDECARS = (".lrc", ".txt", ".cue")
STATUSES = ("move", "same", "no_tags", "clash", "too_long")
FIELDS = ("artist", "albumartist", "album", "title", "track", "disc", "year")
_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_RESERVED = {"con", "prn", "aux", "nul"} | {"com%d" % i for i in range(1, 10)} | {"lpt%d" % i for i in range(1, 10)}
OUT_JSON = sonopaths.DIGEST / "rename-preview.json"
OUT_MD = sonopaths.DIGEST / "rename-preview.md"


def _num(value) -> int:
    """The first number in "3", "3/12" or "03": 0 when there is none."""
    m = re.match(r"\s*(\d+)", str(value or ""))
    return int(m.group(1)) if m else 0


def tags_of(path) -> dict:
    """{field: text} for the template's fields, from mutagen's easy tags (ID3, Vorbis comments and MP4 alike)."""
    out = dict.fromkeys(FIELDS, "")
    try:
        import mutagen
        f = mutagen.File(str(path), easy=True)
    except Exception:
        return out
    if f is None or not f.tags:
        return out

    def first(*keys):
        for k in keys:
            v = f.tags.get(k)
            if v:
                return str(v[0]).strip()
        return ""
    out.update(artist=first("artist"), albumartist=first("albumartist"), album=first("album"), title=first("title"),
               track=first("tracknumber"), disc=first("discnumber"), year=first("date", "year")[:4])
    return out


def clean(part) -> str:
    """One folder or file name that every system can hold."""
    s = _BAD.sub("_", str(part)).strip()
    s = s.rstrip(". ")
    if len(s) > PART_MAX:
        s = s[:PART_MAX].rstrip(". ")
    if s.split(".")[0].lower() in _RESERVED:
        s += "_"
    return s


def target(tags: dict, ext: str, template: str = TEMPLATE) -> str:
    """The library-relative path the template gives, or "" when the song has no title or no artist."""
    artist = tags.get("artist", "").strip()
    title = tags.get("title", "").strip()
    if not artist or not title:
        return ""
    track = _num(tags.get("track"))
    disc = _num(tags.get("disc"))
    values = {
        "artist": artist,
        "albumartist": tags.get("albumartist", "").strip() or artist,
        "album": tags.get("album", "").strip(),
        "title": title,
        "track": "%02d" % track if track else "",
        "disc": "%d-" % disc if disc > 1 else "",
        "year": tags.get("year", "").strip(),
    }
    parts = [p for p in template.replace("\\", "/").split("/") if p.strip()]
    if not values["album"] and len(parts) > 1:
        parts = ["{albumartist}", SINGLES, parts[-1]]
    out = []
    for p in parts:
        try:
            text = p.format(**values)
        except (KeyError, IndexError, ValueError):
            text = p
        text = re.sub(r"\s+", " ", text).strip(" -")
        text = clean(text)
        if text:
            out.append(text)
    if not out:
        return ""
    return "/".join(out) + ext.lower()


def sidecars(path) -> list:
    """Files next to the song with the same name and another extension, moved along with it."""
    p = Path(path)
    out = []
    for ext in SIDECARS:
        for cand in (p.with_suffix(ext), p.with_suffix(ext.upper())):
            if cand.is_file() and cand not in out:
                out.append(cand)
    return out


def plan(lib, template: str = TEMPLATE, read=None, files=None, clock=time.time) -> dict:
    """The preview: {"at", "template", "files", "counts", "rows": [{status, from, to, old_key, new_key, with, detail}]}."""
    read = read or tags_of
    lib = Path(lib)
    base_len = len(str(lib)) + 1
    rows = []
    for p in (files if files is not None else formats.audio_files(lib)):
        p = Path(p)
        try:
            rel = p.relative_to(lib).as_posix()
        except ValueError:
            continue
        if ownership.is_sonomills(rel):
            continue
        to = target(read(p), p.suffix, template)
        row = {"from": rel, "to": to, "old_key": songkey.of(rel, str(lib)), "new_key": "",
               "with": [s.relative_to(lib).as_posix() for s in sidecars(p)], "detail": ""}
        if not to:
            row.update(status="no_tags", to="", detail="no title or no artist")
        elif to == rel:
            row.update(status="same", new_key=row["old_key"])
        elif ownership.is_sonomills(to):
            row.update(status="clash", detail="the path would be inside one of Sonomill's own folders")
        elif base_len + len(to) > PATH_MAX:
            row.update(status="too_long", detail="%d characters with the library folder" % (base_len + len(to)))
        else:
            row.update(status="move", new_key=songkey.of(to, str(lib)))
        rows.append(row)

    # Clashes: two moves to one path (case does not matter, as on Windows and macOS), or a move onto a file that stays.
    staying = {r["from"].lower() for r in rows if r["status"] != "move"}
    listed = {r["from"].lower() for r in rows}
    by_target = {}
    for r in rows:
        if r["status"] == "move":
            by_target.setdefault(r["to"].lower(), []).append(r)
    for key, group in by_target.items():
        if len(group) > 1:
            for r in group:
                r.update(status="clash", new_key="", detail="%d songs would get this path" % len(group))
        elif key in staying or ((lib / group[0]["to"]).exists() and key not in listed):
            group[0].update(status="clash", new_key="", detail="a file that isn't moving is already there")

    counts = dict.fromkeys(STATUSES, 0)
    for r in rows:
        counts[r["status"]] += 1
    rows.sort(key=lambda r: (STATUSES.index(r["status"]), r["from"].lower()))
    return {"at": int(clock()), "template": template, "files": len(rows), "counts": counts, "rows": rows}


def markdown(rep: dict, limit: int = 200) -> str:
    c = rep["counts"]
    lines = ["# Rename preview", "",
             "Nothing has moved. This is what renaming songs Sonomill didn't add from their tags would do, with the "
             "template `%s`." % rep["template"], "",
             "- Would move: %d" % c["move"],
             "- Already in place: %d" % c["same"],
             "- Left where they are, no title or artist: %d" % c["no_tags"],
             "- Left where they are, same path as another song: %d" % c["clash"],
             "- Left where they are, path too long for Windows: %d" % c["too_long"], ""]
    shown = [r for r in rep["rows"] if r["status"] != "same"]
    if shown:
        lines += ["| | From | To |", "|---|---|---|"]
        for r in shown[:limit]:
            to = r["to"] or "(stays)"
            note = r["status"] + (": " + r["detail"] if r["detail"] else "")
            lines.append("| %s | %s | %s |" % (note, r["from"].replace("|", "\\|"), to.replace("|", "\\|")))
        if len(shown) > limit:
            lines += ["", "%d more in rename-preview.json." % (len(shown) - limit)]
    return "\n".join(lines) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    replace_retry(tmp, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Preview renaming songs Sonomill didn't add from their tags. Read-only.")
    ap.add_argument("--template", default=TEMPLATE)
    a = ap.parse_args(argv)
    rep = plan(sonopaths.LIB, a.template)
    _write(OUT_JSON, json.dumps(rep, indent=1))
    _write(OUT_MD, markdown(rep))
    c = rep["counts"]
    print("rename preview: %d songs, %d would move, %d clash, %d no tags, %d too long -> %s"
          % (rep["files"], c["move"], c["clash"], c["no_tags"], c["too_long"], OUT_MD))
    return 0


if __name__ == "__main__":
    sys.exit(main())
