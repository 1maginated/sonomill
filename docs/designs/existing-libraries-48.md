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

Progress: `songkey.py` (now `sonomill/core/songkey.py`) and its callers (PR #245). Daily Mixes read every format (17 Dec 2026): FLAC, Ogg, Opus and
M4A genres through `sonomill/tags/formats.py`, read only; a song's lyrics are the `.lrc` next to it; MP3s unchanged.
The writing jobs (genre tagger, ReplayGain, tempo and activity tags) now honour the 48c switch (18 Dec 2026), and so
do the artist tagger, albums-apply and genre-api-apply (PR #258). The genre tagger, the activity tags and the tempo
tags list every format `formats.py` writes (PR #255, via `formats.audio_files()`); the genre tagger looks up YouTube
only for names that are YouTube ids. ReplayGain reads and writes every format (PR #256: ID3 TXXX, Vorbis comments,
MP4 freeform atoms) and marks a bad song it can't download again as kept, not pending. The embeddings and the
similar-songs count use `songkey.songs_for_vectors()` (PR #257). Left as they are on purpose: artist evidence works
from YouTube uploader names, so it stays on Sonomill's own downloads; Discovery already reads Navidrome's track
list, so it needed no change.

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

**Built (18 Dec 2026).** `sonomill/tags/ownership.py` decides, saved as config.json `"tag_others"` (off unless it is
`true`; `SONO_TAG_OTHERS=1` turns it on for one run). Sonomill's own folders are the main playlist folder (and its old
name `FULL PLAYLIST V2`), `_store`, `_playlists`, `_trials`, `_quarantine`, `Discovery Trial` and `Sources`, at the top
of the library folder. While the switch is off:

- the genre tagger leaves those songs out of its run (no guess, no write), so they keep the genres they came with;
- ReplayGain, the tempo tags and the activity tags skip them when writing; a song the activity tags tagged earlier stays
  in their state, so the tag can still come off once writing is allowed again;
- each job prints one line saying how many songs it left as they are;
- every undo (`--undo`, `--rollback`, the change logs) still works on any file it wrote before.

Library > Tagging has a card, "Songs Sonomill didn't add", with the switch and how many such songs there are; turning it
either way asks first. Get started has a recommended step, "Songs you already have": done once a choice is saved, or
when the music folder has no songs of the person's own.

Note for an existing server: songs outside those folders stop being tagged until the switch is turned on.

## 48d. Shared collections (owner's design, 17 Dec 2026)

The owner wanted this "highly configurable": an admin shares a big collection with **some** listeners, not everyone,
and chooses whether it reaches their mixes. Three steps, one PR each:

1. **Collections and switches (built).** Listeners > Collections: add a collection (a name and a folder you already
   have). Sonomill mirrors the folder into `listeners\_shared\<name>\` with hard links (a copy across drives, shown
   before you say yes), makes one Navidrome library for it and grants it only to the people switched on, next to their
   own library. Each person has an On/Off switch per collection; "New listeners get it" decides for people added later
   (all off by default). The isolation check accepts exactly those grants and still flags any other. The admin's
   folder is never written to; a folder holding listeners' things (`_store`, `_playlists`, `_trials`, the listeners
   folder or the whole library) is refused. Code: `shared_collections.py`, `dashboard/panels/collections.py`,
   `pages/collections.js`; hooks in `listener_library.py` (setup and check) and `users-admin.py check`.
2. **Mix choice per listener (built).** Each collection has a Mixes setting, and one person can have their own:
   Never (the default), Only what they play (songs they played or liked) or Like their own music. `ndread.lib_sql`
   widens each person's library by those choices, so the brain, Discovery, stats and recommendations see the same
   songs (`own_only=True` keeps a count of songs they added, and their requests, to their own library). Daily Mixes
   reads the mirrored MP3s of the same collections (`shared_collections.mix_files`); `listener_library.py` keeps such a
   song in a listener's list as `../../../_shared/<slug>/<file>` instead of dropping it. Server check after 21 Dec:
   Navidrome takes that line from a list in the listener's library and finds the song in the collection's library.
3. **Optional playlist (built).** A Playlist switch per collection (off by default), and one person can have it on
   or off whatever the collection says. Sonomill writes the list inside the collection's own mirror,
   `_shared\<slug>\_playlists\<uid>\<name>.m3u`, so every line points at a song of the same library (no
   cross-library question here), and `nd_admin.py claim` hands it to that person after Navidrome's scan. Lists are
   written by the nightly `listener_library.py sync` and right after a change on the page; a list nobody should have is
   deleted with its Navidrome playlist (`prune_playlists`). A top-level `_playlists` folder in the admin's own folder
   is not mirrored.

In a player the songs show up in Albums, Artists and Songs. A playlist alone isn't possible: Navidrome lists every
song of a library a person is granted.

## 48h. Covers for songs Sonomill didn't add (Could, later)

Left for later: those songs usually come with proper album art, and the cover jobs are built around single uploads.

**Built (22 Dec 2026)** as "many at once" on File check's No cover list, next to 48f's Find a cover for one song
(`sonomill/ops/cover_lookup.py`: `look_many`, `use_many`). It only fills in missing art: a song or folder that has a
picture is never on that list, and nothing repaints art that came with the music. Songs of one album in one folder share
the cover when the release MusicBrainz found has the album's own name, so an album takes one look. A press writes only
covers whose picture is on the page, asks first, and is one row with one Undo.

## Order

48b (its own PR, no approval needed because it changes nothing by itself), then 48a after the owner's yes, then 48c, then 48d. Each is its own PR with tests.

The owner answered on 17 Dec: key by path yes; the 48c switch off by default and offered in Get started; 48d yes, as
designed above.

## Questions for the owner

1. **Key by path:** in someone's own collection, moving or renaming a file starts its plays and likes in Sonomill over
   (Sonomill's own songs keep theirs). Is that fine for now?
2. **Default of the 48c switch:** proposed **off**, so nothing is written into a person's own collection unless they
   turn it on. Off or on?
3. **48d shared collection:** go ahead with it?

## 48e. Recognise songs by their sound

**Step 1 built (18 Dec 2026):** `sonomill/tags/soundid.py`, read-only. For songs whose title or artist is empty or a
placeholder ("Track 01", "Unknown", the file's own name), it runs Chromaprint's `fpcalc`, asks AcoustID for the
MusicBrainz recording (a match counts at score 0.85 or more and within 7 seconds of the file's length; a studio album
is preferred for the album name), and writes `digest\sound-id.json`. Answers are cached per file in
`digest\sound-id-cache.json`, so each song is looked up once; one run checks at most 200 songs. Needs `fpcalc` on the
server and an AcoustID key under Settings > Services & keys; without either, the report says which is missing. From
1 January 2027 AcoustID also wants the person's own user key with every lookup (error 21 without it), so
that is a second row in Services & keys and a third line on the page.
Since 22 Dec 2026 (roadmap 71) the page lists both until they are there, and **Get it** fetches `fpcalc` from
Chromaprint's official release (checksum pinned in `sonomill/ops/fpcalc.py`) into the `helpers` folder. Sonomill ships
no copy: it is a separate program under the LGPL 2.1.

**Step 2 built (19 Dec 2026):** Library > Recognise (`dashboard/panels/sound_id.py`, `pages/recognise.js`) lists the
suggestions next to what the file says now, and writes the ones you tick through `formats.write_names` (title, artist
and album; the album is left alone when MusicBrainz has none), honouring the 48c switch and skipping files changed
since the scan. Each write is logged in `digest\sound-id-undo.jsonl`; Undo restores songs not edited since.
