# Already have a music library?

This guide is also on the website: https://1maginated.github.io/sonomill/guides/existing-library/

Most people who run Navidrome already have music: Sonomill doesn't need you to start over. This page explains how
people usually fill a Navidrome library, what Sonomill does with songs it didn't add itself, and how to set it up next
to the music you have.

## How people usually get music into Navidrome

Navidrome plays whatever audio files sit in its music folder. Those files usually come from:

- **Your own files and CD rips**, made with a ripper such as Exact Audio Copy, XLD or fre:ac.
- **Purchased downloads** from stores that sell files you keep, such as Bandcamp, Qobuz, 7digital or HDtracks.
- **A collection manager** such as Lidarr, which looks after whole albums by artist.
- **A tagger** such as beets or MusicBrainz Picard, which names and tags the files before they go into the folder.

Sonomill adds a different source on top (songs from YouTube, SoundCloud and Bandcamp playlists you choose), and the
rest of Sonomill (accounts, mixes, the dashboard, backups and updates) is about the server as a whole.

## What works with songs Sonomill didn't add

Checked against the code for version 0.4.0 (December 2026). Sonomill was first built around songs it downloads itself, so
not every part reaches the rest of a collection yet. Nothing is written into songs Sonomill didn't add until you switch it
on: Library > Overview, "Write tags into songs Sonomill didn't add".

| Part of Sonomill | Your existing songs |
|---|---|
| Listener page, accounts, home page stats from plays | Yes, from what Navidrome plays |
| Dashboard, alerts, automatic updates, Worker computer | Yes, these are about the server |
| Nightly backup | Yes for Navidrome's database, play history and settings. Back up the music files themselves your own way |
| Playlist box (AudioMuse-AI) | Yes, it analyses what Navidrome serves |
| Synced lyrics (LRCLIB) | Yes, for MP3, M4A, FLAC, Opus, Ogg and WAV inside Sonomill's library folder, read from the tags; saved as a `.lrc` file beside the song |
| Genres | With the switch on: MP3, FLAC, Ogg, Opus and M4A inside Sonomill's library folder that have no genre tag. A real genre tag is left alone (undo: `genre-tagger.py --undo`) |
| ReplayGain and Slowed/Sped Up labels | With the switch on: the same formats, inside Sonomill's library folder (each with a rollback: `replaygain-scan.py --rollback`, `tempo_tags.py --undo`) |
| Daily mixes and the taste layer | Yes, for MP3, FLAC, Ogg, Opus and M4A inside Sonomill's library folder, from the tags they already have. Each song is known by its place in the folder, so two files called `01 Intro.flac` stay two songs |
| File check, Recognise and Tidy names (the Library page) | Yes: duplicates, broken files, missing covers and genres, songs with no title, and file names. Each change asks first |
| Better copies by themselves (Library > File check, off by default) | Your files are only read: your album's version of a song is copied into the place of the YouTube copy Sonomill added before |
| Square covers | No: only songs Sonomill added get the cover treatment |

## Setting it up

Pick one of these two ways.

### 1. Your music inside Sonomill's library folder (most features)

Use this when you're the only listener or everyone may see the whole collection.

1. Make a backup of your music first. Sonomill leaves your files as they are until you switch tagging on, but a backup is
   the safest way back from anything.
2. Copy or move your collection into its own subfolder of Sonomill's library folder, for example `library/Collection/`
   (with Docker this is the `SONO_LIBRARY` folder in `.env`). Keep it out of the folders Sonomill's playlist sync uses
   (`FULL PLAYLIST V2`, `_store`, `_playlists`, `Discovery Trial`): only those are ever pruned.
3. Navidrome picks the songs up on its next scan. Sonomill's lyrics and mix jobs find them on their next runs.
4. If you want genres, ReplayGain and Slowed/Sped Up labels in your files too, switch on Library > Overview, "Write tags into songs Sonomill didn't add". It is
   off until you do. Turning it off again stops new writes, and what was written can still be undone.

### 2. Your music in a separate Navidrome library (nothing written to your files)

Navidrome 0.58 and newer can serve several folders as separate libraries. Add your collection there as its own library
and leave Sonomill's library folder to Sonomill. Sonomill never reads or writes that folder, so you get accounts,
stats from plays, the dashboard, backups of Navidrome's database and updates, but no lyrics, genres or mixes for those
songs.

To share a folder of your music with chosen listeners, use Listeners > Collections: Sonomill makes the Navidrome library
itself, and you choose who gets it and whether it reaches their mixes.

A library you add in Navidrome by hand needs care when there is more than one listener: Sonomill gives each listener only their own library, so its
listener check reports the extra library as a problem, and adding a listener in Sonomill sets that person back to
their own library only. Give them your collection again in Navidrome afterwards.

## Not yet supported

The square cover treatment for songs Sonomill didn't add. Radio, "More like this" and the other lists that go by how songs
sound do work with them, once **Sound data** is on (Settings > AI and Worker).
