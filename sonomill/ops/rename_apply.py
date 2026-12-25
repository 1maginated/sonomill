r"""Rename songs from their tags, with undo (roadmap 48g step 3, 18 Dec 2026). docs/designs/rename-48g.md.

Moves the songs that digest/rename-preview.json (sonomill/ops/rename_plan.py) marks "move", and only those:

    python -m sonomill.ops.rename_apply --apply     rename what the preview lists (refuses while the 48c switch is off)
    python -m sonomill.ops.rename_apply --undo      put the last rename back

Library > Tidy names (dashboard/panels/tidy_names.py) runs both, each after the owner says yes.

How a rename runs:
  * The 48c switch ("Write tags into songs Sonomill didn't add", ownership.write_others) must be on: renaming touches files Sonomill
    didn't add, the same as writing their tags.
  * Each song from the preview is checked again: it must still be where the preview saw it, and nothing may be at its
    new path unless that file moves away in the same run. A song that fails a check stays and is listed as skipped.
  * digest/rename-undo-<time>.json is written before the first move, with every old, new and in-between path, so an
    undo works even after a run that stopped half way.
  * songkey.pin() records each move before the files move, so a renamed song keeps its key, and with it its plays,
    tags, vectors, mixes and collections (step 2).
  * Files move in two passes, first to a hidden name in their own folder, then to the new path, so a chain (A to B
    while B moves to C), a swap and a change of letter case all work on Windows too. A lyrics, text or cue file with
    the song's name moves with it. Folders left empty are removed (undo makes them again).
  * No tag is written. Navidrome keeps plays, ratings and playlist places for a moved file whose tags don't change in
    the same scan; its folder watcher sees the moves within seconds.
  * Playlist files (.m3u, .m3u8) in the library name songs by path, so their lines are pointed at the new paths
    (sonomill/ops/list_paths.py, 22 Dec 2026): Navidrome would drop a renamed song from such a playlist otherwise.
  * Listeners' own libraries and shared collections that hold a renamed song get its new name in the same step, and
    the old name goes, so the song isn't there twice (accounts/library.py follow).
Undo moves every song of the newest rename back, the same way, and pins each key back.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import sonomill.tags  # noqa: F401  (puts the app folder on the import path)
from sonomill.core import songkey
import sonopaths
from sonomill.ops import list_paths, rename_plan
from sonomill.tags import ownership
from sonomill.core.durable import replace_retry

TMP_PREFIX = ".sonomill-rename-"
UNDO_PREFIX = "rename-undo-"


def undo_files(digest) -> list:
    """Undo files, newest first."""
    d = Path(digest)
    return sorted(d.glob(UNDO_PREFIX + "*.json"), key=lambda p: p.name, reverse=True) if d.is_dir() else []


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    replace_retry(tmp, path)


def _prune(folder: Path, lib: Path) -> None:
    """Remove folder and its parents while they are empty and inside the library (never the library itself)."""
    lib = lib.resolve()
    f = folder
    while True:
        try:
            if f.resolve() == lib or lib not in f.resolve().parents:
                return
            f.rmdir()               # fails when not empty, which ends the walk
        except OSError:
            return
        f = f.parent


def _moves(entry) -> list:
    """[(from, to)] for the song and the files that move with it, all library-relative."""
    return [(entry["from"], entry["to"])] + [tuple(w) for w in entry.get("with", [])]


def _two_pass(lib: Path, entries, back=False, move=os.replace) -> tuple:
    """Move each entry from "from" to "to" (back=True: the other way) through its hidden name. Returns (done, skipped)
    where skipped is [(entry, why)]. An entry whose first pass fails stays where it was."""
    src_k, dst_k = ("to", "from") if back else ("from", "to")
    staged, skipped = [], []
    for e in entries:
        pairs = [(b, a) if back else (a, b) for a, b in _moves(e)]
        where = []
        try:
            for i, (src, _dst) in enumerate(pairs):
                s = lib / src
                if back and not s.exists() and i < len(e.get("tmp", [])) and (lib / e["tmp"][i]).exists():
                    s = lib / e["tmp"][i]      # a run that stopped between the two passes
                (lib / e["tmp"][i]).parent.mkdir(parents=True, exist_ok=True)   # undo: the old folder may be gone
                move(s, lib / e["tmp"][i])
                where.append(i)
        except OSError as err:
            for i in reversed(where):          # put back what this entry already staged
                try:
                    move(lib / e["tmp"][i], lib / pairs[i][0])
                except OSError:
                    pass
            skipped.append((e, "couldn't move %s: %s" % (e[src_k], err.strerror or err)))
            continue
        staged.append((e, pairs))
    done = []
    for e, pairs in staged:
        moved = []
        try:
            for i, (_src, dst) in enumerate(pairs):
                d = lib / dst
                d.parent.mkdir(parents=True, exist_ok=True)
                move(lib / e["tmp"][i], d)
                moved.append(i)
        except OSError as err:
            for i in reversed(moved):
                try:
                    move(lib / pairs[i][1], lib / e["tmp"][i])
                except OSError:
                    pass
            for i in range(len(pairs)):
                try:
                    move(lib / e["tmp"][i], lib / pairs[i][0])
                except OSError:
                    pass
            skipped.append((e, "couldn't move %s to %s: %s" % (e[src_k], e[dst_k], err.strerror or err)))
            continue
        done.append(e)
    for e in done:
        _prune((lib / e[src_k]).parent, lib)
    return done, skipped


def check(lib, rows) -> tuple:
    """(entries to move, skipped [{from, why}]) from the preview's rows, checked against the library as it is now."""
    lib = Path(lib)
    rows = [r for r in rows if isinstance(r, dict) and r.get("status") == "move" and r.get("from") and r.get("to")]
    leaving = {r["from"].lower() for r in rows}
    entries, skipped, taken = [], [], set()
    for n, r in enumerate(rows):
        src, dst = r["from"], r["to"]
        bad = None
        if ownership.is_sonomills(src) or ownership.is_sonomills(dst) or ".." in Path(dst).parts or Path(dst).is_absolute():
            bad = "inside one of Sonomill's own folders"
        elif not (lib / src).is_file():
            bad = "no longer where the preview saw it"
        elif dst.lower() in taken:
            bad = "another song takes this path"
        elif (lib / dst).exists() and dst.lower() not in leaving:
            bad = "a file is already at the new path"
        side = []
        if not bad:
            stem = dst.rsplit(".", 1)[0] if "." in dst.rsplit("/", 1)[-1] else dst
            for w in r.get("with") or []:
                to = stem + Path(w).suffix
                if (lib / w).is_file() and not ((lib / to).exists() and to.lower() not in leaving):
                    side.append([w, to])
        if bad:
            skipped.append({"from": src, "why": bad})
            continue
        taken.add(dst.lower())
        all_moves = [(src, dst)] + [tuple(s) for s in side]
        tmp = [str(Path(a).parent / ("%s%d-%d%s" % (TMP_PREFIX, n, i, Path(a).suffix))).replace("\\", "/")
               for i, (a, _b) in enumerate(all_moves)]
        entries.append({"from": src, "to": dst, "with": side, "tmp": tmp, "key": r.get("old_key", "")})
    return entries, skipped


def apply(lib, preview: dict, digest, clock=time.time, move=os.replace, pin=songkey.pin) -> dict:
    """Rename what the preview lists. Returns {"moved", "skipped": [{from, why}], "undo": file name}."""
    lib = Path(lib)
    entries, skipped = check(lib, preview.get("rows") or [])
    if not entries:
        return {"moved": 0, "skipped": skipped, "undo": ""}
    at = int(clock())
    undo = Path(digest) / ("%s%s.json" % (UNDO_PREFIX, time.strftime("%Y%m%d-%H%M%S", time.localtime(at))))
    record = {"at": at, "status": "running", "template": preview.get("template", ""), "library": str(lib), "moves": entries}
    _write(undo, record)
    pin({str(lib / e["from"]): str(lib / e["to"]) for e in entries}, str(lib))
    done, failed = _two_pass(lib, entries, move=move)
    if failed:
        pin({str(lib / e["to"]): str(lib / e["from"]) for e, _ in failed}, str(lib))   # their keys stay as they were
    ok = {id(e) for e in done}
    for e in entries:
        e["moved"] = id(e) in ok
    skipped += [{"from": e["from"], "why": why} for e, why in failed]
    list_paths.repoint(lib, {e["from"]: e["to"] for e in done})      # playlist files name songs by path (22 Dec 2026)
    list_paths.mirrors_follow(lib, dict(m for e in done for m in _moves(e)))
    record.update(status="done", moved=len(done), skipped=skipped)
    _write(undo, record)
    return {"moved": len(done), "skipped": skipped, "undo": undo.name}


def undo(lib, digest, clock=time.time, move=os.replace, pin=songkey.pin) -> dict:
    """Move every song of the newest rename that isn't undone yet back. Returns {"moved", "skipped", "undo"}."""
    lib = Path(lib)
    for f in undo_files(digest):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or rec.get("status") == "undone":
            continue
        entries = [e for e in rec.get("moves") or [] if e.get("moved", True)]
        here, skipped = [], []
        for e in entries:
            at_new = (lib / e["to"]).exists() or (lib / e["tmp"][0]).exists()
            if not at_new:
                continue                               # never moved, or moved away by hand: nothing to put back
            if (lib / e["from"]).exists() and e["from"].lower() not in {x["to"].lower() for x in entries}:
                skipped.append({"from": e["to"], "why": "a file is already at the old path"})
                continue
            here.append(e)
        pin({str(lib / e["to"]): str(lib / e["from"]) for e in rec.get("moves") or []}, str(lib))
        done, failed = _two_pass(lib, here, back=True, move=move)
        if failed:
            pin({str(lib / e["from"]): str(lib / e["to"]) for e, _ in failed}, str(lib))
        skipped += [{"from": e["to"], "why": why} for e, why in failed]
        list_paths.repoint(lib, {e["to"]: e["from"] for e in done})
        list_paths.mirrors_follow(lib, {b: a for e in done for a, b in _moves(e)})
        rec.update(status="undone", undone_at=int(clock()), undone=len(done), undo_skipped=skipped)
        _write(f, rec)
        return {"moved": len(done), "skipped": skipped, "undo": f.name}
    return {"moved": 0, "skipped": [], "undo": ""}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Rename songs Sonomill didn't add from their tags, or undo the last rename.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", action="store_true", help="rename what digest/rename-preview.json lists")
    g.add_argument("--undo", action="store_true", help="put the last rename back")
    a = ap.parse_args(argv)
    if a.undo:
        res = undo(sonopaths.LIB, sonopaths.DIGEST)
        print("undo %s: %d songs back where they were, %d skipped" % (res["undo"] or "(nothing to undo)", res["moved"], len(res["skipped"])))
    else:
        if not ownership.write_others():
            print("Renaming is off: turn on \"Write tags into songs Sonomill didn't add\" (Library > Overview) first.")
            return 2
        try:
            preview = json.loads(Path(rename_plan.OUT_JSON).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print("No rename preview yet: run python -m sonomill.ops.rename_plan first.")
            return 1
        res = apply(sonopaths.LIB, preview, sonopaths.DIGEST)
        print("renamed %d songs, %d skipped%s" % (res["moved"], len(res["skipped"]), "; undo file " + res["undo"] if res["undo"] else ""))
    for s in res["skipped"][:50]:
        print("  skipped %s: %s" % (s["from"], s["why"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
