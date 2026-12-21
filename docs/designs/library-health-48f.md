# Library health report (roadmap 48f)

One page that lists what needs a look in the library, each item once, with a fix or an Ignore. Built for libraries
people bring along (48a to 48c), where copies, broken files and missing tags are common.

## What it lists

| Kind | How it's found | Suggested fix |
|---|---|---|
| Copies of the same audio | Same audio bytes under different song keys. For MP3 the ID3 tags at the start and end are left out, so copies with different tags still match. Files are grouped by audio length first, so only files whose length matches another are hashed. | Keep one, move the others to the quarantine folder |
| Same song in two files | `songid.py`'s rules (same core words and the same version: slowed, sped up, remix, live), and lengths within 3 s, but different audio | Listen and keep one; never automatic |
| Broken files | mutagen can't read it or it has no length, plus every song in `replaygain-bad.json` with its reason | Download again (a YouTube MP3: the repair pass swaps in a fresh copy once it plays), otherwise replace the file |
| No cover | No picture in the file, and no `cover.jpg`, `folder.jpg` or similar in its folder | Find a cover (MusicBrainz and the Cover Art Archive), Use this cover after asking, with Undo; the cover step for Sonomill's songs; by hand otherwise |
| No genre | No Genre tag | The genre tagger fills it; for songs Sonomill didn't add, only once Library > Tagging allows it |

Sonomill keeps one song under one key in more than one folder (`_store` and the main folder). Those are one song and
are never listed as copies. Scope is `songkey.songs_for_vectors()`, which leaves out `_trials`, `_quarantine`,
Discovery Trial and `_playlists`.

## How others do it

beets' `duplicates` plugin groups by MusicBrainz id or by artist and title, with a checksum option for exact copies.
dupeGuru compares file contents or audio fingerprints. Navidrome has no duplicates view; Lidarr and Plex flag missing
artwork per album. Sonomill combines an exact audio check (no false matches) with its own same-song rules, which
already know that a slowed version is a different song. Sound fingerprints (48e) can later catch copies whose audio
bytes differ (a re-encode).

## Steps

1. **Read-only report** (`sonomill/ops/library_health.py`): writes `digest/library-health.json` and `.md`, reads an
   ignore list (`digest/library-health-ignore.json`). Nothing in the library changes.
2. **Library > Health page**: the counts and the list, a Scan now button, Ignore per item, and the scan in the
   nightly run after its time is measured on the server. Built 18 Dec (`dashboard/panels/library_health.py`,
   `pages/libraryhealth.js`): Scan now, Ignore and Show again; ignored items stay in the report under
   `ignored_items`, so Show again works before the next scan. The nightly step waits for the server measurement
   after 21 Dec.
3. **Fixes**, each asking first: keep one copy (the others move to the quarantine folder, with an undo), re-download,
   queue a cover, queue the genre tagger. Keep one copy is built (18 Dec, `sonomill/ops/health_fix.py`): Keep this
   one on a copies item asks, then moves the other copies, with a lyrics or picture file of the same name, to
   `<music>\duplicates-quarantine\<run>\`, outside the library so Navidrome doesn't index them. Each file is
   checked again first (still there, same audio as the copy kept) and Sonomill's own songs never move. Every move is
   recorded in `digest\health-fixes\<run>.json`; Recent fixes on the page has Undo, which skips a file whose place is
   taken and can be tried again. The question says that Navidrome forgets the moved copies' plays, stars and playlist
   places. Try the genre again is built (19 Dec): on a No genre song it asks, then lists the song's key in
   `<app folder>\genre-redo.json` (`sonomill/tags/genre_redo.py`). The nightly genre pass classifies a listed song
   again even when it has a verdict (it otherwise never looks at a song twice) and takes it off the list once done.
   Songs Sonomill didn't add need the 48c switch first, as for every genre write. Download again is built (20 Dec,
   `sonomill/ops/redownload.py`): on a broken YouTube song it asks, then puts the song on the nightly repair pass's
   list (`replaygain-bad.json`, which `sonomill/audio/repair_bad_audio.py` works from) with 3 fresh tries, marked
   "asked" so the pass takes it first, and starts the pass for that one song at once. The repair pass already does
   this safely: it downloads into a temp folder, checks the new copy plays, and only then swaps it in, keeping the old
   file in `<music>\bad-audio-quarantine`. The first plan (quarantine the song and let the next sync fetch it) was
   dropped: the song would be missing until then, a song no longer in any playlist would never come back, and a bad
   new copy would go straight in. SoundCloud and Bandcamp songs can't be fetched by a YouTube id, so their fix is
   "replace". `<app folder>\redownload-asked.json` remembers what was asked for 14 days, so the page can say when a
   fresh copy is in. Find a cover is built (20 Dec, `sonomill/ops/cover_lookup.py`): on a No cover song it reads
   the song's Title and Artist tags and looks them up on MusicBrainz with the strict match the source downloads use
   (`extsources.mb_match`: title and artist agree after folding, length within 7 s, score 90+), then takes the
   release's front picture from the Cover Art Archive (front-500, then the full front, then the release group's),
   square and JPEG, 300 px or more. The look only reads the song and runs in the background (four at once at most;
   MusicBrainz takes one call a second for the whole machine). The candidate is kept in `digest\cover-candidates\`
   under a hash of the song key, and the row shows it with the release name. Use this cover asks, then writes it into
   the file (MP3, FLAC, M4A; Ogg and Opus are left alone, as elsewhere), only when the file still has no picture.
   Songs Sonomill didn't add need the 48c switch, as for every write into the person's files. Each write is recorded
   in `cover-candidates\applied.json`; Recent covers has Undo, which takes the picture out only while the file still
   carries exactly that picture. This is how beets' fetchart and MusicBrainz Picard find covers; the AI covers only
   outpaint YouTube thumbnails, so they don't fit songs with no picture. Possible later: a second source for releases
   the archive lacks (beets also asks iTunes and Album Art Exchange).

Done when every copy and broken file shows once, with a fix.
