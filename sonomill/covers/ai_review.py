r"""sonomill/covers/ai_review.py, was cover_ai_review.py (9 Dec 2026, cover review v2, roadmap item 14 / TODO-07): the data behind Library > Cover review.

Reads what the AI outpaint job (cover_ai.py) leaves in the covers folder and lets an admin decide on hundreds of covers fast:
  * every AI cover with its state: waiting in the queue, failed once (retries tonight), failed for good, ready for review,
    written into the song, or skipped. Waiting rows carry their place in the queue.
  * the kind of cover (wide title art, panel, text card, wide picture), from the queue row cover_router wrote.
  * flags: an admin flag with an issue type, or a flag from the CPU check / vision review (cover_vision.py).
  * batch decisions (approve = write into the MP3 with the old cover backed up first; skip = keep the song's cover) and undo.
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
from sonomill.covers import router as R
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
_MP3 = {"t": 0.0, "lib": None, "map": {}}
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
    m = {}
    for dp, _, fs in os.walk(lib):
        for f in fs:
            if f.lower().endswith(".mp3"):
                m.setdefault(f[:-4], Path(dp) / f)
    _MP3.update(t=now, lib=lib, map=m)
    return m


def _mp3(vid, lib=None):
    p = mp3_index(lib).get(vid)
    if p is not None and not p.exists():
        p = mp3_index(lib, fresh=True).get(vid)
    return p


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
    c = note.get("check") or {}
    if c.get("issues") and c.get("t", 0) > cleared:
        return {"issue": c["issues"][0], "by": "check"}
    return None


def items(covers=None):
    """Every AI cover this install knows about, newest decision first within each state."""
    covers = A.covers_dir(covers)
    rows = A.queue_rows(covers)
    st = A.load_state(covers)
    notes = load_notes(covers)
    waiting = {r["id"]: i + 1 for i, r in enumerate(A.queue(covers))}
    out = []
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
            it["place"] = waiting.get(vid)
        if s.get("error"):
            it["error"] = s["error"]
            it["fails"] = s.get("fails", 0)
        f = flag_of(note)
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
    """Filter and sort. status '' = any; flag 'yes' / 'no'; vision fine | problem | unsure | unchecked."""
    res = []
    for it in all_items:
        if status and it["status"] != status and not (status == "waiting" and it["status"] == "retry"):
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


def counts(all_items):
    by_status, by_kind, flagged, vision = {}, {}, 0, {}
    for it in all_items:
        s = "waiting" if it["status"] == "retry" else it["status"]
        by_status[s] = by_status.get(s, 0) + 1
        if it["status"] == "review":
            by_kind[it["kind"]] = by_kind.get(it["kind"], 0) + 1
            if it.get("flag"):
                flagged += 1
            k = _vision_key(it)
            vision[k] = vision.get(k, 0) + 1
    return {"status": by_status, "kind": by_kind, "flagged": flagged, "vision": vision,
            "retrying": sum(1 for it in all_items if it["status"] == "retry")}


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
        A.update_state(covers, {vid: dict(s, status="applied", t=int(time.time()))})
        out["done"].append(vid)
    return out


def undo(vid, covers=None, lib=None):
    """Put a decided cover back to 'ready for review'. A written cover gets the song's old cover back from the backup.
    -> (ok, message)"""
    covers = A.covers_dir(covers)
    st = A.load_state(covers)
    s = st.get(vid) or {}
    if s.get("status") == "rejected":
        A.update_state(covers, {vid: dict(s, status="review", t=int(time.time()))})
        return True, "Back in review."
    if s.get("status") != "applied":
        return False, "That cover has no decision to undo."
    bak = covers / "backup" / (vid + ".jpg")
    mp3 = _mp3(vid, lib)
    if mp3 is None:
        return False, "The song wasn't found in the library."
    if not bak.exists():
        return False, "There is no backup of the old cover, so it can't be put back."
    from sonomill.fetch import extsources
    extsources.embed_cover(mp3, bak.read_bytes())
    A.update_state(covers, {vid: dict(s, status="review", t=int(time.time()))})
    return True, "The old cover is back in the song."


def set_flag(ids, issue, covers=None):
    """Admin flag with an issue type, or issue None to clear the admin flag (and a check or vision flag with it)."""
    covers = A.covers_dir(covers)
    if issue is not None and issue not in ISSUES:
        raise ValueError("unknown issue")
    ch = {}
    for vid in ids:
        if issue is None:
            ch[vid] = {"flag": None, "cleared": int(time.time())}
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
    if not R._SAFE_ID.match(vid or "") or which not in ("orig", "ai", "now", "backup"):
        return None
    size = min(SIZES, key=lambda s: abs(s - int(size or 512)))
    covers = A.covers_dir(covers)
    # only ids this install queued for AI: the name used for every path below comes from our own files, not the request
    known = {v: v for v in list(A.queue_rows(covers)) + list(A.load_state(covers))}
    vid = known.get(vid)
    if vid is None or not R._SAFE_ID.match(vid) or vid.strip(".") == "":
        return None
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
            data = _now_cover(src)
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
