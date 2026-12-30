r"""sonomill/covers/router.py, was cover_router.py (2 Dec 2026): sort a thumbnail into one of cover_settings.SHAPES and make the CPU covers.

Read-only on the library: it takes a picture and returns a picture. Nothing here touches an MP3 or the live covers
pipeline; covers are written into the MP3s after review (sonomill/covers/ai_review.py). Only numpy and Pillow are needed.

    shape, info = classify(img, has_title=None, text_only=None)
    out = make_cpu_cover(img, "blur_fill", info, size=1000)          # None for AI methods (they go to the AI queue)
    plan = cover_settings.decide(shape, cfg, content="art", title_fits=...)

classify() uses the bar trim the covers job already has (covers_common.trim_bars) plus a sharpness profile that finds a
sharp picture on a blurred copy of itself (the "inset"). Whether a big title or text-only card is present needs a vision
model or the taxonomy labels, so those come in as hints; without hints a wide picture is "wide".
Smart crop uses the sonomill_cover package (smartcrop + YuNet faces) when it is installed, else a numpy edge-energy crop.
"""
import numpy as np
from PIL import Image, ImageFilter, ImageOps

from sonomill.covers import common as covers_common

SQUARE_LO, SQUARE_HI = 0.9, 1.1          # as covers_common.shape_class
SHARP_RATIO = 0.30                        # a blurred side is under 30% of the centre's sharpness
MIN_SIDE = 0.06                           # each blurred side is at least 6% of the width (or height)


def _rgb(img):
    if isinstance(img, np.ndarray):
        img = Image.fromarray(img)
    if not isinstance(img, Image.Image):
        img = Image.open(img)
    return img.convert("RGB")


def _sharp_profile(g, axis):
    """mean absolute Laplacian per column (axis=0) or row (axis=1), lightly smoothed."""
    lap = np.abs(4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:])
    p = lap.mean(axis)
    k = 9
    return np.convolve(np.pad(p, k // 2, mode="edge"), np.ones(k) / k, mode="valid")


def _sharp_span(p):
    """(start, end) of the sharp middle of a profile when both outer parts are blurred, else None."""
    n = len(p)
    if n < 20:
        return None
    centre = np.median(p[int(n * 0.4):int(n * 0.6)])
    if centre <= 0:
        return None
    sharp = p >= SHARP_RATIO * centre
    idx = np.flatnonzero(sharp)
    if not len(idx):
        return None
    a, b = int(idx[0]), int(idx[-1]) + 1
    if a < MIN_SIDE * n or n - b < MIN_SIDE * n:
        return None
    if sharp[: a].any() or sharp[b:].any():
        return None
    return a + 1, b + 1                    # +1: the Laplacian drops one line at each edge


def find_inset(img):
    """(l, t, r, b) of a sharp picture sitting on blurred side (or top/bottom) bands, else None."""
    g = np.asarray(_rgb(img).convert("L"), dtype=np.float32)
    h, w = g.shape
    cols = _sharp_span(_sharp_profile(g, 0))
    rows = _sharp_span(_sharp_profile(g, 1))
    if not cols and not rows:
        return None
    l, r = cols if cols else (0, w)
    t, b = rows if rows else (0, h)
    if (r - l) * (b - t) < 0.15 * w * h:
        return None
    return l, t, r, b


def classify(img, has_title=None, text_only=None, rule=covers_common.RULE):
    """-> (shape, info). info: {"content": box after bars, "inset": box or None, "aspect"}.
    has_title / text_only: hints from the taxonomy labels or a vision model (None = unknown). rule: see covers_common.RULE."""
    im = _rgb(img)
    box, _ = covers_common.trim_bars(im, rule)
    inner = im.crop(box)
    inset = find_inset(inner)
    if inset:
        l, t, r, b = inset
        inset = (box[0] + l, box[1] + t, box[0] + r, box[1] + b)
    use = inset or box
    w, h = use[2] - use[0], use[3] - use[1]
    ar = w / max(1, h)
    info = {"content": box, "inset": inset, "aspect": round(ar, 3)}
    if text_only:
        return "text_card", info
    if SQUARE_LO <= ar <= SQUARE_HI:
        return "square", info
    if inset:
        return "inset_rect", info
    if ar < SQUARE_LO:
        return "inset_rect", info          # a tall picture: treat like a panel (crop it, fill the sides)
    return ("wide_title" if has_title else "wide"), info


# ----------------------------------------------------------------------------------------------------- CPU methods
def _square_box(box, cx=None, cy=None):
    l, t, r, b = box
    w, h = r - l, b - t
    s = min(w, h)
    cx = (l + r) / 2 if cx is None else cx
    cy = (t + b) / 2 if cy is None else cy
    x = int(round(min(max(cx - s / 2, l), r - s)))
    y = int(round(min(max(cy - s / 2, t), b - s)))
    return x, y, x + s, y + s


def centre_crop(im, box):
    return im.crop(_square_box(box))


def text_check(im, box, hints=None):
    """Hints from cover_text (PP-OCR text detector): has_title, text_only, title_fits. {} when it cannot run."""
    try:
        from sonomill.covers import text as cover_text
    except Exception:
        return {}
    r = cover_text.text_hints(im.crop(box))
    out = {k: r[k] for k in ("has_title", "text_only") if k in r}
    if r.get("title_fits") is not None and (hints or {}).get("title_fits") is None:
        out["title_fits"] = r["title_fits"]
    return out


def face_cut(im, box):
    """True when the best square smart crop of a wide picture still cuts a face (so "Smart crop, AI outpaint if a face
    would be cut" should outpaint). None when faces cannot be found (sonomill_cover or its YuNet model missing)."""
    try:
        from sonomill_cover import make_square_cover
        r = make_square_cover(np.asarray(im.crop(box)), mode="smart")
    except Exception:
        return None
    x, y, w, h = r.box
    for f in r.faces or []:
        fx, fy, fw, fh = f
        if fx < x or fy < y or fx + fw > x + w or fy + fh > y + h:
            return True
    return False


def smart_crop(im, box):
    """sonomill_cover's smart crop when installed; else slide the square to the strongest edge energy."""
    try:
        from sonomill_cover import make_square_cover
        r = make_square_cover(np.asarray(im.crop(box)), size=min(box[2] - box[0], box[3] - box[1]), mode="smart")
        return r.image if hasattr(r, "image") else Image.fromarray(np.asarray(r))
    except Exception:
        pass
    sub = np.asarray(im.crop(box).convert("L"), dtype=np.float32)
    h, w = sub.shape
    if abs(w - h) < 2:
        return im.crop(box)
    e = np.abs(np.diff(sub, axis=1))[:-1, :] + np.abs(np.diff(sub, axis=0))[:, :-1]
    if w > h:
        prof, s = e.sum(0), h
    else:
        prof, s = e.sum(1), w
    c = np.concatenate([[0], np.cumsum(prof)])
    win = c[s - 1:] - c[: len(c) - s + 1] if len(prof) >= s - 1 else np.array([0.0])
    # a small pull to the centre so flat pictures stay centred
    pos = np.arange(len(win))
    win = win - 0.15 * win.mean() * np.abs(pos - (len(win) - 1) / 2) / max(1, (len(win) - 1) / 2)
    o = int(np.argmax(win))
    l, t = box[0], box[1]
    return im.crop((l + o, t, l + o + s, t + s) if w > h else (l, t + o, l + s, t + o + s))


def _fill(im, box, how):
    """Keep the whole picture and fill the short sides to a square: a blurred, darkened stretch, or a mirror."""
    pic = im.crop(box)
    w, h = pic.size
    s = max(w, h)
    if how == "mirror":
        a = np.asarray(pic)
        px, py = (s - w) // 2, (s - h) // 2
        a = np.pad(a, ((py, s - h - py), (px, s - w - px), (0, 0)), mode="symmetric")
        out = Image.fromarray(a)
        # soften the mirrored part so the seam reads as background
        bg = out.filter(ImageFilter.GaussianBlur(max(2, s // 80)))
        bg.paste(pic, (px, py))
        return bg
    bg = ImageOps.fit(pic, (s, s)).filter(ImageFilter.GaussianBlur(max(4, s // 25)))
    bg = Image.eval(bg, lambda v: int(v * 0.8))
    bg.paste(pic, ((s - w) // 2, (s - h) // 2))
    return bg


CPU_METHODS = {"crop_square", "centre_crop", "smart_crop", "blur_fill", "mirror_fill", "panel_blur", "panel_mirror"}


def make_cpu_cover(img, method, info, size=1000):
    """The square cover for a CPU method, or None for an AI method / "official_art" / "none" (those are not made here)."""
    if method not in CPU_METHODS:
        return None
    im = _rgb(img)
    box = info.get("inset") or info["content"]
    if method in ("crop_square", "centre_crop"):
        out = centre_crop(im, box)
    elif method == "smart_crop":
        out = smart_crop(im, info["content"] if not info.get("inset") else box)
    elif method in ("blur_fill", "mirror_fill"):
        out = _fill(im, box, method.split("_")[0])
    else:                                                          # panel_blur / panel_mirror: crop the panel, fill its sides
        out = _fill(im, box, method.split("_")[1])
    return out.resize((size, size), Image.LANCZOS)


# ------------------------------------------------------------------------------------------------- original thumbnails
# Owner, 2 Dec 2026: keep every original thumbnail, so an admin can change cover methods later and redo the covers.
# <covers>\orig\<id>.<ext> (the folder the owner's own pipeline already uses). Written once, never overwritten.
import os as _os
import re as _re
from pathlib import Path as _Path

_SAFE_ID = _re.compile(r"^[A-Za-z0-9_.-]{1,128}$")


def orig_dir(covers=None):
    if covers is None:
        import sonopaths
        covers = sonopaths.COVERS
    return _Path(covers) / "orig"


def original_path(vid, covers=None):
    """The stored original for an id, or None."""
    if not _SAFE_ID.match(vid or ""):
        return None
    d = orig_dir(covers)
    for ext in (".jpg", ".webp", ".png", ".jpeg"):
        p = d / (vid + ext)
        if p.exists():
            return p
    return None


def save_original(vid, data, ext=".jpg", covers=None):
    """Keep the original thumbnail (bytes or a path). Never replaces one already kept. -> its path."""
    if not _SAFE_ID.match(vid or ""):
        raise ValueError("bad id")
    have = original_path(vid, covers)
    if have:
        return have
    d = orig_dir(covers)
    d.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, (bytes, bytearray)):
        src = _Path(data)
        ext = src.suffix.lower() or ext
        data = src.read_bytes()
    p = d / (vid + ext)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(bytes(data))
    _os.replace(tmp, p)
    return p


def render(vid, cfg=None, covers=None, size=1000, **hints):
    """Plan (and for CPU methods, make) the cover for one id from its kept original, with the current settings.
    hints: has_title, text_only, content ("art"|"live"), title_fits, face_cut, official_art, official_upload.
    -> (plan, image or None). Used by "Redo covers with these settings"; writes nothing."""
    from sonomill.covers import settings as cover_settings
    p = original_path(vid, covers)
    if p is None:
        return {"method": "none", "ai": False, "why": "no original kept for this song"}, None
    im = _rgb(p)
    shape, info = classify(im, has_title=hints.get("has_title"), text_only=hints.get("text_only"))
    if hints.get("has_title") is None and hints.get("text_only") is None and shape in ("wide", "square"):
        hints.update(text_check(im, info["content"], hints))
        shape, info = classify(im, has_title=hints.get("has_title"), text_only=hints.get("text_only"))
    if hints.get("face_cut") is None and shape == "wide":
        hints["face_cut"] = face_cut(im, info["content"])
    plan = cover_settings.decide(shape, cfg, content=hints.get("content") or "unknown", title_fits=hints.get("title_fits"),
                                 face_cut=hints.get("face_cut"), official_art=bool(hints.get("official_art")),
                                 official_upload=bool(hints.get("official_upload")))
    plan["shape"] = shape
    return plan, make_cpu_cover(im, plan["method"], info, size=size)


# ------------------------------------------------------------------------------------------------------ new songs
YT_THUMBS = ("maxresdefault", "sddefault", "hqdefault")


def _http(url, timeout=20):                                   # replaced in tests
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Sonomill cover keeper"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_youtube_original(vid, covers=None):
    """Keep the best YouTube thumbnail that exists (maxres, then sd, then hq; YouTube's 120x90 grey placeholder counts as
    missing). -> path, or None when nothing could be fetched. Does nothing when one is already kept."""
    have = original_path(vid, covers)
    if have:
        return have
    import io
    for name in YT_THUMBS:
        try:
            data = _http("https://i.ytimg.com/vi/%s/%s.jpg" % (vid, name))
            w, h = Image.open(io.BytesIO(data)).size
        except Exception:
            continue
        if w > 120 and h > 90:
            return save_original(vid, data, ".jpg", covers)
    return None


def _tags(mp3):
    """(title, artist, seconds) from an MP3's tags; sync stores the uploader as the artist."""
    try:
        import mutagen
        f = mutagen.File(str(mp3), easy=True)
        g = lambda k: ((f.tags or {}).get(k) or [""])[0] if f is not None else ""
        return g("title"), g("artist"), float(getattr(getattr(f, "info", None), "length", 0) or 0)
    except Exception:
        return "", "", 0.0


def _official_art(title, artist, seconds):
    """JPEG bytes of the Cover Art Archive front for a strict MusicBrainz match, else None."""
    try:
        from sonomill.fetch import extsources
        mb = extsources.mb_match(title, artist, seconds, extsources.settings())
        rel = mb.get("release") if mb.get("status") == "matched" else None
        if not rel:
            return None
        for url in ("https://coverartarchive.org/release/%s/front-500" % rel, "https://coverartarchive.org/release/%s/front" % rel):
            try:
                return extsources.square_jpeg(extsources._http_bytes(url))[0]
            except Exception:
                continue
    except Exception:
        return None
    return None


def queue_ai(vid, plan, covers=None):
    """Note a song whose cover needs AI outpaint (the AI runner reads <covers>\\ai-queue.jsonl)."""
    import json, time
    d = orig_dir(covers).parent
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "ai-queue.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"id": vid, "method": plan["method"], "shape": plan.get("shape"), "why": plan.get("why"),
                            "t": int(time.time())}) + "\n")


def apply_new_cover(vid, mp3, cfg=None, covers=None, log=print):
    """After a new song is downloaded: keep its original thumbnail, then give it the cover the admin's settings ask for.
    CPU covers are embedded at once; AI covers keep the downloader's centre crop for now and join the AI queue; official
    art (when switched on) replaces everything. Best effort: any failure leaves the downloader's cover in place.
    Every cover written is noted (changes.py), so Library > Cover review lists it with an Undo.
    -> the plan dict."""
    import io
    from sonomill.covers import changes
    from sonomill.covers import settings as cover_settings
    cfg = cfg or cover_settings.load()
    if not cfg["enabled"]:
        return {"method": "none", "ai": False, "why": "cover processing is off"}
    try:
        if not fetch_youtube_original(vid, covers):
            return {"method": "none", "ai": False, "why": "no thumbnail could be fetched"}
        title, artist, secs = _tags(mp3)
        hints = {}
        if cfg["official_art"] != "off":
            channel = artist                                     # the uploader
            name = channel[:-8] if channel.lower().endswith(" - topic") else channel
            official = cover_settings.is_official_upload(channel, name, title)
            if cfg["official_art"] == "all_matches" or official:
                jpg = _official_art(title, name, secs)
                if jpg:
                    changes.write(vid, mp3, jpg, "official", "official_art", covers)
                    log("cover %s: official art" % vid)
                    return {"method": "official_art", "ai": False, "why": "official album art from Cover Art Archive"}
        plan, img = render(vid, cfg, covers, **hints)
        if img is not None:
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=92)
            changes.write(vid, mp3, buf.getvalue(), changes.how_of(plan["method"]), plan["method"], covers)
        elif plan.get("ai"):
            queue_ai(vid, plan, covers)
        log("cover %s: %s (%s)" % (vid, plan["method"], plan.get("why")))
        return plan
    except Exception as e:
        log("cover %s: left as downloaded (%s)" % (vid, type(e).__name__))
        return {"method": "none", "ai": False, "why": "error: %s" % type(e).__name__}


# ------------------------------------------------------------------------------------------------- redo with settings
def redo(lib=None, covers=None, apply=False, limit=0, log=print):
    """Rebuild covers from the kept originals with the current settings. Dry run unless apply: counts per method.
    With apply, each MP3's old cover is first saved to <covers>\\backup\\<id>.jpg (kept once, never overwritten), then the
    new CPU cover is embedded. AI covers join the AI queue. -> {"methods": {...}, "changed": n, "no_original": n}."""
    import io
    from collections import Counter
    from sonomill.covers import changes
    from sonomill.covers import settings as cover_settings
    if lib is None:
        import sonopaths
        lib = sonopaths.LIB
    cfg = cover_settings.load(True)
    counts, changed, missing = Counter(), 0, 0
    for dp, _, fs in _os.walk(str(lib)):
        for fn in fs:
            if not fn.lower().endswith(".mp3"):
                continue
            vid = fn[:-4]
            if not original_path(vid, covers):
                missing += 1
                continue
            plan, img = render(vid, cfg, covers)
            counts[plan["method"]] += 1
            if not apply:
                continue
            mp3 = _os.path.join(dp, fn)
            if img is not None:
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=92)
                changes.write(vid, mp3, buf.getvalue(), changes.how_of(plan["method"]), plan["method"], covers)
                changed += 1
            elif plan.get("ai"):
                queue_ai(vid, plan, covers)
            if limit and changed >= limit:
                break
    res = {"methods": dict(counts), "changed": changed, "no_original": missing, "applied": bool(apply)}
    log(res)
    return res


def _backup_cover(vid, mp3, covers=None):
    """Keep the song's picture in <covers>\\backup, unless one is kept already. -> True when there is one to go back to, False when
    the song had no picture, None when its tags can't be read."""
    try:
        from mutagen.id3 import ID3
        pics = ID3(str(mp3)).getall("APIC")
    except Exception:
        return None
    if not pics:
        return False
    d = orig_dir(covers).parent / "backup"
    d.mkdir(parents=True, exist_ok=True)
    p = d / (vid + ".jpg")
    if not p.exists():
        from sonomill.core.durable import replace_retry
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(pics[0].data)
        replace_retry(tmp, p)                                  # never half a picture: this is the only way back
    return True


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser(description="Redo covers from the kept original thumbnails with the admin's cover settings.")
    ap.add_argument("cmd", choices=["redo"])
    ap.add_argument("--apply", action="store_true", help="write the new covers (default: dry run, counts only)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--result", help="also write the result as JSON here (the dashboard's Redo button reads it)")
    a = ap.parse_args()
    import time as _t
    t0 = _t.time()
    r = redo(apply=a.apply, limit=a.limit, log=lambda r: print(json.dumps(r) if isinstance(r, dict) else r))
    if a.result:
        r.update(started=int(t0), finished=int(_t.time()))
        _Path(a.result).write_text(json.dumps(r), encoding="utf-8")
