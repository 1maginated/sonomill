r"""health_fix.py - the first fix on Library > Health (roadmap 48f step 3, 18 Dec 2026): keep one copy, with an undo.

A "copies" item on the health report is two or more files with the same audio. The admin picks the one to keep; the
others move out of the library to <music>\duplicates-quarantine\<run>\<their library path>, where Navidrome doesn't
look, and a record of every move is written to digest\health-fixes\<run>.json. Undo moves them back to where they
were, if nothing has taken their place since.

Before anything moves, each file is checked again: it must still be in the library, still have the same audio as the
one kept (the scan may be old), and not be one of Sonomill's own songs (those live in more than one folder under one
key and Sonomill's lists point at them; keep one of them instead). A lyrics or picture file with the same name moves
with its song. Nothing is deleted.

Navidrome forgets plays, stars and playlist places of a file that leaves the library; the page says so before it asks.

  python -m sonomill.ops.health_fix list           the recent fixes and whether each can be undone
  python -m sonomill.ops.health_fix undo [RUN]     put a fix back (the newest one by default)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sonomill.core import durable  # noqa: E402
from sonomill.ops import library_health as LH  # noqa: E402
from sonomill.tags import ownership  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

QUAR_NAME = "duplicates-quarantine"
SIDE_EXTS = (".lrc", ".txt", ".jpg", ".jpeg", ".png", ".webp")
KEEP_RUNS = 50


def _paths():
    import sonopaths
    return Path(sonopaths.LIB), Path(sonopaths.MUSIC), Path(sonopaths.DIGEST)


def runs_dir(digest) -> Path:
    return Path(digest) / "health-fixes"


def _inside(lib, rel):
    """The absolute path of library path rel, or None when rel is empty, absolute or climbs out of the library."""
    if not isinstance(rel, str) or not rel.strip():
        return None
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts or ".." in parts or os.path.isabs(rel) or ":" in parts[0]:
        return None
    return Path(lib).joinpath(*parts)


def _sidecars(audio: Path):
    """Files beside a song that belong to it alone: same name, a lyrics or picture extension."""
    out = []
    for ext in SIDE_EXTS:
        for cand in (audio.with_suffix(ext), audio.with_suffix(ext.upper())):
            if cand.is_file() and cand not in out:
                out.append(cand)
    return out


def _write(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    replace_retry(tmp, path)


def _run_id(clock):
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(clock()))


def new_run(digest, clock=time.time):
    """(run id, its record file) for a fix that starts now; a second one in the same second gets "-2"."""
    run = _run_id(clock)
    record_file = runs_dir(digest) / (run + ".json")
    n = 1
    while record_file.exists():
        n += 1
        record_file = runs_dir(digest) / ("%s-%d.json" % (run, n))
    return record_file.stem, record_file


def keep_one(item, keep, lib, music, digest, move=durable.move_into_place, clock=time.time):
    """Move every file of a "copies" item but `keep` out of the library. -> {"ok", "moved", "skipped", "run", "message"}.
    Raises ValueError (with a sentence for the page) when the request can't be done at all."""
    lib, music, digest = Path(lib), Path(music), Path(digest)
    if not isinstance(item, dict) or item.get("kind") != "copies":
        raise ValueError("Only copies of the same audio can be fixed this way.")
    paths = [p for p in item.get("paths") or [] if isinstance(p, str)]
    if keep not in paths:
        raise ValueError("Pick the copy to keep from this item.")
    keep_abs = _inside(lib, keep)
    if keep_abs is None or not keep_abs.is_file():
        raise ValueError("The copy to keep is no longer at %s. Scan again." % keep)
    others = [p for p in paths if p != keep]
    own = [p for p in others if ownership.is_sonomills(p)]
    if own:
        raise ValueError("%s is one of Sonomill's own songs, so it stays. Keep it and move the others instead."
                         % own[0])
    keep_hash = LH.audio_digest(keep_abs)
    run, record_file = new_run(digest, clock)
    dest_root = music / QUAR_NAME / run
    moves, skipped = [], []
    record = {"run": run, "at": int(clock()), "item": item.get("id"), "kept": keep, "status": "done", "moves": moves}
    for rel in others:
        src = _inside(lib, rel)
        if src is None or not src.is_file():
            skipped.append({"path": rel, "why": "not in the library any more"})
            continue
        try:
            if LH.audio_digest(src) != keep_hash:
                skipped.append({"path": rel, "why": "its audio is no longer the same as the copy kept"})
                continue
        except OSError as e:
            skipped.append({"path": rel, "why": "can't be read (%s)" % (e.strerror or e)})
            continue
        group = [src] + _sidecars(src)
        done = []
        try:
            for f in group:
                to = dest_root / f.relative_to(lib)
                to.parent.mkdir(parents=True, exist_ok=True)
                move(str(f), str(to))
                done.append({"from": f.relative_to(lib).as_posix(), "to": str(to)})
        except OSError as e:
            for d in reversed(done):        # put back what this song already moved, so a song never half leaves
                try:
                    move(d["to"], str(lib / d["from"]))
                except OSError:
                    moves.append(d)
            skipped.append({"path": rel, "why": "couldn't be moved (%s)" % (e.strerror or e)})
            continue
        moves.extend(done)
    if moves:
        _write(record_file, record)
        _trim(digest)
    moved = sum(1 for m in moves if Path(m["from"]).suffix.lower() not in SIDE_EXTS)
    msg = ("Kept %s. Moved %d %s to the duplicates quarantine; Undo puts %s back." %
           (keep, moved, "copy" if moved == 1 else "copies", "it" if moved == 1 else "them")) if moved else \
        "Nothing was moved."
    if skipped:
        msg += " Left alone: " + "; ".join("%s (%s)" % (s["path"], s["why"]) for s in skipped) + "."
    return {"ok": bool(moves), "moved": moved, "skipped": skipped, "run": run if moves else None, "message": msg}


def _trim(digest):
    files = sorted(runs_dir(digest).glob("*.json"))
    for f in files[:-KEEP_RUNS]:
        try:
            if json.loads(f.read_text(encoding="utf-8")).get("status") != "done":
                f.unlink()
        except (OSError, ValueError):
            pass


def recent(digest, limit=10) -> list:
    """The newest fixes first: [{"run", "at", "kept", "moved", "status", "paths"}], a better copy's swap
    also with "kind": "better" and "label", the new file's quality."""
    out = []
    for f in sorted(runs_dir(digest).glob("*.json"), reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or d.get("night"):       # a nightly run's swaps have their own list (better_night.py)
            continue
        if d.get("kind") == "better":           # roadmap 55 step 2: the better copy took these songs' places
            swaps = d.get("swaps") or []
            out.append({"run": f.stem, "at": d.get("at"), "kept": d.get("kept"), "status": d.get("status"), "kind": "better",
                        "moved": len(swaps), "paths": [s.get("old") for s in swaps],
                        "label": (swaps[0].get("label") if swaps else "") or ""})
            if len(out) >= limit:
                break
            continue
        moves = d.get("moves") or []
        out.append({"run": f.stem, "at": d.get("at"), "kept": d.get("kept"), "status": d.get("status"),
                    "moved": sum(1 for m in moves if Path(str(m.get("from", ""))).suffix.lower() not in SIDE_EXTS),
                    "paths": [m.get("from") for m in moves if Path(str(m.get("from", ""))).suffix.lower() not in SIDE_EXTS]})
        if len(out) >= limit:
            break
    return out


def undo(run, lib, digest, move=durable.move_into_place) -> dict:
    """Move a fix's files back. A file whose old place is taken, or that is gone from the quarantine, stays put and is
    listed. -> {"ok", "moved", "skipped", "message"}"""
    lib = Path(lib)
    if not isinstance(run, str) or not run or "/" in run or "\\" in run or run.startswith("."):
        raise ValueError("Pick a fix from the list.")
    f = runs_dir(digest) / (run + ".json")
    try:
        rec = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("That fix isn't on record.")
    if rec.get("status") != "done":
        return {"ok": False, "moved": 0, "skipped": [], "message": "That fix was already undone."}
    if rec.get("kind") == "better":
        from sonomill.ops import better_copy
        return better_copy.undo(rec, f, lib, move=move)
    back, skipped, left = 0, [], []
    for m in rec.get("moves") or []:
        src, dst = Path(m.get("to", "")), _inside(lib, m.get("from", ""))
        if dst is None:
            continue
        if not src.is_file():
            skipped.append({"path": m.get("from"), "why": "no longer in the quarantine"})
            continue
        if dst.exists():
            skipped.append({"path": m.get("from"), "why": "another file is in its place"})
            left.append(m)
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            move(str(src), str(dst))
        except OSError as e:
            skipped.append({"path": m.get("from"), "why": "couldn't be moved (%s)" % (e.strerror or e)})
            left.append(m)
            continue
        if dst.suffix.lower() not in SIDE_EXTS:
            back += 1
    rec["status"] = "done" if left else "undone"
    rec["moves"] = left if left else rec.get("moves")
    rec["undone_at"] = int(time.time())
    _write(f, rec)
    msg = "Put %d %s back where %s were." % (back, "copy" if back == 1 else "copies", "it" if back == 1 else "they")
    if skipped:
        msg += " Left as they are: " + "; ".join("%s (%s)" % (s["path"], s["why"]) for s in skipped) + "."
    return {"ok": back > 0, "moved": back, "skipped": skipped, "message": msg}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    u = sub.add_parser("undo")
    u.add_argument("run", nargs="?")
    a = ap.parse_args(argv)
    lib, _music, digest = _paths()
    if a.cmd == "list":
        for r in recent(digest, 50):
            print("%s  %-7s  %s %s, moved %d" % (r["run"], r["status"], "used" if r.get("kind") == "better" else "kept",
                                                 r["kept"], r["moved"]))
        return 0
    run = a.run
    if not run:
        done = [r for r in recent(digest, 50) if r["status"] == "done"]
        if not done:
            print("No fix to undo.")
            return 0
        run = done[0]["run"]
    try:
        print(undo(run, lib, digest)["message"])
    except ValueError as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
