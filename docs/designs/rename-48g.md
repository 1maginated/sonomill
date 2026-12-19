# Rename and sort files from tags (roadmap 48g)

Opt-in and off by default: tidy the folder and file names of songs the person brought with them, from their tags, with
a preview first and an undo. Offered in Get started next to the 48c switch ("Write tags into songs Sonomill didn't
add"). Sonomill's own songs are named by their id, which is their song key, and never move.

## How others do it

- **beets** (`beet move`, `paths:` config): a template per kind of album, `$albumartist/$album%aunique{}/$track $title`
  by default; unsafe characters replaced; files copied or moved on import. No undo beyond its own database.
- **MusicBrainz Picard**: a file naming script, a preview of new names in the file list before saving, and
  "move additional files" for covers and lyrics.
- **Lidarr**: rename on import with a preview page per artist ("Preview rename").
- **Navidrome**: never renames. Since 0.55 it keeps a moved song's plays, rating, star and playlist places when it can
  match the file at its new path, which fails when the file moves and its tags change in the same scan; unmatched songs
  show as missing until `navidrome missing fix`.

What Sonomill does better: the preview is the default, nothing moves without the owner's yes, Sonomill's own history
(plays, mixes, tags, taste) follows each song to its new name, and one undo puts every name back.

## The song key problem

`songkey.of()` gives an MP3 the key of its file name and any other format a hash of its path (48a, the owner's choice
of 17 Dec: a song moved by hand starts its history over). A rename by Sonomill is different: Sonomill knows the old
and new key, so its history must move with it (step 2). The preview lists both keys for every move.

## Steps

1. **Preview, read-only (built 18 Dec).** `python -m sonomill.ops.rename_plan [--template ...]` writes
   digest/rename-preview.json and .md. Each song outside Sonomill's folders gets one status: move, same, no_tags
   (no title or no artist), clash (two songs one path, case ignored; a file that stays is in the way; or the path
   would land inside one of Sonomill's folders) or too_long (over 240 characters with the library folder, for Windows).
   Names are made safe for Windows, macOS and Linux. A lyrics, text or cue file with the same name moves with its song.
2. **Keep each song's key through a rename.** Rewriting every per-key store Sonomill keeps (vectors, tag undo
   files, mixes, collections, ignore lists, logs) would touch dozens of files and miss the next one added. Instead
   `songkey` keeps one small pin file, {new library path: old key}: the renamer pins each song it moves, `songkey.of()`
   answers a pinned path with its old key before anything else, and every store keeps working unchanged. Undo removes
   the pins. A song the person moves by hand is not pinned and still starts over, as the owner chose for 48a.
3. **Rename with undo.** Library > Tidy names: the template, the preview, "Rename N songs" (asks first, refuses while
   the 48c switch is off), moves in a fixed order so chains work, keeps rename-undo-<time>.json with every
   old and new path, never writes tags in the same run (Navidrome matching), pins the keys (step 2) and asks Navidrome for a
   quick scan. "Undo last rename" moves everything back and removes the pins.

   Built 18 Dec (`sonomill/ops/rename_apply.py`, `dashboard/panels/tidy_names.py`, `pages/tidynames.js`). Step 2 was
   built the same day (`songkey.pin`). Each song is checked again just before it moves (still there, nothing in the
   way); files move in two passes through a hidden name in their own folder, so chains, swaps and case changes work;
   empty folders are removed; a run that stops half way can still be undone. A preview more than a day old must be made
   again first. No explicit Navidrome scan: Sonomill keeps no Navidrome admin login, and Navidrome's folder watcher (on
   by default since 0.55) sees the moves within seconds; its scheduled scan covers a server with the watcher off.
   Step 4 (19 Dec): Get started has a recommended step, "Tidy file names", right after "Songs you already have". It
   links Library > Tidy names and only asks for a look when there are songs of the owner's own and the 48c switch
   is on; with the switch off it reads "Off" and is done, and after a rename it counts the songs moved (Skip works).

Done when the preview matches the result and undo puts every name back.
