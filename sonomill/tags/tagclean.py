r"""tagclean.py (9 Dec 2026, first-install rough edges): sensible Title and Artist tags for new YouTube downloads.

yt-dlp writes the whole video title as Title and Album and the channel as Artist ("Kordhell - Murder In My Mind (Official
Music Video)" by "Phonk Uploads"). Right after a download, this splits it the way the rest of Sonomill already does
(songid.split_title: a "<name> - Topic" channel names the artist, else the first " - " outside brackets, junk brackets such
as "(Official Video)" dropped, version brackets such as "(Slowed)" kept; extsources.clean_title drops "[FREE DL]" style promo):

    Title  = Album = "Murder In My Mind"        Artist = "Kordhell"
    TXXX:SONOMILL_ORIGINAL_TITLE = the video title      TXXX:SONOMILL_UPLOADER = the channel

The SONOMILL_* frames are the ones extsources.py already writes for SoundCloud and Bandcamp, so nothing is lost, and
artist-evidence.py / artist-tagger.py read the channel and the full title from them. The UPLOADER frame stays
artist-tagger.py's own (it marks a file that pass has finished), so its later, better-informed pass still runs.

A song that was asked for from an album gets that album's name instead of its own (name_album, 30 Dec 2026).

A file that already has SONOMILL_ORIGINAL_TITLE is left alone, so running it twice changes nothing. config.json
"clean_tags": false (or SONO_CLEAN_TAGS=0) keeps yt-dlp's raw tags. Only .mp3 files (what the YouTube download makes).

    python -m sonomill.tags.tagclean <file.mp3> [...]          clean these files now (e.g. songs downloaded before 9 Dec 2026)
    python -m sonomill.tags.tagclean --dry-run <file.mp3> ...  show what would change, write nothing
    python -m sonomill.tags.tagclean --undo <file.mp3> [...]   put yt-dlp's raw Title, Album and Artist back (from the SONOMILL_* frames)
"""
import os, sys
from pathlib import Path

import sonomill.tags  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths  # noqa: E402

ORIG, UPL = "SONOMILL_ORIGINAL_TITLE", "SONOMILL_UPLOADER"


def enabled():
    v = os.environ.get("SONO_CLEAN_TAGS")
    if v is not None and v.strip():
        return sonopaths._as_bool(v, True)
    return sonopaths._as_bool(sonopaths.CFG.get("clean_tags", True), True)


def split(title, channel):
    """(artist, title) for a video title and its channel, with the same rules as extsources and Discovery."""
    try:
        from sonomill.fetch.extsources import clean_title
        title = clean_title(title)
    except Exception:
        pass
    from sonomill.tags import songid
    artist, song = songid.split_title(title, channel)
    return (artist or channel or "").strip(), (song or title or "").strip()


def _text(tags, key):
    fr = tags.getall(key)
    return str(fr[0].text[0]).strip() if fr and fr[0].text else ""


def clean_youtube_tags(path, dry=False):
    """Rewrite Title, Album and Artist of one freshly downloaded YouTube .mp3. -> True when the file changed (or would)."""
    path = Path(path)
    if path.suffix.lower() != ".mp3" or not enabled():
        return False
    from mutagen.id3 import ID3, ID3NoHeaderError, TALB, TIT2, TPE1, TXXX
    try:
        t = ID3(str(path))
    except ID3NoHeaderError:
        return False
    if t.getall("TXXX:" + ORIG) or t.getall("TXXX:UPLOADER"):    # done before, or artist-tagger.py already decided
        return False
    raw, channel = _text(t, "TIT2"), _text(t, "TPE1")
    if not raw:
        return False
    artist, song = split(raw, channel)
    if dry:
        print("%s: Artist %r -> %r, Title %r -> %r" % (path.name, channel, artist or channel, raw, song))
        return True
    t.setall("TXXX:" + ORIG, [TXXX(encoding=3, desc=ORIG, text=[raw])])
    if channel:
        t.setall("TXXX:" + UPL, [TXXX(encoding=3, desc=UPL, text=[channel])])
    t.setall("TIT2", [TIT2(encoding=3, text=[song])])
    t.setall("TALB", [TALB(encoding=3, text=[song])])
    if artist:
        t.setall("TPE1", [TPE1(encoding=3, text=[artist])])
    t.save(str(path), v2_version=4)
    return True


def name_album(path, album):
    """Put a new download into the album it was asked for from: {"title", "artist", "track"} (sonoweb/reqqueue.album_for).
    Navidrome groups an album by its name and its album artist, so the album artist is written too: a guest named on one song
    would split the album otherwise. -> True when the file changed."""
    path = Path(path)
    if not album or not album.get("title") or path.suffix.lower() != ".mp3" or not enabled():
        return False
    from mutagen.id3 import ID3, ID3NoHeaderError, TALB, TPE2, TRCK
    try:
        t = ID3(str(path))
    except ID3NoHeaderError:
        return False
    t.setall("TALB", [TALB(encoding=3, text=[album["title"]])])
    if album.get("artist"):
        t.setall("TPE2", [TPE2(encoding=3, text=[album["artist"]])])
    if album.get("track"):
        t.setall("TRCK", [TRCK(encoding=3, text=[str(album["track"])])])
    t.save(str(path), v2_version=4)
    return True


def undo(path):
    """Put back what yt-dlp wrote (Title = Album = video title, Artist = channel). -> True when the file changed.
    A file artist-tagger.py has since written (UPLOADER frame) keeps its Artist; use artist-tagger.py's own rollback."""
    from mutagen.id3 import ID3, TALB, TIT2, TPE1
    t = ID3(str(path))
    raw, channel = _text(t, "TXXX:" + ORIG), _text(t, "TXXX:" + UPL)
    if not raw:
        return False
    t.setall("TIT2", [TIT2(encoding=3, text=[raw])])
    t.setall("TALB", [TALB(encoding=3, text=[raw])])
    if channel and not t.getall("TXXX:UPLOADER"):
        t.setall("TPE1", [TPE1(encoding=3, text=[channel])])
    t.delall("TXXX:" + ORIG)
    t.delall("TXXX:" + UPL)
    t.save(str(path), v2_version=4)
    return True


def evidence_fields(path_or_tags):
    """(uploader, video title) as artist-evidence.py needs them: artist-tagger's UPLOADER frame, else the channel kept here,
    else today's Artist; the original video title kept here, else today's Title."""
    t = path_or_tags
    if not hasattr(t, "getall"):
        from mutagen.id3 import ID3
        t = ID3(str(path_or_tags))
    up = _text(t, "TXXX:UPLOADER") or _text(t, "TXXX:" + UPL) or _text(t, "TPE1")
    return up, _text(t, "TXXX:" + ORIG) or _text(t, "TIT2")


def main(argv=None):
    files = list(argv if argv is not None else sys.argv[1:])
    if {"-h", "--help"} & set(files):
        print("usage: tagclean.py [--dry-run | --undo] FILE [FILE ...]\n\n" + __doc__)
        return 0
    mode = files.pop(0) if files and files[0] in ("--dry-run", "--undo") else ""
    if not files:
        print(__doc__)
        return 2
    n = 0
    for f in files:
        try:
            if (undo(f) if mode == "--undo" else clean_youtube_tags(f, dry=mode == "--dry-run")):
                n += 1
                print({"--undo": "restored", "--dry-run": "would clean"}.get(mode, "cleaned"), f)
        except Exception as e:
            print("skipped %s (%s)" % (f, type(e).__name__))
    print("%d of %d file(s) %s" % (n, len(files), "would change" if mode == "--dry-run" else "changed"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
