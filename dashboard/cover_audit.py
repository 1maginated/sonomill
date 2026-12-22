"""Local-only, read-only inventory of artwork in the active music library.

Audio files and tags are opened only for reading. The only persistent write is
the maintainer's explicit flag list under the configured Navidrome data folder.
"""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

import common
from sonomill.core.durable import replace_retry

_ROOT = Path(common.LIB)
_FLAGS = Path(common.NAV) / "cover-audit-flags.json"
_EXTS = {".mp3", ".flac", ".m4a", ".mp4", ".ogg", ".oga", ".opus", ".wav",
         ".aif", ".aiff", ".wma", ".ape", ".wv", ".mka", ".tta"}
_SIDEcars = ("cover.jpg", "cover.jpeg", "cover.png", "cover.webp", "folder.jpg", "folder.jpeg",
             "folder.png", "folder.webp", "front.jpg", "front.png", "albumart.jpg", "album.jpg")
_ISSUES = {"crop", "text_or_logo", "wrong_subject", "low_quality", "other"}
_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_SCAN = {"at": 0.0, "items": [], "by_id": {}}
_SCAN_LOCK = threading.Lock()
_FLAGS_LOCK = threading.Lock()
_IMAGE_CACHE = OrderedDict()
_IMAGE_LOCK = threading.Lock()
_PAGE_MAX = 64
_IMAGE_MAX = 30 * 1024 * 1024
_FLAG_BACKUPS = 5


def _inside(path, root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (OSError, ValueError):
        return False


def _first(value):
    if hasattr(value, "text"):
        value = value.text
    if isinstance(value, (list, tuple)):
        value = next((v for v in value if v is not None), "")
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return str(value or "").strip()


def _metadata(path):
    from mutagen import File

    audio = File(str(path), easy=False)
    tags = getattr(audio, "tags", None) if audio is not None else None

    def tag(*names):
        if tags is None:
            return ""
        for name in names:
            try:
                value = tags.get(name)
                if value is None and hasattr(tags, "getall"):
                    frames = tags.getall(name)
                    value = frames[0] if frames else None
                value = _first(value)
                if value:
                    return value
            except Exception:
                continue
        return ""

    title = tag("TIT2", "title", "©nam")
    artist = tag("TPE1", "artist", "©ART")
    album = tag("TALB", "album", "©alb")
    pictures = []
    if audio is not None:
        pictures.extend(getattr(audio, "pictures", ()) or ())
    if tags is not None:
        try:
            pictures.extend(tags.getall("APIC"))
        except Exception:
            pass
        try:
            for key, value in tags.items():
                key = str(key).casefold()
                values = value if isinstance(value, (list, tuple)) else (value,)
                for item in values:
                    if key == "metadata_block_picture":
                        raw = item if isinstance(item, bytes) else str(item).encode("ascii", "ignore")
                        try:
                            from mutagen.flac import Picture
                            pictures.append(Picture(base64.b64decode(raw)))
                        except Exception:
                            continue
                    elif key == "covr" or key.startswith("apic"):
                        pictures.append(item)
        except Exception:
            pass
    art = next((getattr(pic, "data", pic if isinstance(pic, bytes) else None)
                for pic in pictures
                if isinstance(getattr(pic, "data", pic if isinstance(pic, bytes) else None), bytes)), None)
    return {"title": title, "artist": artist, "album": album}, art


def _art_info(raw):
    if not raw or len(raw) > _IMAGE_MAX:
        return None
    try:
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as image:
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
        return width, height
    except Exception:
        return None


def _folder_art(path):
    try:
        names = {p.name.casefold(): p for p in path.parent.iterdir() if p.is_file()}
    except OSError:
        return None
    for name in _SIDEcars:
        candidate = names.get(name)
        if candidate and _inside(candidate, _ROOT):
            return candidate
    return None


def _folder_info(path, cache):
    """(sidecar path, (width, height)) for the folder's cover file, read once per folder per scan (BUG-10, 7 Dec 2026)."""
    key = path.parent
    if cache is not None and key in cache:
        return cache[key]
    sidecar, info = _folder_art(path), None
    if sidecar:
        try:
            info = _art_info(sidecar.read_bytes())
        except OSError:
            info = None
    if cache is not None:
        cache[key] = (sidecar, info)
    return sidecar, info


def _build_item(path, root, folder_cache=None):
    try:
        stat = path.stat()
        if not path.is_file() or not _inside(path, root):
            return None
        relative = path.relative_to(root).as_posix()
        metadata, embedded = _metadata(path)
        embedded_info = _art_info(embedded)
        sidecar = None
        sidecar_info = None
        if embedded_info:
            state, source, art_source, dims = "embedded", path, "embedded", embedded_info
        else:
            sidecar, sidecar_info = _folder_info(path, folder_cache)
            if sidecar:
                if sidecar_info:
                    state, source, art_source, dims = "folder art", sidecar, "folder", sidecar_info
                elif embedded or sidecar:
                    state, source, art_source, dims = "invalid", None, None, None
                else:
                    state, source, art_source, dims = "missing", None, None, None
            elif embedded:
                state, source, art_source, dims = "invalid", None, None, None
            else:
                state, source, art_source, dims = "missing", None, None, None
        ident = hashlib.sha256(relative.encode("utf-8", "replace")).hexdigest()[:32]
        source_mtime = source.stat().st_mtime if source else stat.st_mtime
        return {"id": ident, "relative": relative, "title": metadata["title"] or path.stem,
                "artist": metadata["artist"], "album": metadata["album"], "format": path.suffix.lstrip(".").lower(),
                "state": state, "width": dims[0] if dims else None, "height": dims[1] if dims else None,
                "mtime": int(max(stat.st_mtime, source_mtime)), "source": str(source) if source else None,
                "art_source": art_source,
                "_size": stat.st_size}
    except (OSError, ValueError):
        return None


def _scan(force=False):
    now = time.monotonic()
    if not force and _SCAN["items"] and now - _SCAN["at"] < 30:
        return _SCAN["items"]
    with _SCAN_LOCK:
        now = time.monotonic()
        if not force and _SCAN["items"] and now - _SCAN["at"] < 30:
            return _SCAN["items"]
        root = _ROOT.resolve()
        items = []
        folder_cache = {}
        if root.is_dir():
            for folder, dirs, files in os.walk(root, followlinks=False):
                dirs[:] = [name for name in dirs if name not in {".git", "__pycache__", "covers-cache"}]
                for name in files:
                    path = Path(folder) / name
                    if path.suffix.casefold() not in _EXTS or not _inside(path, root):
                        continue
                    item = _build_item(path, root, folder_cache)
                    if item:
                        items.append(item)
        items.sort(key=lambda item: (item["artist"].casefold(), item["album"].casefold(), item["title"].casefold(), item["relative"].casefold()))
        _SCAN.update(at=time.monotonic(), items=items, by_id={item["id"]: item for item in items})
        with _IMAGE_LOCK:
            _IMAGE_CACHE.clear()
        return items


def _read_flags():
    try:
        data = json.loads(_FLAGS.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        # IDs used to case-fold paths. Re-key saved flags by their stored relative path
        # so existing reviews survive the move to case-sensitive IDs.
        items = _scan()
        current_ids = {item["relative"]: item["id"] for item in items}
        folded_ids = {}
        for item in items:
            folded_ids.setdefault(item["relative"].casefold(), []).append(item["id"])
        migrated = {}
        for ident, flag in data.items():
            relative = flag.get("relative") if isinstance(flag, dict) else None
            current_id = current_ids.get(relative)
            if current_id is None and isinstance(relative, str):
                matches = folded_ids.get(relative.casefold(), ())
                if len(matches) == 1:
                    current_id = matches[0]
            migrated[current_id or ident] = flag
        return migrated
    except (OSError, ValueError):
        return {}


def _flag_write(flags):
    _FLAGS.parent.mkdir(parents=True, exist_ok=True)
    if _FLAGS.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = _FLAGS.with_name(_FLAGS.name + ".bak-cover-audit-" + stamp)
        shutil.copy2(_FLAGS, backup)
        # BUG-10 (7 Dec 2026): one backup per click used to pile up forever; keep the newest few
        olds = sorted(_FLAGS.parent.glob(_FLAGS.name + ".bak-cover-audit-*"), key=lambda p: p.name)
        for stale in olds[:-_FLAG_BACKUPS]:
            try:
                stale.unlink()
            except OSError:
                pass
    fd, name = tempfile.mkstemp(prefix="cover-audit-", suffix=".tmp", dir=str(_FLAGS.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(flags, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        replace_retry(name, _FLAGS)
    finally:
        try:
            os.unlink(name)
        except OSError:
            pass


def listing(offset=0, limit=32, query="", flagged_only=False, refresh=False):
    offset, limit = int(offset), int(limit)
    if offset < 0 or limit < 1:
        raise ValueError("offset and limit must be positive")
    limit = min(limit, _PAGE_MAX)
    query = str(query or "").strip().casefold()[:200]
    items = _scan(force=bool(refresh))
    flags = _read_flags()
    matches = []
    flagged_count = 0
    for item in items:
        flag = flags.get(item["id"])
        if isinstance(flag, dict):
            flagged_count += 1
        haystack = " ".join((item["title"], item["artist"], item["album"], item["relative"])).casefold()
        if query and query not in haystack:
            continue
        if flagged_only and not isinstance(flag, dict):
            continue
        row = {key: value for key, value in item.items()
               if not key.startswith("_") and key not in {"source", "art_source"}}
        row["flag"] = flag if isinstance(flag, dict) else None
        matches.append(row)
    return {"total": len(matches), "flagged": flagged_count, "items": matches[offset:offset + limit],
            "offset": offset, "limit": limit}


def image(ident):
    ident = str(ident or "")
    if not _ID_RE.fullmatch(ident):
        return None
    items = _scan()
    item = _SCAN["by_id"].get(ident)
    if not item or not item.get("source") or not _inside(item["source"], _ROOT):
        return None
    cache_key = (ident, item["mtime"])
    with _IMAGE_LOCK:
        cached = _IMAGE_CACHE.get(cache_key)
        if cached is not None:
            _IMAGE_CACHE.move_to_end(cache_key)
            return cached
    try:
        if item["art_source"] == "folder":
            if Path(item["source"]).stat().st_size > _IMAGE_MAX:
                return None
            raw = Path(item["source"]).read_bytes()
        else:
            _, raw = _metadata(Path(item["source"]))
        if not raw or len(raw) > _IMAGE_MAX:
            return None
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(raw)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((640, 640), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            image.save(out, format="JPEG", quality=84, optimize=True)
            data = out.getvalue()
        with _IMAGE_LOCK:
            _IMAGE_CACHE[cache_key] = data
            _IMAGE_CACHE.move_to_end(cache_key)
            while len(_IMAGE_CACHE) > 64:
                _IMAGE_CACHE.popitem(last=False)
        return data
    except Exception:
        return None


def set_flag(ident, flagged, issues=None, note=""):
    ident = str(ident or "")
    if not _ID_RE.fullmatch(ident) or not isinstance(flagged, bool):
        return False, "invalid cover id or flag"
    _scan()
    item = _SCAN["by_id"].get(ident)
    if not item:
        return False, "cover is no longer in the active library"
    if not isinstance(issues, list):
        issues = []
    issues = sorted({str(issue) for issue in issues if str(issue) in _ISSUES})
    note = str(note or "")[:500]
    with _FLAGS_LOCK:
        flags = _read_flags()
        if flagged:
            flags[ident] = {"relative": item["relative"], "issues": issues, "note": note,
                            "updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        else:
            flags.pop(ident, None)
        try:
            _flag_write(flags)
        except OSError as exc:
            return False, "could not save flags (%s)" % type(exc).__name__
    return True, ""


def export_flags():
    items = _scan()
    flags = _read_flags()
    result = []
    for item in items:
        flag = flags.get(item["id"])
        if not isinstance(flag, dict):
            continue
        result.append({"id": item["id"], "relative": item["relative"], "state": item["state"],
                       "title": item["title"], "artist": item["artist"], "album": item["album"],
                       "format": item["format"], "issues": flag.get("issues", []), "note": flag.get("note", ""),
                       "updated": flag.get("updated", "")})
    return {"schema": "sonomill.cover-audit.v1", "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "count": len(result), "items": result,
            "model_review": "Use these relative paths with a local vision model or Claude Code workflow as desired; this export is created on the server and is not uploaded automatically."}
