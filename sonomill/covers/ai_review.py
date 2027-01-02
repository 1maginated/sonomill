r"""sonomill/covers/ai_review.py, was cover_ai_review.py (9 Dec 2026, cover review v2, roadmap item 14 / TODO-07): the data behind Library > Cover review.

Reads what the AI outpaint job (cover_ai.py) leaves in the covers folder and lets an admin decide on hundreds of covers fast:
  * every AI cover with its state: waiting in the queue, failed once (retries tonight), failed for good, ready for review,
    written into the song, or skipped. Waiting rows carry their place in the queue.
  * the kind of cover (wide title art, panel, text card, wide picture), from the queue row cover_router wrote.
  * flags: an admin flag with an issue type, or a flag from the CPU check / vision review (cover_vision.py). A cover an admin
    flagged is judged: it leaves "ready for review" and is listed as "flagged" (judged(), 2 Jan 2027). A check's flag is only a hint.
  * batch decisions (approve = write into the MP3 with the old cover backed up first; skip = keep the song's cover) and undo.
  * "use all": measure() looks at the waiting covers again for lines, and older() says which are fine to use. While new AI
    covers go in by themselves, those are the ones painted before that was switched on. The list of every cover in a song is changes.py.
  * small JPEG previews of the original thumbnail, the AI result and the cover in the song now, cached on disk.

Nothing here paints covers or touches the night job's queue. Decisions go through cover_ai.update_state, which re-reads
ai-state.json before writing, so a decision made while the job runs is never lost. Review notes (flags, check and vision
results) live in their own file, <covers>\ai-review.json, which the night job never reads.
"""
import io
import json
import os
import threading
import time
from pathlib import Path

from sonomill.covers import ai as A
from sonomill.covers import changes as C
from sonomill.covers import router as R
from sonomill.covers import seams as Z
from sonomill.core.durable import replace_retry

REVIEW_FILE = "ai-review.json"
THUMBS = "review-thumbs"
SIZES = (256, 512, 1024)
ISSUES = {
    "seam": "Visible seam or frame edge",
    "text_or_logo": "New text, logo or watermark",
    "odd_faces": "Odd faces or bodies",
    "wrong_style": "Doesn't match the picture",
    "low_quality": "Blurry or low quality",
    "other": "Something else",
}
KINDS = {
    "wide_title": "Wide title art",
    "inset_rect": "Panel",
    "text_card": "Text card",
    "wide": "Wide picture",
    "square": "Square",
}
# what each ai-state status is called on the page; "waiting" is any queued id with no state yet
STATUSES = ("review", "waiting", "retry", "failed", "applied", "rejected", "done")
_LOCK = threading.Lock()
_MP3 = {"t": 0.0, "lib": None, "map": {}, "other": set(), "whole": None}      # whole: the map again when every folder could be read
MP3_TTL = 600


# ------------------------------------------------------------------------------------------------- review notes file
def _review_path(covers):
    return Path(covers) / REVIEW_FILE


def load_notes(covers):
    try:
        d = json.loads(_review_path(covers).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def update_notes(covers, changes):
    """Merge {id: {key: value or None}} into ai-review.json (re-read first; None removes the key). -> new notes."""
    with _LOCK:
        d = load_notes(covers)
        for vid, kv in changes.items():
            cur = dict(d.get(vid) or {})
            for k, v in kv.items():
                if v is None:
                    cur.pop(k, None)
                else:
                    cur[k] = v
            if cur:
                d[vid] = cur
            else:
                d.pop(vid, None)
        p = _review_path(covers)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        replace_retry(tmp, p)
        return d


# ------------------------------------------------------------------------------------------------- songs on disk
def mp3_index(lib=None, fresh=False):
    """{id: path} for every .mp3 in the library, built with one walk and kept for 10 minutes."""
    if lib is None:
        import sonopaths
        lib = sonopaths.LIB
    lib = str(lib)
    now = time.time()
    if not fresh and _MP3["lib"] == lib and now - _MP3["t"] < MP3_TTL:
        return _MP3["map"]
    from sonomill.tags.formats import EXTS
    m, other, unread = {}, set(), []
    for dp, _, fs in os.walk(lib, onerror=unread.append):
        for f in fs:
            stem, ext = os.path.splitext(f)
            if ext.lower() == ".mp3":
                m.setdefault(stem, Path(dp) / f)
            elif ext.lower() in EXTS:
                other.add(stem)
    _MP3.update(t=now, lib=lib, map=m, other=other, whole=None if unread else m)
    return m


def _mp3(vid, lib=None):
    p = mp3_index(lib).get(vid)
    if (p is None and time.time() - _MP3["t"] > 30) or (p is not None and not p.exists()):      # new since the last walk, or moved
        p = mp3_index(lib, fresh=True).get(vid)
    return p


# 28 Dec 2026 (owner: "Yes, hide them"): covers of songs that left the library waited for review and kept being painted. They are left
# out while the song is gone and nothing about them is deleted, so they are back as soon as the song is.
def gone(songs, lib=None):
    """songs: {id: when it was queued or painted}. -> the ids whose song isn't in the library any more, wherever it was moved to
    there (a song on trial is in the library too). Nobody is gone when that can't be told: the library's drive is away or a
    folder of it can't be read, no song is found at all, Navidrome's list of songs can't be read (listeners' own songs may be
    in no other place), the song is newer than that list, or most of these seem gone."""
    have = mp3_index(lib)
    if any(v not in have and t > _MP3["t"] for v, t in songs.items()):                  # queued since the last walk
        have = mp3_index(lib, fresh=True)
    if not have or _MP3["whole"] is not have:
        return set()
    from sonomill.core import ndread
    nd, other = C._load_names(), _MP3["other"]                                          # Navidrome may read a folder this doesn't
    known, upto = nd["ids"], nd["t"] - ndread.DEFAULT_MAX_AGE                           # its list can come from a copy this old
    if known is None:
        return set()
    out = {v for v, t in songs.items() if v not in have and v not in other and v not in known and t <= upto}
    return set() if len(out) > 20 and len(out) * 2 > len(songs) else out


def _when(t):
    try:
        return float(t or 0)
    except (TypeError, ValueError):
        return 0.0


def gone_covers(covers=None, lib=None, rows=None, st=None):
    """gone() for every cover that was ever queued or painted."""
    covers = A.covers_dir(covers)
    rows, st = A.queue_rows(covers) if rows is None else rows, A.load_state(covers) if st is None else st
    return gone({v: max(_when((rows.get(v) or {}).get("t")), _when((st.get(v) or {}).get("t"))) for v in {**rows, **st}}, lib)


# ------------------------------------------------------------------------------------------------- the list
def flag_of(note):
    """The flag that counts: an admin flag wins over a check or vision flag."""
    note = note or {}
    if note.get("flag"):
        return note["flag"]
    cleared = note.get("cleared") or 0          # an admin cleared the flag: older check and vision flags stay quiet
    v = note.get("vision") or {}
    if v.get("verdict") in ("problem", "unsure") and v.get("t", 0) > cleared:
        return {"issue": (v.get("issues") or ["other"])[0], "by": "vision", "verdict": v["verdict"]}
    for c in (note.get("check") or {}, note.get("line") or {}):
        if c.get("issues") and c.get("t", 0) > cleared:
            return {"issue": c["issues"][0], "by": "check"}
    return None


def judged(it):
    """An admin looked at this waiting cover and flagged it. It still has to be used or skipped, but nobody is asked about it again."""
    return it["status"] == "review" and (it.get("flag") or {}).get("by") == "admin"


def _measured(s, note):
    """The newest look for a line at this very picture: {"t", "issues"}, from measure() or from the job that painted it, or
    None. One made before the picture was painted says nothing about it."""
    line, seam = note.get("line") or {}, s.get("seam")
    if line and line.get("t", 0) >= (s.get("t") or 0):
        return line
    return {"t": s.get("t") or 0, "issues": Z.issues(seam)} if isinstance(seam, dict) and "score" in seam else None


def items(covers=None, lib=None):
    """Every AI cover this install knows about, newest decision first within each state. "gone": its song isn't in the library."""
    covers = A.covers_dir(covers)
    rows = A.queue_rows(covers)
    st = A.load_state(covers)
    notes = load_notes(covers)
    todo = A.queue(covers)
    away = gone_covers(covers, lib, rows, st)
    places = {r["id"]: i + 1 for i, r in enumerate(r for r in todo if r["id"] not in away)}
    waiting, out = {r["id"] for r in todo}, []
    for vid in list(dict.fromkeys(list(rows) + list(st))):
        s = st.get(vid) or {}
        status = s.get("status") or ("waiting" if vid in waiting else None)
        if status is None:
            continue
        row = rows.get(vid) or {}
        note = notes.get(vid) or {}
        it = {
            "id": vid, "status": status, "kind": row.get("shape") or "other", "method": s.get("method") or row.get("method"),
            "why": row.get("why") or "", "t": s.get("t") or row.get("t") or 0, "queued": row.get("t") or 0,
            "has_ai": (covers / "ai-out" / (vid + ".png")).exists(),
            "has_orig": R.original_path(vid, covers) is not None,
        }
        if status in ("waiting", "retry"):
            it["place"] = places.get(vid)
        if vid in away:
            it["gone"] = True
        if s.get("error"):
            it["error"] = s["error"]
            it["fails"] = s.get("fails", 0)
        if s.get("undone"):
            it["undone"] = s["undone"]
        line = _measured(s, note)
        if status == "review":
            it["measured"] = line is not None
        f = flag_of(dict(note, line=line))
        if f:
            it["flag"] = f
        if note.get("vision"):
            it["vision"] = note["vision"]
        if note.get("check"):
            it["check"] = note["check"]
        out.append(it)
    return out


def _vision_key(it):
    v = it.get("vision") or {}
    return v.get("verdict") or ("unchecked" if it["status"] == "review" else "")


def select(all_items, status="review", kind="", flag="", vision="", order="new", q=""):
    """Filter and sort. status '' = any, 'flagged' = the waiting covers an admin flagged, which 'review' leaves out; flag (a
    check's) 'yes' / 'no'; vision fine | problem | unsure | unchecked."""
    res = []
    for it in all_items:
        if status and (STATE_OF.get(it["status"], it["status"]) if not judged(it) else "flagged") != status:
            continue
        if kind and it["kind"] != kind:
            continue
        if flag == "yes" and not it.get("flag"):
            continue
        if flag == "no" and it.get("flag"):
            continue
        if vision and _vision_key(it) != vision:
            continue
        if q and q.lower() not in it["id"].lower():
            continue
        res.append(it)
    if status in ("waiting",):
        res.sort(key=lambda x: (x.get("place") or 10 ** 9))
    else:
        res.sort(key=lambda x: x["t"], reverse=(order != "old"))
    return res


STATE_OF = {"retry": "waiting"}


def counts(all_items):
    by_status, by_kind, flagged, vision = {}, {}, 0, {}
    for it in all_items:
        s = "flagged" if judged(it) else STATE_OF.get(it["status"], it["status"])
        by_status[s] = by_status.get(s, 0) + 1
        if s == "review":
            by_kind[it["kind"]] = by_kind.get(it["kind"], 0) + 1
            if it.get("flag"):
                flagged += 1
            k = _vision_key(it)
            vision[k] = vision.get(k, 0) + 1
    return {"status": by_status, "kind": by_kind, "flagged": flagged, "vision": vision,
            "retrying": sum(1 for it in all_items if it["status"] == "retry")}


def named(page, lib=None):
    """These covers with the title and artist of their songs, as Navidrome has them or else from the song's own tags."""
    names = C._load_names()["stem"]
    return C.named([dict(it, **dict(zip(("title", "artist"), names.get(it["id"]) or ("", "")))) for it in page], lib)


def last_painted(all_items):
    ts = [it["t"] for it in all_items if it["status"] in ("review", "applied", "rejected", "done")]
    return max(ts) if ts else 0


# ------------------------------------------------------------------------------------------------- decisions
def decide(ids, action, covers=None, lib=None):
    """action 'approve' (write the AI cover into the song, old cover backed up first) or 'skip'. Only covers waiting for
    review are touched. -> {"done": [...], "missing": [...], "not_waiting": [...]}"""
    covers = A.covers_dir(covers)
    st = A.load_state(covers)
    out = {"done": [], "missing": [], "not_waiting": []}
    for vid in ids:
        s = st.get(vid) or {}
        if s.get("status") != "review":
            out["not_waiting"].append(vid)
            continue
        if action == "skip":
            A.update_state(covers, {vid: dict(s, status="rejected", t=int(time.time()))})
            out["done"].append(vid)
            continue
        mp3 = _mp3(vid, lib)
        if mp3 is None or not A.apply_one(vid, covers, lib, mp3=mp3):
            out["missing"].append(vid)
            continue
        s = {k: v for k, v in s.items() if k != "undone"}
        A.update_state(covers, {vid: dict(s, status="applied", t=int(time.time()))})
        out["done"].append(vid)
    return out


def measure(ids, covers=None):
    """Look for a line on covers that wait for review, with today's check, and keep what it says as a flag. Covers painted before
    24 Dec 2026 passed an older check that missed nearly every line. -> {"done": n}"""
    covers = A.covers_dir(covers)
    rows, st, found = A.queue_rows(covers), A.load_state(covers), {}
    for vid in ids:
        s = st.get(vid) or {}
        if s.get("status") != "review":
            continue
        m = A.look_file(vid, rows.get(vid), covers, s)
        # one that can't be measured gets a flag too, because nobody knows whether it is fine
        found[vid] = {"line": {"t": int(time.time()), "score": m["score"] if m else None, "issues": Z.issues(m) if m else ["other"]}}
    if found:
        update_notes(covers, found)
    return {"done": len(found)}


def older(all_items, since):
    """What "Use all" is about: the covers painted before `since` (None: whenever) that wait for a decision.
    -> {"n", "todo": ids not looked at yet, "ok": ids without a flag, "held": ids a check flagged}. A cover an admin flagged, or
    took out of its song again, isn't one of them."""
    its = [i for i in all_items if i["status"] == "review" and not judged(i) and not i.get("undone") and (since is None or i["t"] < since)]
    return {"n": len(its), "todo": [i["id"] for i in its if not i.get("measured")],
            "ok": [i["id"] for i in its if i.get("measured") and not i.get("flag")],
            "held": [i["id"] for i in its if i.get("measured") and i.get("flag")]}


def undo(vid, covers=None, lib=None):
    """Take back a decision. A skipped cover goes back to 'ready for review'. A cover in a song, AI or not, comes out again and
    the song gets its old cover back (changes.undo).
    -> (ok, message)"""
    covers = A.covers_dir(covers)
    st = A.load_state(covers)
    s = st.get(vid) or {}
    if s.get("status") == "rejected":
        A.update_state(covers, {vid: dict(s, status="review", t=int(time.time()))})
        return True, "Back in review."
    try:
        return True, C.undo(vid, covers, lib)
    except ValueError as e:
        return False, str(e)


def set_flag(ids, issue, covers=None, undo=False):
    """Admin flag with an issue type, or issue None to clear the admin flag (and a check or vision flag with it). undo: the admin's
    flag was a slip, so what the checks said counts again."""
    covers = A.covers_dir(covers)
    if issue is not None and issue not in ISSUES:
        raise ValueError("unknown issue")
    ch = {}
    for vid in ids:
        if issue is None:
            ch[vid] = {"flag": None} if undo else {"flag": None, "cleared": int(time.time())}
        else:
            ch[vid] = {"flag": {"issue": issue, "by": "admin", "t": int(time.time())}}
    update_notes(covers, ch)
    return len(ch)


# ------------------------------------------------------------------------------------------------- previews
def _source(vid, which, covers, lib=None):
    if which == "orig":
        return R.original_path(vid, covers)
    if which == "ai":
        p = covers / "ai-out" / (vid + ".png")
        return p if p.exists() else None
    if which == "backup":
        p = covers / "backup" / (vid + ".jpg")
        return p if p.exists() else None
    if which == "undone":
        p = covers / "undone" / (vid + ".jpg")
        return p if p.exists() else None
    if which == "now":
        return _mp3(vid, lib)
    return None


def _now_cover(mp3):
    try:
        from mutagen.id3 import ID3
        pics = ID3(str(mp3)).getall("APIC")
        return pics[0].data if pics else None
    except Exception:
        return None


def thumb(vid, which, size=512, covers=None, lib=None):
    """JPEG bytes of one picture, at most size px on the long side, or None. Cached in <covers>\\review-thumbs."""
    if not R._SAFE_ID.match(vid or "") or which not in ("orig", "ai", "now", "backup", "undone", "found"):
        return None
    size = min(SIZES, key=lambda s: abs(s - int(size or 512)))
    covers = A.covers_dir(covers)
    # only ids on record here: the name used for every path below comes from our own files, not the request
    found, asked, vid = {}, vid, None
    for names in (lambda: C.load(covers), lambda: A.load_state(covers), lambda: A.queue_rows(covers), C.found_covers,
                  lambda: [n[:-4] for n in os.listdir(covers / "backup")] if (covers / "backup").is_dir() else []):
        known = names()
        vid = next((v for v in known if v == asked), None) if asked in known else None
        if vid is not None:
            found = known if names is C.found_covers else {}
            break
    if vid is None or not R._SAFE_ID.match(vid) or vid.strip(".") == "":
        return None
    if vid in found:
        from sonomill.ops import cover_lookup
        src = (cover_lookup.song_path(C._lib(lib), found[vid]["rel"]) if which == "now"
               else cover_lookup._files(C._digest(), found[vid]["key"])[1] if which == "found" else None)
    else:
        src = _source(vid, which, covers, lib)
    if src is None:
        return None
    cache = covers / THUMBS / ("%s-%s-%d.jpg" % (vid, which, size))
    if os.path.dirname(os.path.abspath(cache)) != os.path.abspath(covers / THUMBS):
        return None
    try:
        if cache.exists() and cache.stat().st_mtime >= src.stat().st_mtime:
            return cache.read_bytes()
    except OSError:
        pass
    from PIL import Image
    try:
        if which == "now":
            data = cover_lookup._picture(src) if vid in found else _now_cover(src)
            if not data:
                return None
            im = Image.open(io.BytesIO(data))
        else:
            im = Image.open(src)
        im = im.convert("RGB")
        im.thumbnail((size, size))
    except Exception:
        return None
    b = io.BytesIO()
    im.save(b, "JPEG", quality=82)
    data = b.getvalue()
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_name(cache.name + ".tmp")
        tmp.write_bytes(data)
        replace_retry(tmp, cache)
    except OSError:
        pass
    return data
