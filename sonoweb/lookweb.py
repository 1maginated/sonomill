"""Wallpapers per account (14 Dec 2026, roadmap item 26; spec docs/designs/wallpapers-26.md).

The listener page's look (theme, wallpaper, glass strength, larger text, calm motion) lives in the browser. A listener can
switch on "Keep my look on my account" under You > Appearance; then the look and their own pictures (a main one and an
optional phone one) are kept here, per Navidrome account, and appear on any browser they sign in on.

- Stored in digest/looks/<32 hex of a SHA-256 of the Navidrome user id>/: look.json, desktop.jpg, mobile.jpg. The folder
  comes from the session's user id, never from the request, so an account only ever reaches its own folder.
- Every picture is decoded and saved again as a fresh JPEG (Pillow): JPEG, PNG and WebP only, 60 megapixels at most,
  turned upright from its EXIF orientation, shrunk, and written with no EXIF, GPS, XMP, comment or colour profile.
- listener_dashboard.wallpaper_mb caps both pictures of one account together (default 4 MB);
  listener_dashboard.wallpaper_account switches the feature off for everyone (kept files stay until removed).
"""
import hashlib
import io
import json
import os
import shutil
import time
import warnings
from pathlib import Path
from sonomill.core.durable import replace_retry

WHICH = ("desktop", "mobile")
WALLS = ("none", "orbit-night", "orbit-paper", "groove-kiln", "groove-rose", "dusk", "fern", "city", "own")   # 21 Dec: drawn set first (59)
THEMES = ("auto", "light", "dark")
BOX = {"desktop": (2560, 2560), "mobile": (1440, 3200)}
MAX_UPLOAD = 15_000_000          # bytes sent; the page shrinks a picture before sending, so this is generous
MAX_PIXELS = 60_000_000
PIC = {"desktop": "desktop.jpg", "mobile": "mobile.jpg"}  # fixed file names: the request only picks one of these
FILES = ("look.json", "desktop.jpg", "mobile.jpg")


class LookError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


def root():
    e = os.environ.get("SONO_LOOK_DIR")
    if e:
        return Path(e)
    import sonopaths
    return Path(sonopaths.DIGEST) / "looks"


def _folder(user):
    nd = str((user or {}).get("id") or "")
    if not nd:
        raise LookError(400, "This login has no account to keep a look on.")
    return _inside(hashlib.sha256(("sonomill-look:" + nd).encode("utf-8")).hexdigest()[:32])


def _inside(*parts):
    """A path under root(), checked: the folder name is the account hash and file names come from FILES, so this only
    guards against a bug, never against a listener's input."""
    base = os.path.normpath(os.path.abspath(str(root())))
    full = os.path.normpath(os.path.join(base, *parts))
    if not full.startswith(base + os.sep):
        raise LookError(400, "Bad request.")
    return Path(full)


def _pic(f, which):
    name = PIC.get(which)
    if not name:
        raise LookError(400, "Bad request.")
    return _inside(f.name, name)


def enabled(cfg):
    return bool(cfg.get("wallpaper_account", True))


def cap_bytes(cfg):
    try:
        mb = float(cfg.get("wallpaper_mb", 4))
    except (TypeError, ValueError):
        mb = 4
    return int(min(20, max(1, mb)) * 1_000_000)


def _mb(cfg):
    return "%g MB" % (cap_bytes(cfg) / 1_000_000)


def clean(look):
    look = look if isinstance(look, dict) else {}
    try:
        glass = int(round(float(look.get("glass", 60))))
    except (TypeError, ValueError):
        glass = 60
    return {"theme": look.get("theme") if look.get("theme") in THEMES else "auto",
            "wall": look.get("wall") if look.get("wall") in WALLS else "none",
            "glass": min(100, max(0, glass)),
            "large": bool(look.get("large")),
            "calm": bool(look.get("calm"))}


def _read(folder):
    try:
        d = json.loads(_inside(folder.name, "look.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("keep") is True else None
    except (OSError, ValueError):
        return None


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    replace_retry(tmp, path)


def _version(p):
    try:
        return str(p.stat().st_mtime_ns)
    except OSError:
        return None


def get(user, cfg):
    f = _folder(user)
    d = _read(f)
    pics = {w: (_version(_pic(f, w)) if d else None) for w in WHICH}
    used = sum(_pic(f, w).stat().st_size for w in WHICH if pics[w])
    return {"enabled": enabled(cfg), "keep": bool(d), "look": clean(d.get("look")) if d else None,
            "pictures": pics, "cap_mb": cap_bytes(cfg) / 1_000_000, "used_kb": used // 1000}


def save(user, body, cfg):
    """POST /api/me/look {keep: bool, look: {...}}. keep false deletes the account copy, settings and pictures."""
    if not isinstance(body, dict) or not isinstance(body.get("keep"), bool):
        raise LookError(400, "Bad request.")
    if "look" in body and not isinstance(body["look"], dict):
        raise LookError(400, "Bad request.")
    f = _folder(user)
    if not body["keep"]:
        for name in FILES:
            try:
                _inside(f.name, name).unlink()
            except FileNotFoundError:
                pass
        shutil.rmtree(f, ignore_errors=True)
        return get(user, cfg)
    if not enabled(cfg):
        raise LookError(403, "Keeping your look on your account is switched off on this server.")
    old = _read(f) or {}
    look = clean(dict(old.get("look") or {}, **(body.get("look") or {})))
    _write(_inside(f.name, "look.json"), json.dumps({"keep": True, "look": look, "updated": int(time.time())}).encode("utf-8"))
    return get(user, cfg)


def picture_path(user, which):
    """The account's own stored picture, or None. Only ever inside that account's folder."""
    if which not in WHICH:
        return None
    f = _folder(user)
    p = _pic(f, which)
    return p if _read(f) and p.is_file() else None


def remove_picture(user, which):
    if which not in WHICH:
        raise LookError(400, "Bad request.")
    try:
        _pic(_folder(user), which).unlink()
    except FileNotFoundError:
        pass


def _pil():
    from PIL import Image, ImageOps
    return Image, ImageOps


def _decode(raw):
    try:
        Image, ImageOps = _pil()
    except ImportError:
        raise LookError(503, "This server can't check pictures right now (Pillow isn't installed). Your settings still follow your account.")
    bad = LookError(400, "That file isn't a JPG, PNG or WebP picture.")
    if len(raw) < 16:
        raise bad
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            im = Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP"))
            if im.width * im.height > MAX_PIXELS:
                raise LookError(400, "That picture is too large (over 60 megapixels). Choose a smaller one.")
            im.load()
            im = ImageOps.exif_transpose(im)
    except LookError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise LookError(400, "That picture is too large (over 60 megapixels). Choose a smaller one.")
    except Exception:
        raise bad
    rgb = im.convert("RGB")
    fresh = Image.new("RGB", rgb.size)          # a new image carries no info: no EXIF, XMP, comment or ICC profile
    fresh.paste(rgb)
    return fresh, Image


def _encode(im, Image, which, room, cfg, other):
    im.thumbnail(BOX[which], Image.LANCZOS)
    for scale in (1.0, 0.75, 0.5):
        cur = im if scale == 1.0 else im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
        for q in (82, 72, 62, 52):
            buf = io.BytesIO()
            cur.save(buf, "JPEG", quality=q, optimize=True, progressive=True)
            if buf.tell() <= room:
                return buf.getvalue()
    raise LookError(413, "That picture doesn't fit in your %s for wallpapers%s. Choose a smaller or simpler picture%s." % (
        _mb(cfg), ", next to your other picture" if other else "", ", or remove the other one" if other else ""))


def put_picture(user, which, raw, cfg):
    """POST /api/me/look/picture/<which>: re-encode and keep. Returns the picture's version string."""
    if which not in WHICH:
        raise LookError(400, "Bad request.")
    if not enabled(cfg):
        raise LookError(403, "Keeping your look on your account is switched off on this server.")
    f = _folder(user)
    if not _read(f):
        raise LookError(409, "Turn on Keep my look on my account first.")
    if len(raw) > MAX_UPLOAD:
        raise LookError(413, "That picture is over 15 MB. Choose a smaller one.")
    other_p = _pic(f, "mobile" if which == "desktop" else "desktop")
    other = other_p.stat().st_size if other_p.is_file() else 0
    im, Image = _decode(raw)
    data = _encode(im, Image, which, cap_bytes(cfg) - other, cfg, other)
    dest = _pic(f, which)
    _write(dest, data)
    return _version(dest)
