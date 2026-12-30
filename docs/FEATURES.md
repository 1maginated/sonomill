# Everything Sonomill does

The [README](../README.md) has the short version. This is the full list, with a link to the guide for each part that has one.

## What it does

- **Daily mixes.** Playlists built every day from what you actually play, which leave out long mixes and loops.
- **Taste layer** (switch in Settings > Mixes and Discovery). Weighs this week's listening against months of it, so a
  one-day binge gets its own "New in your rotation" mix the next morning without taking over your Daily Mixes. It needs
  sound data of your songs, which you switch on in Settings > AI and Worker.
- **Sound data** (switch in Settings > AI and Worker). Works out how each song sounds, on the processor, with a 118 MB model.
  Radio, "New in your rotation", the lists made from your taste and Sonomill's picks in Instant Mix are built from it.
- **Several listeners.** Each person gets their own Navidrome account, their own library and their own playlists. Nobody sees anyone else's songs or plays.
- **Listener page** (`:4541`). Everyone signs in with their Navidrome login: onboarding, song search and requests (admins
  approve them), and a Home tab with their own stats, mixes and Discovery. Navidrome admins also get the dashboard there.
- **Look back.** Everyone can look back at a month, half a year, a year or all time: hours, top songs and artists, and what
  changed. In December the year plays as a story on Home.
- **Adding a song.** Paste a link from YouTube, Spotify, Apple Music or Shazam in Find, ask for a whole album or single songs
  from it, save a song to one YouTube playlist, or share it from an Android phone.
- **Plays from elsewhere.** Listeners can add what they play on Spotify, YouTube and other apps, only for themselves.
- **Release Radar** (off by default). A playlist of new songs by the artists each person plays.
- **A dashboard.** It shows today's plays, the health of every scheduled job, backups, and the listeners. It works on a phone too.
- **Settings in one menu.** Fifteen rows, with what you reach for first at the top and each row's value beside it. The search
  finds a single setting by the words you would use for it. Navidrome's scan, libraries and server settings are there too.
- **Backups and alerts.** A nightly encrypted backup (restic) of your settings, play history, Navidrome's database and covers, to
  another disk or a cloud drive ([docs/BACKUPS.md](BACKUPS.md)), and phone alerts plus an outside check-in when something
  breaks ([docs/HEALTH.md](HEALTH.md)).
- **Automatic updates.** Stable or Beta channel, installed in a time window you pick, with a copy taken first and a rollback
  if the health check fails. It needs an install made with git ([docs/UPDATING.md](UPDATING.md)).
- **Tags, covers and lyrics.** Clean title and artist, MusicBrainz IDs only when the match is certain, genres, a square cover
  you can redo, and synced lyrics saved beside the track.
- **Playlist sync.** Add a YouTube playlist, and new songs in it are downloaded as MP3s on a schedule. Songs you remove from the playlist leave your library.
- **Better copies by themselves** (off by default). When an album arrives in better quality, its version takes the place of the
  YouTube copy, and plays, likes and playlists stay. Only when both sound the same from start to end, with an Undo.
- **SoundCloud and Bandcamp.** Links from both work too. New songs wait in a quarantine folder until you promote them
  (`sonomill script extsources.py promote <key|all> --apply`), or the nightly run promotes them for you when `sources.auto_promote`
  is `"matched"` (a confident MusicBrainz match) or `"all"`.
- **Playlist box** (off by default). Describe a playlist in words and get one from your own library, using AudioMuse-AI's
  sound analysis as its own Docker service (`audiomuse/`).
- **A Worker computer** (optional). A second PC or laptop with a graphics card can take the AI jobs when it is free, and
  waits while you're using it ([docs/WORKER-SETUP.md](WORKER-SETUP.md)).
- **Browser listening (optional).** [Web Scrobbler](https://github.com/web-scrobbler/web-scrobbler#installation) can send YouTube and YouTube Music listens to
  Sonomill's private receiver, so browser plays can appear in listening history and inform the taste profile. See the
  [browser listens guide](BROWSER-LISTENS.md), with steps for listeners and admins.
- **Navidrome in Docker.** It serves the library to any Subsonic app, with lyrics, covers and play counts.
- **Optional extras:** weekly Discovery picks from YouTube Mix radios, a talk-vs-music check that keeps podcasts out of mixes (it needs sound data too), a second lyrics source, and cover cropping.

What playlist sync does to a song:

<p align="center"><img src="media/sonomill-hero.gif" width="800" alt="Four messy YouTube video titles become tagged songs with title, artist, album, year, genre and a square cover, then appear as albums in a music app on a phone."></p>

## How it fits together

```
Your music folder ──────────────────┐
                                    ├──> music library ──────> Navidrome ──> any Subsonic app
Playlists you follow ──yt-dlp───────┘    (tags, covers,           ▲  │
(YouTube, SoundCloud, Bandcamp)           lyrics)                 │  │ your plays
                                                                  │  ▼
                                     daily mixes, Discovery, stats, backups, updates
                                                                  │
                         listener page + Admin tab (http://localhost:4541/sonomill/)
```

Sonomill's own scheduler (`scheduler.py`, times in `schedule.default.json`) runs the jobs: the playlist sync every 8 minutes,
the nightly digest, brain and playlists at 3:30, weekly discovery on Monday, a morning check, and the long-running listen
receiver, now-playing poll and dashboard.

## Safety

- Nothing writes to your music files without a dry run first. Every tag writer has a backup and a rollback.
- Navidrome's database is only ever read from a snapshot.
- Secrets (passwords, keys, tokens) live in files that `.gitignore` keeps out of git. Each install uses its own keys
  ([docs/KEYS.md](KEYS.md)); the dashboard never shows a saved key in full.
