r"""better_night.py - better copies by themselves (roadmap 55 step 3, 25 Dec 2026). Off until the owner switches it on.

When an album arrives, by Lidarr or any other way, some of its songs may already be in the library as Sonomill's own download
from YouTube. With the switch on (Library > File check), the nightly run puts the album's version in that song's place, the same way as
the "Use the better copy" button (better_copy.py): plays, likes, playlists, tags and cover stay, the album isn't touched, and
Undo puts the old file back.

Nobody listens first, so a song is swapped only when all of this holds:
  * it is a song Sonomill added, and the better file is one it didn't add. The owner's own files are never replaced.
  * the better file is clearly better (library_health.better: lossless against lossy, or a much higher bitrate).
  * both sound the same from start to end (sonomill/audio/same_recording.py). A clean version, another edit or a new take isn't.
  * the better file doesn't look like a small file made bigger (same_recording.real_quality).
  * nobody put this song's old file back with Undo before, or pressed Ignore on it.
Everything else is only listed, with the reason, and stays a press for the owner on the same page.

A few songs a night at most (10 unless changed), none while the storage guard holds jobs back or a nightly job is writing tags. The run
stops after its time and carries on the next night; a pair it has listened to once isn't listened to again until a file changes.

config.json: "extras": {"better_copies": true} is the switch, "better_copies": {"per_night": 10} the limit.
digest\better-copies.json holds the list and what each pair sounded like; the swaps are ordinary records in digest\health-fixes
with "night", the run they belong to.

  python -m sonomill.ops.better_night --preview      scan and list what a night would do; changes nothing
  python -m sonomill.ops.better_night                the nightly run; does nothing while the switch is off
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
from sonomill.ops import better_copy as BC  # noqa: E402
from sonomill.ops import health_fix as HF  # noqa: E402
from sonomill.ops import library_health as LH  # noqa: E402
from sonomill.tags import formats, ownership  # noqa: E402

EXTRA = "better_copies"
PER_NIGHT, MOST = 10, 50
STATE, LOCK = "better-copies.json", "better-copies.lock"
CHECK = 1                       # one more when same_recording decides differently, so every pair is listened to again
NIGHT_S, PREVIEW_S = 300, 2700  # for listening to new pairs
LEAST_S = 60                    # of it left after the scan, however long that took
SWAP_S = 300                    # and this much more for the swaps
FRESH_S = 7 * 86400             # switching on needs a list no older than this
TRIES = 3                       # better files looked at for one song
WAIT_S, WAITS = 30, 6           # for a nightly job that is writing tags
STALE_LOCK_S = 2 * 3600


# ---------------------------------------------------------------------------------------------------------- settings
def _config_file():
    import sonopaths
    return Path(sonopaths.CONFIG_FILE)


def _number(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= MOST else None


def settings() -> dict:
    """{"on", "per_night"}"""
    from sonomill.ops import scheduler
    raw = LH._load_json(_config_file(), {})
    block = raw.get(EXTRA) if isinstance(raw, dict) else None
    return {"on": scheduler.extra_on(EXTRA), "per_night": _number(block.get("per_night") if isinstance(block, dict) else None) or PER_NIGHT}


def save(on=None, per_night=None) -> dict:
    """Change the switch, the limit or both, in config.json under its lock, with a copy of the old file."""
    from sonomill.core.config_lock import lock_config, read_text_retry
    if per_night is not None and _number(per_night) is None:
        raise ValueError("Pick a number from 1 to %d." % MOST)
    p = _config_file()
    with lock_config(p):
        raw = json.loads(read_text_retry(p)) if p.exists() else {}
        if on is not None:
            raw["extras"] = dict(raw["extras"] if isinstance(raw.get("extras"), dict) else {}, **{EXTRA: bool(on)})
        if per_night is not None:
            raw[EXTRA] = dict(raw[EXTRA] if isinstance(raw.get(EXTRA), dict) else {}, per_night=per_night)
        if p.exists():
            p.with_name(p.name + ".bak-bettercopies-" + time.strftime("%Y%m%d-%H%M%S")).write_bytes(p.read_bytes())
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        durable.replace_retry(tmp, p)
    return settings()


# ------------------------------------------------------------------------------------------------------- what to swap
def swapped_songs(digest) -> set:
    """Library paths, in lower case, of songs that already play from a better copy."""
    return {new for new, _kept in BC.swapped_pairs(digest)}


def pairs(rep, lib, digest) -> list:
    """[{"id", "old", "news": [better files, best first]}] from a health report: a song Sonomill added, and the files it
    didn't add that are clearly better. Songs swapped before are left out, and so are songs somebody
    put back: they chose the old file."""
    lib, done, undone, out = Path(lib), swapped_songs(digest), {old for old, _new in BC.undone_pairs(digest)}, []
    for it in rep.get("items") or []:
        if it.get("kind") != "same_song":
            continue
        paths = [p for p in it.get("paths") or [] if (lib / p).is_file()]
        others = [p for p in paths if not ownership.is_sonomills(p)]
        if not others:
            continue
        q = {p: LH.quality(lib / p) for p in paths}
        secs = {p: formats.length(lib / p) for p in paths}
        for old in paths:
            if old in others or old.lower() in done or old.lower() in undone:
                continue
            news = [p for p in others if LH.better(q[p], q[old]) == 1 and abs(secs[p] - secs[old]) <= LH.LENGTH_TOLERANCE_S]
            news.sort(key=lambda p: (not q[p]["lossless"], -(q[p]["kbps"] or 0), p.lower()))
            if news:
                out.append({"id": it["id"], "old": old, "news": news[:TRIES], "from": q[old]["label"],
                            "quality": {p: q[p]["label"] for p in news[:TRIES]}, "seconds": secs[old]})
    return out


def _stamp(path) -> str:
    """Changes when the sound does. An MP3's tags don't count: jobs write those all the time."""
    p = Path(path)
    if p.suffix.lower() == ".mp3":
        a, b = LH.audio_span(p)
        return "a%d" % (b - a)
    st = p.stat()
    return "%d-%d" % (st.st_size, int(st.st_mtime))


def listen(old, new, sound=None) -> dict:
    """{"verdict": "same" | "unsure" | "different" | "doubt", "why", "at", "match"} for two files. "doubt": the same recording, but
    the better file may only look better."""
    if sound is None:
        from sonomill.audio import same_recording as sound
    got = sound.compare(old, new)
    if got["verdict"] == "same":
        doubt = sound.real_quality(new, LH.quality(new)["lossless"], formats.length(new))["doubt"]
        if doubt:
            return dict(got, verdict="doubt", why=doubt)
    return got


def item_for(pair, new) -> dict:
    """The same_song item better_copy.swap() takes for this one song."""
    return {"kind": "same_song", "id": pair["id"], "better": new, "paths": [pair["old"], new]}


RANK = {"same": 0, "doubt": 1, "unsure": 2, "different": 3}


def look(pair, lib, judged, sound=None) -> dict:
    """The row for one song: the first better file that is the same recording, or else the one that comes closest. judged: what
    was heard before ({key: result}), filled in as it goes."""
    lib, best = Path(lib), None
    for new in pair["news"]:
        try:
            key = "|".join((str(CHECK), pair["old"], _stamp(lib / pair["old"]), new, _stamp(lib / new)))
            if key not in judged:
                judged[key] = listen(lib / pair["old"], lib / new, sound)
            got = dict(judged[key], key=key)
        except OSError as e:
            got = {"verdict": "unsure", "why": "A file couldn't be read (%s)." % (e.strerror or type(e).__name__), "at": None, "match": 0.0}
        if best is None or RANK[got["verdict"]] < RANK[best["verdict"]]:
            best = dict(got, new=new)
        if got["verdict"] == "same":
            break
    row = {"id": pair["id"], "old": pair["old"], "from": pair["from"], "better": pair["quality"][best["new"]]}
    row.update({k: best.get(k) for k in ("new", "verdict", "why", "at", "match")})
    try:
        tags = formats.read(lib / pair["old"])
    except Exception:
        tags = {}
    row.update(title=tags.get("title") or Path(pair["old"]).stem, artist=tags.get("artist") or "")
    if row["verdict"] == "same":
        try:
            row["to"] = BC.plan(item_for(pair, best["new"]), lib)["swaps"][0]["label"]
        except ValueError as e:
            row.update(verdict="blocked", why=str(e))
    return row


# ------------------------------------------------------------------------------------------------------------ the run
def state(digest) -> dict:
    d = LH._load_json(Path(digest) / STATE, {})
    return d if isinstance(d, dict) else {}


def ready(st) -> list:
    return [r for r in st.get("rows") or [] if isinstance(r, dict) and r.get("verdict") == "same"]


def fresh(st, clock=time.time) -> bool:
    """A finished list, recent enough to switch on from."""
    return bool(st.get("at")) and not st.get("left") and clock() - st["at"] < FRESH_S


class Busy(Exception):
    pass


def _gone(pid) -> bool:
    """True when the run that holds the lock is no longer there (stopped, or the computer restarted)."""
    try:
        import psutil
        return not psutil.pid_exists(int(pid))
    except (ImportError, ValueError, OverflowError):
        return False


def _lock(digest):
    """One run at a time: the page's list and the nightly run write the same file."""
    f = Path(digest) / LOCK
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        if time.time() - f.stat().st_mtime > STALE_LOCK_S or _gone(f.read_text(encoding="utf-8").strip()):
            f.unlink()
    except OSError:
        pass
    try:
        with open(f, "x", encoding="utf-8") as h:
            h.write(str(os.getpid()))
    except FileExistsError:
        raise Busy("Another run is going on already.")
    return f


def _writing_tags(sleep) -> bool:
    for _ in range(WAITS):
        if not BC._busy():
            return False
        sleep(WAIT_S)
    return BC._busy()


def run(lib, music, digest, preview=True, budget=None, per_night=PER_NIGHT, scan=None, sound=None, swap=BC.swap, held=None,
        still_on=lambda: True, clock=time.time, sleep=time.sleep) -> dict:
    """Scan, listen, and unless this is a preview swap up to per_night songs. -> the saved state: {"at", "rows", "left": pairs
    not listened to yet, "swapped", "note", "night"}. scan() -> a health report; held() -> why the storage guard holds this back, or None."""
    lib, music, digest = Path(lib), Path(music), Path(digest)
    lock = _lock(digest)
    try:
        end = clock() + (budget or (PREVIEW_S if preview else NIGHT_S))
        old = state(digest)
        HF._write(digest / STATE, dict(old, running={"at": int(clock()), "done": 0, "total": 0}))
        rep = scan() if scan else LH.run()[0]
        end = max(end, clock() + LEAST_S)
        todo, before = pairs(rep, lib, digest), old.get("judged") if isinstance(old.get("judged"), dict) else {}
        judged, rows, left, shown = dict(before), [], 0, 0.0
        for i, p in enumerate(todo):
            known = len(judged)
            if clock() > end and not _known(p, lib, judged):
                left += 1
                continue
            rows.append(look(p, lib, judged, sound))
            if len(judged) != known and clock() - shown > 3:
                shown = clock()
                HF._write(digest / STATE, dict(old, judged=judged, running={"at": int(clock()), "done": i + 1, "total": len(todo)}))
        rows.sort(key=lambda r: (r["artist"].lower(), r["title"].lower(), r["old"]))
        new = {"at": int(clock()), "rows": rows, "left": left, "swapped": 0, "note": "", "judged": _keep(judged, todo)}
        if not preview:
            _swap_some(new, rep, lib, music, digest, per_night, swap, held, still_on, clock, sleep, end + SWAP_S)
        HF._write(digest / STATE, new)
        return new
    except BaseException:
        now = state(digest)
        now.pop("running", None)
        HF._write(digest / STATE, now)
        raise
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def _known(pair, lib, judged) -> bool:
    try:
        stamps = [(n, _stamp(Path(lib) / n)) for n in pair["news"]]
        mine = _stamp(Path(lib) / pair["old"])
    except OSError:
        return False
    for n, s in stamps:
        got = judged.get("|".join((str(CHECK), pair["old"], mine, n, s)))
        if not got:
            return False
        if got["verdict"] == "same":
            return True
    return True


def _keep(judged, todo) -> dict:
    """Only what is about a pair that is still there, so the file doesn't grow for ever."""
    now = {(p["old"], n) for p in todo for n in p["news"]}
    return {k: v for k, v in judged.items() if len(k.split("|")) == 5 and (k.split("|")[1], k.split("|")[3]) in now}


def _swap_some(new, rep, lib, music, digest, per_night, swap, held, still_on, clock, sleep, end) -> None:
    if held is None:
        from sonomill.ops import diskguard

        def held():
            return diskguard.would_hold(["library"])
    night = new["night"] = time.strftime("%Y%m%d-%H%M%S", time.localtime(clock()))
    tried = 0
    for r in ready(new):
        if new["swapped"] >= per_night or tried >= per_night * 2:
            break
        if clock() > end:
            new["note"] = "Stopped: its time was up. The rest waits for the next night."
            break
        why = held()
        if why:
            new["note"] = "Stopped: %s." % why
            break
        if not still_on():
            new["note"] = "Stopped: it was switched off."
            break
        if _writing_tags(sleep):
            new["note"] = "Stopped: another nightly job was writing tags. The rest waits for the next night."
            break
        if r["old"].lower() in swapped_songs(digest):           # the owner pressed the button in the meantime
            new["rows"].remove(r)
            continue
        tried += 1
        try:
            swap(dict(item_for(r, r["new"]), title=r["title"], artist=r["artist"]), lib, music, digest, night=night)
        except ValueError as e:
            r.update(verdict="blocked", why=str(e))
            continue
        new["swapped"] += 1
        new["rows"].remove(r)
        rep["items"] = [x for x in rep["items"] if x.get("id") != r["id"]]
    if new["swapped"]:                                          # File check shows the list as it is now
        rep["counts"] = {k: sum(1 for x in rep["items"] if x["kind"] == k) for k in LH.KINDS}
        LH.save(rep, digest)


# ------------------------------------------------------------------------------------------------- what it did, and undo
def nights(digest, limit=14) -> list:
    """The newest first: [{"night", "at", "swapped": still in place, "songs": [{"run", "old", "new", "kept", "label", "status"}]}]"""
    out = {}
    for f in sorted(HF.runs_dir(digest).glob("*.json"), reverse=True):
        d = LH._load_json(f, None)
        if not isinstance(d, dict) or not d.get("night"):
            continue
        n = d["night"]
        if n not in out and len(out) >= limit:
            break
        g = out.setdefault(n, {"night": n, "at": d.get("at"), "swapped": 0, "songs": []})
        g["at"] = min(g["at"] or 0, d.get("at") or 0)
        for s in (d.get("swaps") or [])[:1]:
            g["songs"].append({"run": f.stem, "old": s.get("old"), "new": s.get("new"), "kept": d.get("kept"),
                               "label": s.get("label") or "", "status": d.get("status"), "title": d.get("title") or "",
                               "artist": d.get("artist") or ""})
        g["swapped"] += d.get("status") == "done"
    return list(out.values())


def undo_night(night, lib, digest, undo=HF.undo) -> dict:
    """Every swap of one night back, the last one first. -> {"back", "left": [sentences]}"""
    back, left = 0, []
    for g in nights(digest, limit=10 ** 6):
        if g["night"] != night:
            continue
        for s in g["songs"]:
            if s["status"] != "done":
                continue
            try:
                res = undo(s["run"], lib, digest)
            except (ValueError, OSError) as e:
                res = {"ok": False, "message": str(e)}
            if res["ok"]:
                back += 1
            else:
                left.append("%s: %s" % (s["old"], res["message"]))
    return {"back": back, "left": left}


def tell(n) -> None:
    """One quiet message on a night that swapped something (Settings > Alerts can switch it off)."""
    from sonomill.ops import health_alerts as A
    if n and A.allowed("better:copies", "ok"):
        A.send(A.targets(), "Sonomill: better copies", "%d %s from a better file now. Plays, likes and playlists are kept. Undo is on "
               "Library > File check." % (n, "song plays" if n == 1 else "songs play"), "ok")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preview", action="store_true", help="only list what a night would do")
    ap.add_argument("--budget", type=int, help="stop listening to new pairs after this many seconds")
    a = ap.parse_args(argv)
    s = settings()
    if not a.preview and not s["on"]:
        print("better copies: switched off")
        return 0
    import sonopaths
    try:
        st = run(sonopaths.LIB, sonopaths.MUSIC, sonopaths.DIGEST, preview=a.preview, budget=a.budget, per_night=s["per_night"],
                 still_on=lambda: settings()["on"])
    except Busy as e:
        print("better copies: %s" % e)
        return 0
    n = {v: sum(1 for r in st["rows"] if r["verdict"] == v) for v in ("same", "doubt", "unsure", "different", "blocked")}
    print("better copies: %s%d ready, %d for you to listen to, %d not the same recording, %d not listened to yet. %s" % (
        "" if a.preview else "%d swapped, " % st["swapped"], n["same"], n["doubt"] + n["unsure"] + n["blocked"], n["different"], st["left"], st["note"]))
    if not a.preview:
        try:
            tell(st["swapped"])
        except Exception as e:
            print("better copies: the message didn't go out (%s)" % type(e).__name__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
