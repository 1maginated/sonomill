# Existing libraries (roadmap item 48): plan for approval

16 Dec 2026, paths brought up to date 17 Dec after cleanup stage 4. Plan only for 48a, 48c and 48d; 48b (formats) is built
on its own PR because it changes nothing until 48a switches the jobs over. Background: the owner's 16 Dec branding change repositioned Sonomill as an all-in-one companion
for Navidrome, and the main critique it answers is from people who already fill Navidrome another way. The checks behind
[EXISTING-LIBRARY.md](../EXISTING-LIBRARY.md) found five gaps; this plan closes them in order.

## What is wrong today

| Gap | Where in the code | What a person with their own collection sees |
|---|---|---|
| Songs are known only by their file name | `digest.vid_of`, `songid.video_id`, `daily-mixes.py`, `taste.py`, `sonomill/tags/genre_tagger.video_id`, `embed-songs.py`, `embed-opening.py`, `discovery.py` all key a song by its file name without the extension | Two `01 Intro.flac` files in different albums are one song to the mixes and the taste layer: plays, likes and genres of one land on the other |
| MP3 only | `sonomill/tags/genre_tagger.AUDIO_EXTS = {".mp3"}`, `daily-mixes.scan` (`*.mp3`), `sonomill/audio/replaygain_scan`, `sonomill/audio/tempo_tags`, `activity_tags`, `sonomill/tags/artist_evidence`, `similar.py` | FLAC, M4A, Opus and Ogg songs never get genres, never reach a daily mix and never get ReplayGain |
| No switch for writing into files | the tag jobs are steps of the playlist and nightly jobs | Writing genres and ReplayGain into a collection someone curated by hand is all or nothing |
| No shared library | `listener_library.py` gives each listener their own library and its check flags any other | A family that wants everyone to see one collection gets a warning, and adding a listener removes the shared library from them |
| Covers | the cover jobs work on Sonomill's own downloads | Songs Sonomill didn't add keep the cover they have |

## 48a. One song key

A new `songkey.py` (standard library only, next to `sonopaths.py`) with one function, `songkey.of(path)`:

- A file Sonomill added keeps its key exactly as today: the file name without the extension when it is a YouTube id
  (11 characters), `sc-...` or `bc-...`. **Nothing changes for the owner's library**: no data moves, no history is lost.
- Any other file gets `f-` and 16 hex characters of a hash of its path inside the library (forward slashes, lower case),
  for example `f-3a9c0e17b2d4c851`. Two `01 Intro.flac` files in different album folders get different keys.

Every place in the table above calls `songkey.of` (`songid.video_id` becomes a wrapper too) instead of taking the file name. `digest.vid_of` becomes a thin
wrapper so its many callers keep working. Reports and lists that show a key to a person show the title instead, as they
already do for Sonomill's own songs.

The cost: a song in someone's own collection is known by where it sits, so moving or renaming it starts its plays and
likes in Sonomill over. Navidrome itself works the same way unless its persistent ID setting is turned on. A later step
could follow Navidrome's own song ID instead; it is left out now because Navidrome's ID changes with its settings and
version, and Sonomill's jobs also run on files Navidrome hasn't scanned yet.

Tests: keys for each kind of name, the same name in two folders, Windows and POSIX paths giving the same key, and a
check that every key in the owner-style fixtures is unchanged.

## 48b. Other formats (built on its own PR)

One module, `sonomill/tags/formats.py`, reads and writes the Genre field (and later the other fields the jobs use) for
each format through mutagen:

| Format | Genre field |
|---|---|
| MP3 | ID3 `TCON` (as today) |
| FLAC, Ogg Vorbis, Opus | Vorbis comment `GENRE` (one entry per value) |
| M4A, MP4 | `©gen` |

The genre tagger and the daily mixes use it already for MP3, so nothing changes until 48a adds the other extensions to
the jobs' file lists. ReplayGain (`REPLAYGAIN_TRACK_GAIN` comments, `----:com.apple.iTunes:replaygain_track_gain` in M4A)
and the Slowed / Sped Up labels follow in the same module when 48a lands.

## 48c. A switch for writing into songs Sonomill didn't add

Library > Tagging gets one switch, **"Write tags into songs Sonomill didn't add"**. Off: the genre, ReplayGain, tempo
and activity jobs read those songs (so they still reach the mixes, using what the file already says) but write nothing
into them. On: they are tagged like Sonomill's own songs, each write with its way back as today (the genre tagger's
`--undo` since PR 228, the tempo and activity tags' change logs).

"Songs Sonomill added" means the songs in its own folders (the main playlist folder, `_store`, `_playlists` and
`Discovery Trial`); everything else in the library folder is the person's own.

## 48d. A shared library every listener sees

Listeners > People gets **"Shared collection"**: pick one or more of Navidrome's libraries (Navidrome 0.58 and newer)
that every listener gets on top of their own. The listener check then stops flagging those libraries, and adding a
listener keeps them. Each listener's own library, playlists and mixes stay theirs. Mixes draw from the shared collection
only when 48a and 48b have reached those files.

## 48e. Covers for songs Sonomill didn't add (Could, later)

Left for later: those songs usually come with proper album art, and the cover jobs are built around single uploads.

## Order

48b (its own PR, no approval needed because it changes nothing by itself), then 48a after the owner's yes, then 48c, then 48d. Each is its own PR with tests.

## Questions for the owner

1. **Key by path:** in someone's own collection, moving or renaming a file starts its plays and likes in Sonomill over
   (Sonomill's own songs keep theirs). Is that fine for now?
2. **Default of the 48c switch:** proposed **off**, so nothing is written into a person's own collection unless they
   turn it on. Off or on?
3. **48d shared collection:** go ahead with it?
