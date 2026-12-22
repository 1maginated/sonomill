"""Copy every tag of one song onto another file of the same song (roadmap 55 step 2, 22 Dec 2026).

When a better copy takes a song's place it must look like the same song to Navidrome, which recognises a moved song by
its tags (title, album, album artist, track and disc number, release date, MusicBrainz ids). So the new file gets all
of the old file's tags and its pictures, and none of its own:

    copy_all(src, dst)   dst's tags become src's. MP3, FLAC, Ogg, Opus, M4A and MP4, in any pairing.

Loudness tags (ReplayGain, R128, iTunes volume) and the encoder's name belong to the old audio and are left out: the
nightly ReplayGain pass measures the new file. Between two files of one kind the tags are copied as they are. Between
kinds they go through the table below; a tag it doesn't list keeps its own name (an ID3 TXXX field, a freeform MP4
atom). Chapters stay with the MP3 to MP3 case only.
"""
from __future__ import annotations

import base64

from sonomill.tags import formats

_IT = "----:com.apple.iTunes:"
_MB_UFID = "http://musicbrainz.org"

# name in Vorbis comments: (ID3 frame, or TXXX:<name>, MP4 atom)
NAMES = {
    "title": ("TIT2", "\xa9nam"), "artist": ("TPE1", "\xa9ART"), "album": ("TALB", "\xa9alb"),
    "albumartist": ("TPE2", "aART"), "date": ("TDRC", "\xa9day"), "genre": ("TCON", "\xa9gen"),
    "composer": ("TCOM", "\xa9wrt"), "grouping": ("TIT1", "\xa9grp"), "subtitle": ("TIT3", _IT + "SUBTITLE"),
    "originaldate": ("TDOR", _IT + "ORIGINALDATE"), "releasedate": ("TDRL", _IT + "RELEASEDATE"),
    "lyricist": ("TEXT", _IT + "LYRICIST"), "conductor": ("TPE3", _IT + "CONDUCTOR"), "remixer": ("TPE4", _IT + "REMIXER"),
    "bpm": ("TBPM", "tmpo"), "isrc": ("TSRC", _IT + "ISRC"), "label": ("TPUB", _IT + "LABEL"),
    "copyright": ("TCOP", "cprt"), "media": ("TMED", _IT + "MEDIA"), "mood": ("TMOO", _IT + "MOOD"),
    "language": ("TLAN", _IT + "LANGUAGE"), "discsubtitle": ("TSST", _IT + "DISCSUBTITLE"),
    "albumsort": ("TSOA", "soal"), "artistsort": ("TSOP", "soar"), "titlesort": ("TSOT", "sonm"),
    "albumartistsort": ("TSO2", "soaa"), "composersort": ("TSOC", "soco"), "compilation": ("TCMP", "cpil"),
    "artists": ("TXXX:ARTISTS", _IT + "ARTISTS"),
    "musicbrainz_albumid": ("TXXX:MusicBrainz Album Id", _IT + "MusicBrainz Album Id"),
    "musicbrainz_artistid": ("TXXX:MusicBrainz Artist Id", _IT + "MusicBrainz Artist Id"),
    "musicbrainz_albumartistid": ("TXXX:MusicBrainz Album Artist Id", _IT + "MusicBrainz Album Artist Id"),
    "musicbrainz_releasegroupid": ("TXXX:MusicBrainz Release Group Id", _IT + "MusicBrainz Release Group Id"),
    "musicbrainz_releasetrackid": ("TXXX:MusicBrainz Release Track Id", _IT + "MusicBrainz Release Track Id"),
    "releasetype": ("TXXX:MusicBrainz Album Type", _IT + "MusicBrainz Album Type"),
    "releasestatus": ("TXXX:MusicBrainz Album Status", _IT + "MusicBrainz Album Status"),
    "releasecountry": ("TXXX:MusicBrainz Album Release Country", _IT + "MusicBrainz Album Release Country"),
}
_BY_ID3 = {v[0].lower(): k for k, v in NAMES.items()}
_BY_MP4 = {v[1].lower(): k for k, v in NAMES.items()}
PAIRS = {"tracknumber": ("tracktotal", "TRCK", "trkn"), "discnumber": ("disctotal", "TPOS", "disk")}
_TOTALS = {"totaltracks": "tracktotal", "totaldiscs": "disctotal"}
_SKIP = ("replaygain_", "r128_", "itunnorm", "itunsmpb", "encoder", "encoded", "encodersettings", "encoding")


def _left_out(name) -> bool:
    return str(name).lower().startswith(_SKIP)


def _split(value):
    """"3/12" -> ("3", "12"); "3" -> ("3", "")"""
    a, _, b = str(value).partition("/")
    return a.strip(), b.strip()


# ---- reading: {vorbis name: [values]} and [(mime, type, description, bytes)] -----------------------------------------
def _read_id3(path):
    from mutagen.id3 import ID3, ID3NoHeaderError
    try:
        t = ID3(str(path))
    except ID3NoHeaderError:
        return {}, []
    out = {}
    for fr in t.values():
        fid = fr.FrameID
        if fid in ("TRCK", "TPOS"):
            name = "tracknumber" if fid == "TRCK" else "discnumber"
            n, total = _split(fr.text[0] if fr.text else "")
            if n:
                out[name] = [n]
            if total:
                out[PAIRS[name][0]] = [total]
        elif fid == "TXXX":
            if not _left_out(fr.desc):
                out[_BY_ID3.get("txxx:" + fr.desc.lower(), fr.desc.lower())] = [str(x) for x in fr.text]
        elif fid == "UFID":
            if fr.owner == _MB_UFID:
                out["musicbrainz_trackid"] = [fr.data.decode("ascii", "replace")]
        elif fid == "USLT":
            out.setdefault("lyrics", []).append(fr.text)
        elif fid == "COMM":
            if not _left_out(fr.desc):
                out.setdefault("comment", []).extend(str(x) for x in fr.text)
        elif fid.lower() in _BY_ID3:
            vals = fr.genres if fid == "TCON" else fr.text
            out[_BY_ID3[fid.lower()]] = [str(x) for x in vals]
    return out, [(p.mime, int(p.type), p.desc, p.data) for p in t.getall("APIC")]


def _read_vorbis(path):
    from mutagen.flac import Picture
    f = formats._open(path)
    out, pics = {}, [(p.mime, int(p.type), p.desc, p.data) for p in getattr(f, "pictures", None) or []]
    for k in (f.tags.keys() if f.tags else ()):
        name, vals = k.lower(), [str(x) for x in f.tags[k]]
        if name == "metadata_block_picture":
            for v in vals:
                try:
                    p = Picture(base64.b64decode(v))
                    pics.append((p.mime, int(p.type), p.desc, p.data))
                except Exception:
                    continue
            continue
        if _left_out(name):
            continue
        name = _TOTALS.get(name, name)
        if name in PAIRS and vals:
            n, total = _split(vals[0])
            vals = [n]
            if total:
                out.setdefault(PAIRS[name][0], [total])
        out[name] = vals
    return out, pics


def _read_mp4(path):
    tags = formats._open(path).tags or {}
    out, pics = {}, []
    for k, v in tags.items():
        if k == "covr":
            for c in v:
                png = getattr(c, "imageformat", 13) == 14
                pics.append(("image/png" if png else "image/jpeg", 3, "", bytes(c)))
        elif k in ("trkn", "disk"):
            name = "tracknumber" if k == "trkn" else "discnumber"
            n, total = v[0] if v else (0, 0)
            if n:
                out[name] = [str(n)]
            if total:
                out[PAIRS[name][0]] = [str(total)]
        elif k == "cpil":
            if v:
                out["compilation"] = ["1"]
        elif k == "\xa9lyr":
            out["lyrics"] = [str(x) for x in v]
        elif k == "\xa9cmt":
            out["comment"] = [str(x) for x in v]
        elif k.startswith("----:"):
            short = k.rsplit(":", 1)[-1]
            if _left_out(short):
                continue
            name = "musicbrainz_trackid" if short.lower() == "musicbrainz track id" else _BY_MP4.get(k.lower(), short.lower())
            out[name] = [bytes(x).decode("utf-8", "replace") for x in v]
        elif k.lower() in _BY_MP4:
            out[_BY_MP4[k.lower()]] = [str(x) for x in (v if isinstance(v, list) else [v])]
    return out, pics


# ---- writing: the file's own tags go first ---------------------------------------------------------------------------
def _write_id3(path, tags, pics):
    from mutagen import id3
    t = id3.ID3()
    for name, vals in tags.items():
        vals = [v for v in vals if v != ""]
        if not vals or name in ("tracktotal", "disctotal"):
            continue
        if name in PAIRS:
            total = (tags.get(PAIRS[name][0]) or [""])[0]
            t.add(getattr(id3, PAIRS[name][1])(encoding=3, text=[vals[0] + ("/" + total if total else "")]))
        elif name == "musicbrainz_trackid":
            t.add(id3.UFID(owner=_MB_UFID, data=vals[0].encode("ascii", "replace")))
        elif name == "lyrics":
            t.add(id3.USLT(encoding=3, lang="und", desc="", text=vals[0]))
        elif name == "comment":
            t.add(id3.COMM(encoding=3, lang="und", desc="", text=vals))
        else:
            frame = NAMES.get(name, ("TXXX:" + name.upper(),))[0]
            if frame.startswith("TXXX:"):
                t.add(id3.TXXX(encoding=3, desc=frame[5:], text=vals))
            else:
                t.add(getattr(id3, frame)(encoding=3, text=vals))
    for i, (mime, typ, desc, data) in enumerate(pics):
        t.add(id3.APIC(encoding=3, mime=mime, type=typ, desc=desc or ("cover" if not i else "cover %d" % (i + 1)), data=data))
    _save_id3(path, t)


def _save_id3(path, t):
    """t becomes the MP3's only tags: its old ID3 tags and an APEv2 tag (which players also read) go first."""
    from mutagen import apev2, id3
    try:
        apev2.delete(str(path))
    except Exception:
        pass
    id3.delete(str(path))
    t.save(str(path), v2_version=4)


def _write_vorbis(path, tags, pics):
    from mutagen.flac import FLAC, Picture
    f = formats._open(path)
    if f.tags is None:
        f.add_tags()
    f.tags.clear()
    for name, vals in tags.items():
        vals = [v for v in vals if v != ""]
        if vals:
            f.tags[name] = vals
    made = []
    for mime, typ, desc, data in pics:
        p = Picture()
        p.mime, p.type, p.desc, p.data = mime, typ, desc, data
        made.append(p)
    if isinstance(f, FLAC):
        f.clear_pictures()
        for p in made:
            f.add_picture(p)
    elif made:
        f.tags["metadata_block_picture"] = [base64.b64encode(p.write()).decode("ascii") for p in made]
    f.save()


def _write_mp4(path, tags, pics):
    from mutagen.mp4 import MP4Cover, MP4FreeForm
    f = formats._open(path)
    if f.tags is None:
        f.add_tags()
    f.tags.clear()

    def num(v):
        try:
            return int(float(v))
        except ValueError:
            return 0
    for name, vals in tags.items():
        vals = [v for v in vals if v != ""]
        if not vals or name in ("tracktotal", "disctotal"):
            continue
        if name in PAIRS:
            total, _frame, atom = PAIRS[name]
            f.tags[atom] = [(num(vals[0]), num((tags.get(total) or ["0"])[0]))]
        elif name == "lyrics":
            f.tags["\xa9lyr"] = vals
        elif name == "comment":
            f.tags["\xa9cmt"] = vals
        elif name == "compilation":
            f.tags["cpil"] = vals[0] not in ("0", "")
        elif name == "bpm":
            f.tags["tmpo"] = [num(vals[0])]
        else:
            atom = _IT + "MusicBrainz Track Id" if name == "musicbrainz_trackid" else \
                NAMES.get(name, ("", _IT + name.upper()))[1]
            f.tags[atom] = [MP4FreeForm(v.encode("utf-8")) for v in vals] if atom.startswith("----:") else vals
    covers = [MP4Cover(data, imageformat=MP4Cover.FORMAT_PNG if "png" in mime else MP4Cover.FORMAT_JPEG)
              for mime, _t, _d, data in pics if "png" in mime or "jp" in mime]
    if covers:
        f.tags["covr"] = covers
    f.save()


_READ = {"id3": _read_id3, "vorbis": _read_vorbis, "mp4": _read_mp4}
_WRITE = {"id3": _write_id3, "vorbis": _write_vorbis, "mp4": _write_mp4}


def copy_all(src, dst) -> None:
    """dst's tags and pictures become src's (see the module's text). Raises ValueError for a format it can't handle."""
    a, b = formats.kind(src), formats.kind(dst)
    for k, p in ((a, src), (b, dst)):
        if not k:
            raise ValueError("Sonomill can't copy the tags of %s files yet" % (str(p).rsplit(".", 1)[-1] or "these"))
    if a == b == "id3":                      # every frame as it is, chapters and synced lyrics too
        from mutagen.id3 import ID3, ID3NoHeaderError
        try:
            t = ID3(str(src))
        except ID3NoHeaderError:
            t = ID3()
        for key in list(t.keys()):
            fr = t[key]
            if fr.FrameID in ("TSSE", "TENC", "TLEN", "RVA2", "RGAD") or (fr.FrameID in ("TXXX", "COMM") and _left_out(fr.desc)):
                del t[key]
        _save_id3(dst, t)
        return
    tags, pics = _READ[a](src)
    _WRITE[b](dst, tags, pics)
