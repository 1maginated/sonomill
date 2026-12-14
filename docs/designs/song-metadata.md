# Design: real song titles and albums (SNG-02)

> The one-off scripts named below (`singles-mb-check.py`, `sng02-preview.py`, `sng02-apply.py`) finished their runs and were removed in the Dec 2026 cleanup. They are still in the git history.

26 Nov 2026. Backlog SNG-02, split off from PL-03 on 25 Nov. Status: design and a read-only dry run. Nothing has been written to a tag.

## Problem

Songs come from YouTube, so their tags are the video's. The Title is the whole video title ("21 Savage - redrum (Official Music Video)"), the Album is "Singles" for 1,943 of the owner's 2,418 songs, and the Artist was the uploader until `artist-tagger.py` started fixing it. In AmpSonic and Navidrome a song reads "21 Savage · 21 Savage - redrum (Official Music Video) · Singles".

## What is already covered

- **Artist:** `artist-tagger.py` owns Artist, Album artist and Remixed by, with its own evidence tiers, a 100-song check and owner approval. SNG-02 does not touch them; it reads the Artist tag to check its title split.
- **Album, SNG-01:** 75 MusicBrainz-verified album names were written on 20 Nov (`singles-mb-check.py`, `albums-apply.py`). Everything else stayed "Singles" by the owner's rule: no made-up album names.
- **Splitting a YouTube title:** `songid.split_title(title, channel)` is the shared splitter (Discovery, Takeout, browser listens). It removes junk brackets and keeps version brackets such as (Ultra Slowed).

## Proposal

Write a clean **Title** for each song, and a real **Album** only where it can be verified. The work is done by a new writer after the owner OKs a dry run. The writer follows the `albums-apply.py` / `artist-tagger.py` pattern: back up the tag and the database first, re-read and check after writing, roll back by run id, and cap each run.

### Title tiers (from `sng02-preview.py`)

| Tier | Rule | Owner's library, 26 Nov | Write? |
|---|---|---:|---|
| A | YouTube Music's own track and artist fields, or a '&lt;name&gt; - Topic' channel | 99 | yes |
| B | 'Artist - Title' where the artist side names the Artist tag (any of its names); also the reversed form 'Title - Artist' | 1,214 | yes |
| C | 'X - Title' where X is not the Artist tag: collabs the tag does not name, edit makers, anime names ("FREEDOM. EREN X ...") | 320 | only rows the owner picks |
| D | no split; only junk brackets removed ("Breathe [Official Audio]" becomes "Breathe") | 65 | yes, after a look at the list |
| - | unchanged (already clean), or skipped: talk (classifier verdict), long mixes and loops (`mixlist.mix_stems()`), Discovery Trial | 720 | no |

Rules for every tier:
- Version brackets stay in the title ("INFINITY FUNK (Super Slowed)"), because versions are separate songs (docs/SONG_IDENTITY.md). In a reversed split, the brackets on the artist side follow the title.
- The full YouTube title is kept in a `TXXX:YT_TITLE` frame before the first change and never overwritten, the same way `artist-tagger.py` keeps `UPLOADER`.
- Talk items, long mixes, loops and Discovery Trial files are never written.
- A per-file correction list (`sng02-corrections.tsv`: stem, title or "-" to leave it alone) wins over every rule.

### Album

- Use YouTube Music's own album field (99 songs) only after the SNG-01 MusicBrainz check passes. Some of them are clearly not albums ("TVアニメ「Re:ゼロ…」オープニングテーマ「Long shot」"), so they need the check.
- Everything else stays "Singles" (owner rule, 20 Nov).

### Effect on other parts

- `songid` identity uses the file's stem and the YouTube title in `genre-meta.jsonl`, not the Title tag, so song identity, plays and Discovery do not change.
- Navidrome groups albums by album name and album artist, so Title changes do not regroup albums.
- Lyrics lookups (`lyrics-second.py`) use artist and title and should find more songs with clean titles.
- Each changed file is re-scanned by Navidrome. Plays and stars stay, because they are keyed by the file's id, which comes from its path.

## Dry run

`python sng02-preview.py [--uid u2]` writes `digest\sng02-preview.md` (counts and the first 40 rows per tier) and `digest\sng02-plan.tsv` (every row). It is read-only and does not use the network.

Known rough edges seen in the 26 Nov run:
- `songid.TITLE_JUNK` drops the space before a word that follows a junk bracket ("Ain't Ready「Flow Edit/AMV」4k" becomes "Ain't Ready4k"). This needs a fix in songid with a test, since Discovery uses it too.
- "(Video)" alone is not treated as junk ("This Fire (Video)").
- Math-bold titles (𝐓𝐈𝐓𝐋𝐄) are kept as written. Folding them to plain letters is the owner's call.

## Owner decisions

1. Write tiers A, B and D, and C only for rows you mark? (Recommended: yes.)
2. Keep the full YouTube title in `TXXX:YT_TITLE`? (Recommended: yes, so that any change can be undone.)
3. Albums from YouTube Music only after the MusicBrainz check? (Recommended: yes.)
4. Change math-bold and other fancy letters to plain letters in titles? (Recommended: no. They are part of how these uploads look.)
5. Listeners' libraries: the same rules, run per user after the owner's library? (Recommended: yes, through `--uid`.)

## Next steps

1. The owner reads `digest\sng02-preview.md` and answers 1 to 5.
2. Fix the two `TITLE_JUNK` rough edges in songid, with tests.
3. Build `sng02-apply.py` (dry run by default, `--apply --limit`, DB copy, backup jsonl, verify, `--rollback`), with a self-test on copies.
4. A 10-song test batch, checked in AmpSonic, then the rest in capped runs.
