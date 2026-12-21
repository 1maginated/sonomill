"""The Genre, Title and Artist fields of every audio format Sonomill reads (roadmap 48b, 17 Dec 2026).

Each format keeps these fields in its own place:

    MP3                     ID3 frames TCON (genre), TIT2 (title), TPE1 (artist)
    FLAC, Ogg Vorbis, Opus  Vorbis comments GENRE, TITLE, ARTIST (one entry per value)
    M4A, MP4                atoms \xa9gen, \xa9nam, \xa9ART

The genre tagger, the activity tags and the tempo tags read and write through here. For MP3 nothing changes: the same
frames are read and written in the same way as before (one multi-valued TCON frame saved as ID3v2.4, other frames such as
the cover kept). The genre tagger, the activity tags and the tempo tags list every format here through audio_files()
(roadmap 48a, 18 Dec 2026); ReplayGain still lists MP3s only (docs/designs/existing-libraries-48.md).

mutagen is imported only when a file is opened, so the scripts that import this module still start without it.
"""
from __future__ import annotations

from pathlib import Path

ID3_EXTS = {".mp3"}
VORBIS_EXTS = {".flac", ".ogg", ".oga", ".opus"}
MP4_EXTS = {".m4a", ".mp4"}
EXTS = ID3_EXTS | VORBIS_EXTS | MP4_EXTS

EMPTY = {"title": "", "artist": "", "genre": []}


def kind(path) -> str:
    """'id3', 'vorbis', 'mp4', or '' for a file this module doesn't handle."""
    ext = Path(path).suffix.lower()
    if ext in ID3_EXTS:
        return "id3"
    if ext in VORBIS_EXTS:
        return "vorbis"
    if ext in MP4_EXTS:
        return "mp4"
    return ""


def supported(path) -> bool:
    return bool(kind(path))


def audio_files(root) -> list:
    """Every song under root whose tags this module reads and writes (MP3, FLAC, Ogg, Opus, M4A, MP4), sorted.
    Hidden folders and files (a name starting with ".") are skipped; so are the macOS "._" companion files."""
    root = Path(root)
    out = []
    for p in root.rglob("*"):
        if p.suffix.lower() not in EXTS:
            continue
        try:
            rel = p.relative_to(root).parts
        except ValueError:
            rel = p.parts
        if any(part.startswith(".") for part in rel):
            continue
        if p.is_file():
            out.append(p)
    return sorted(out)


def length(path) -> float:
    """The song's length in seconds, 0 when mutagen can't tell."""
    try:
        return float(_open(path).info.length or 0)
    except Exception:
        return 0.0


def has_cover(path) -> bool:
    """True when the file carries a picture of its own: ID3 APIC frames, FLAC pictures or a METADATA_BLOCK_PICTURE
    comment (Ogg, Opus), or an MP4 covr atom. False when it has none or can't be read. Read only (roadmap 48f)."""
    k = kind(path)
    if not k:
        return False
    try:
        if k == "id3":
            from mutagen.id3 import ID3
            return bool(ID3(str(path)).getall("APIC"))
        f = _open(path)
        if k == "vorbis":
            if getattr(f, "pictures", None):
                return True
            tags = f.tags
            return bool(tags) and any(str(key).lower() == "metadata_block_picture" for key in tags.keys())
        return bool(f.tags and f.tags.get("covr"))
    except Exception:
        return False


def _open(path):
    import mutagen
    f = mutagen.File(str(path))
    if f is None:
        raise ValueError("not an audio file mutagen can read: %s" % Path(path).name)
    return f


def _first(values) -> str:
    return str(values[0]) if values else ""


def read(path) -> dict:
    """{"title", "artist", "genre": [...]} of one song; empty values when the file has no tags."""
    k = kind(path)
    if k == "id3":
        from mutagen.id3 import ID3, ID3NoHeaderError
        try:
            t = ID3(str(path))
        except ID3NoHeaderError:
            return dict(EMPTY, genre=[])

        def first(key):
            return str(t[key].text[0]) if key in t and t[key].text else ""
        genre = [str(g) for g in t["TCON"].text] if "TCON" in t else []
        return {"title": first("TIT2"), "artist": first("TPE1"), "genre": genre}
    if k not in ("vorbis", "mp4"):
        return dict(EMPTY, genre=[])
    tags = _open(path).tags
    if not tags:
        return dict(EMPTY, genre=[])
    if k == "vorbis":
        return {"title": _first(tags.get("title", [])), "artist": _first(tags.get("artist", [])),
                "genre": [str(g) for g in tags.get("genre", [])]}
    return {"title": _first(tags.get("\xa9nam", [])), "artist": _first(tags.get("\xa9ART", [])),
            "genre": [str(g) for g in tags.get("\xa9gen", [])]}


def read_genres(path) -> list:
    return read(path)["genre"]


def write_genres(path, genres) -> None:
    """Replace the Genre field with `genres` (an empty list removes it). Every other field and the cover are kept."""
    genres = [str(g) for g in genres]
    k = kind(path)
    if k == "id3":
        from mutagen.id3 import ID3, ID3NoHeaderError, TCON
        try:
            t = ID3(str(path))
        except ID3NoHeaderError:
            t = ID3()
        t.delall("TCON")
        if genres:
            t.add(TCON(encoding=3, text=genres))   # multi-valued genre frame (ID3v2.4)
        t.save(str(path), v2_version=4)
        return
    if not k:
        raise ValueError("Sonomill can't write tags into %s files yet" % (Path(path).suffix or "these"))
    f = _open(path)
    if f.tags is None:
        f.add_tags()
    key = "genre" if k == "vorbis" else "\xa9gen"
    if k == "mp4" and "gnre" in f.tags:
        del f.tags["gnre"]   # the old numbered genre would otherwise still show in some players
    if genres:
        f.tags[key] = genres
    elif key in f.tags:
        del f.tags[key]
    f.save()


# Title, artist and album together (roadmap 48e step 2, 19 Dec 2026): what Library > Recognise writes after a sound match.
#   MP3                     TIT2, TPE1, TALB
#   FLAC, Ogg Vorbis, Opus  TITLE, ARTIST, ALBUM
#   M4A, MP4                \xa9nam, \xa9ART, \xa9alb
NAME_FIELDS = ("title", "artist", "album")
_ID3_NAMES = {"title": "TIT2", "artist": "TPE1", "album": "TALB"}
_MP4_NAMES = {"title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb"}


def read_names(path) -> dict:
    """{"title", "artist", "album"} of one song, "" for each field it doesn't have."""
    k = kind(path)
    out = dict.fromkeys(NAME_FIELDS, "")
    if k == "id3":
        from mutagen.id3 import ID3, ID3NoHeaderError
        try:
            t = ID3(str(path))
        except ID3NoHeaderError:
            return out
        for f, frame in _ID3_NAMES.items():
            out[f] = str(t[frame].text[0]) if frame in t and t[frame].text else ""
        return out
    if k not in ("vorbis", "mp4"):
        return out
    tags = _open(path).tags
    if not tags:
        return out
    for f in NAME_FIELDS:
        out[f] = _first(tags.get(f if k == "vorbis" else _MP4_NAMES[f], []))
    return out


def write_names(path, values: dict) -> None:
    """Set title, artist and album from `values` (only the keys given; "" removes that field). Every other field and the
    cover are kept."""
    vals = {f: str(values[f]) for f in NAME_FIELDS if f in values}
    k = kind(path)
    if k == "id3":
        from mutagen import id3
        try:
            t = id3.ID3(str(path))
        except id3.ID3NoHeaderError:
            t = id3.ID3()
        for f, v in vals.items():
            frame = _ID3_NAMES[f]
            t.delall(frame)
            if v:
                t.add(getattr(id3, frame)(encoding=3, text=[v]))
        t.save(str(path), v2_version=4)
        return
    if not k:
        raise ValueError("Sonomill can't write tags into %s files yet" % (Path(path).suffix or "these"))
    f = _open(path)
    if f.tags is None:
        f.add_tags()
    for name, v in vals.items():
        key = name if k == "vorbis" else _MP4_NAMES[name]
        if v:
            f.tags[key] = [v]
        elif key in f.tags:
            del f.tags[key]
    f.save()


# ReplayGain (roadmap 48a, 18 Dec 2026): the two values replaygain_scan.py writes, in each format's own place.
#   MP3                     TXXX:REPLAYGAIN_TRACK_GAIN, TXXX:REPLAYGAIN_TRACK_PEAK (as before)
#   FLAC, Ogg Vorbis, Opus  Vorbis comments REPLAYGAIN_TRACK_GAIN, REPLAYGAIN_TRACK_PEAK
#   M4A, MP4                freeform atoms ----:com.apple.iTunes:replaygain_track_gain and ..._peak
RG_KEYS = ("REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK")
_MP4_RG = "----:com.apple.iTunes:"


def _mp4_rg_key(key):
    return _MP4_RG + key.lower()


def read_replaygain(path) -> dict:
    """{key: [values] or None} for both RG_KEYS; None where the file has no such tag."""
    k = kind(path)
    if k == "id3":
        from mutagen.id3 import ID3, ID3NoHeaderError
        try:
            t = ID3(str(path))
        except ID3NoHeaderError:
            return {key: None for key in RG_KEYS}
        return {key: (list(t["TXXX:" + key].text) if ("TXXX:" + key) in t else None) for key in RG_KEYS}
    if not k:
        raise ValueError("Sonomill can't read tags from %s files yet" % (Path(path).suffix or "these"))
    tags = _open(path).tags
    out = {}
    for key in RG_KEYS:
        if not tags:
            out[key] = None
        elif k == "vorbis":
            v = tags.get(key)
            out[key] = [str(x) for x in v] if v else None
        else:
            v = tags.get(_mp4_rg_key(key))
            out[key] = [bytes(x).decode("utf-8", "replace") for x in v] if v else None
    return out


def write_replaygain(path, values: dict) -> None:
    """Set each of RG_KEYS to values[key] (a list of strings), or remove it where the value is None or empty. Every other
    tag and the cover are kept."""
    k = kind(path)
    if k == "id3":
        from mutagen.id3 import ID3, ID3NoHeaderError, TXXX
        try:
            t = ID3(str(path))
        except ID3NoHeaderError:
            t = ID3()
        for key in RG_KEYS:
            t.delall("TXXX:" + key)
            if values.get(key):
                t.add(TXXX(encoding=3, desc=key, text=[str(x) for x in values[key]]))
        t.save(str(path), v2_version=4)
        return
    if not k:
        raise ValueError("Sonomill can't write tags into %s files yet" % (Path(path).suffix or "these"))
    f = _open(path)
    if f.tags is None:
        f.add_tags()
    for key in RG_KEYS:
        name = key if k == "vorbis" else _mp4_rg_key(key)
        want = [str(x) for x in (values.get(key) or [])]
        if want:
            if k == "vorbis":
                f.tags[name] = want
            else:
                from mutagen.mp4 import MP4FreeForm
                f.tags[name] = [MP4FreeForm(x.encode("utf-8")) for x in want]
        elif name in f.tags:
            del f.tags[name]
    f.save()


def _stamp_seconds(stamp):
    """'HH:MM:SS.mmm', 'MM:SS' or plain seconds as a float; None when it isn't a time."""
    total = 0.0
    try:
        for part in str(stamp).strip().split(":"):
            total = total * 60 + float(part)
    except ValueError:
        return None
    return total


def chapters(path) -> list:
    """The song's chapter marks as [(start_seconds, title), ...] sorted by start; [] when it has none or can't be read.
    Read only (roadmap 48i step 1, 18 Dec 2026):

        MP3                     ID3 CHAP frames, the title from each frame's TIT2 sub-frame (yt-dlp's
                                --embed-metadata writes these for a video with chapters)
        FLAC, Ogg Vorbis, Opus  CHAPTERnnn = HH:MM:SS.mmm and CHAPTERnnnNAME comments (the Vorbis chapter convention)
        M4A, MP4                the file's chapters as mutagen reads them (chapter track or Nero chapters)
    """
    k = kind(path)
    if not k:
        return []
    out = []
    try:
        if k == "id3":
            from mutagen.id3 import ID3
            for ch in ID3(str(path)).getall("CHAP"):
                sub = getattr(ch, "sub_frames", None)
                tit = sub.get("TIT2") if sub is not None else None
                title = _first(getattr(tit, "text", None) or [])
                out.append((float(ch.start_time) / 1000.0, title))
        elif k == "vorbis":
            tags = _open(path).tags
            low = {str(key).lower(): val for key, val in (tags.items() if tags else [])}
            for key, val in low.items():
                if not (key.startswith("chapter") and key[7:].isdigit()):
                    continue
                start = _stamp_seconds(_first(val if isinstance(val, list) else [val]))
                if start is None:
                    continue
                name = low.get(key + "name") or []
                out.append((start, _first(name if isinstance(name, list) else [name])))
        else:
            for ch in getattr(_open(path), "chapters", None) or []:
                out.append((float(ch.start), str(ch.title or "")))
    except Exception:
        return []
    return sorted(out, key=lambda c: c[0])
