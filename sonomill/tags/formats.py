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
