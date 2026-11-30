"""coverreview.py: backend of the cover review page (/covers-review). Read-only for music files.
Lists the covers in D:\\Music\\covers\\sheets\\new-ids.txt, serves a thumbnail of the picture now in the mp3 and of the new outpaint,
and stores the owner's approve/skip decisions in D:\\Music\\covers\\review-decisions.json (+ approved-ids.txt). It never applies anything:
applying is covers-apply.py --only <ids> (dry run first), run by hand."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[1]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[1]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import io, json, os, threading

COV = str(_sp.COVERS)
OUT = COV + r"\out"
LIB = str(_sp.LIB / r"FULL PLAYLIST V2")
IDS = COV + r"\sheets\new-ids.txt"
DEC = COV + r"\review-decisions.json"
APPROVED = COV + r"\approved-ids.txt"
_lock = threading.Lock()


def _ids():
    try:
        return [l.strip() for l in open(IDS, encoding="utf-8") if l.strip()]
    except OSError:
        return []


def _dec():
    try:
        d = json.load(open(DEC, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _backend(v):
    try:
        return json.load(open(f"{OUT}\\{v}.json", encoding="utf-8")).get("backend") or "?"
    except Exception:
        return "?"


def listing():
    dec = _dec()
    items = [{"id": v, "backend": _backend(v), "v": dec.get(v)} for v in _ids()]
    c = {"approve": 0, "skip": 0, "open": 0}
    for i in items:
        c[i["v"] if i["v"] in ("approve", "skip") else "open"] += 1
    return {"items": items, "counts": c}


def decide(vid, v):
    if vid not in set(_ids()):
        return 404, {"error": "unknown cover id"}
    if v not in ("approve", "skip", None):
        return 400, {"error": "v must be approve, skip or null"}
    with _lock:
        d = _dec()
        if v is None:
            d.pop(vid, None)
        else:
            d[vid] = v
        tmp = DEC + ".tmp"
        json.dump(d, open(tmp, "w", encoding="utf-8"), indent=0)
        os.replace(tmp, DEC)
        order = _ids()
        open(APPROVED, "w", encoding="utf-8").write(",".join(i for i in order if d.get(i) == "approve"))
    return 200, listing()["counts"]


def image(vid, kind):
    """JPEG bytes (max 640 px) of 'cur' (picture in the mp3) or 'new' (outpaint); None when unavailable."""
    if vid not in set(_ids()) or kind not in ("cur", "new"):
        return None
    from PIL import Image
    try:
        if kind == "new":
            im = Image.open(f"{OUT}\\{vid}.png").convert("RGB")
        else:
            from mutagen.id3 import ID3
            t = ID3(f"{LIB}\\{vid}.mp3").getall("APIC")
            if not t:
                return None
            im = Image.open(io.BytesIO(t[0].data)).convert("RGB")
        im.thumbnail((640, 640))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=86)
        return b.getvalue()
    except Exception:
        return None
