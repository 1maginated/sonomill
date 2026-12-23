<picture>
  <source media="(prefers-color-scheme: dark)" srcset="design-system/brand/logo-color-dark.svg">
  <img src="design-system/brand/logo-color.svg" alt="Sonomill" width="220">
</picture>

# Sonomill

<p align="center">
  <img src="docs/media/sonomill-banner.webp" width="880" alt="Sonomill, the all-in-one companion for Navidrome, with demo data: the admin dashboard's Today page says music is up and everything is safe, and two phones show the listener page, Home with the song playing now and a Your week card, and Find a song listing four songs on the server">
</p>

**Sonomill is the all-in-one companion for [Navidrome](https://www.navidrome.org/).** It builds daily mixes from what
you actually play, gives everyone in your home their own account, library and home page, keeps your server healthy with a
dashboard, nightly backups, alerts and automatic updates, and adds songs from the YouTube, SoundCloud and Bandcamp playlists
you choose, each one properly tagged, with a clean square cover and lyrics. It's free and self-hosted, and you keep
listening in any Subsonic app (AmpSonic, Symfonium, play:Sub, Substreamer and others), offline included.

Playlist sync is built on [yt-dlp](https://github.com/yt-dlp/yt-dlp), which fetches the audio. Everything after that is
Sonomill: matching each song to MusicBrainz, the tags, covers and lyrics, the mixes, the listener page and the dashboard.
Already have a music library? [The guide for existing libraries](https://1maginated.github.io/sonomill/guides/existing-library/) shows how Sonomill fits next to it.

> Built with a lot of help from Claude, an AI coding assistant. Every change goes in as a pull request. The author reads its
> summary, tries it on their own server and goes by the test suite, which runs on Windows and Linux each time. See
> [Status and contributing](#status-and-contributing).

> Runs on Windows, Linux and a NAS: with Docker, or with pipx where Docker is not wanted. CPU only is fine; a GPU or a second
> computer for the AI extras is optional. Website: https://1maginated.github.io/sonomill/

New to Navidrome playlists? These guides explain the whole route, with or without Sonomill:
[YouTube playlist to Navidrome](https://1maginated.github.io/sonomill/guides/youtube-playlist-to-navidrome/),
[yt-dlp for Navidrome](https://1maginated.github.io/sonomill/guides/yt-dlp-navidrome/) and
[SoundCloud and Bandcamp to Navidrome](https://1maginated.github.io/sonomill/guides/soundcloud-bandcamp-to-navidrome/).

## What it does

- **Daily mixes.** Playlists built every day from what you actually play, which leave out long mixes, loops and podcasts.
- **Taste layer** (switch `taste.enabled`). Weighs this week's listening against months of it, so a one-day binge gets its
  own "New in your rotation" mix the next morning without taking over your Daily Mixes.
- **Several listeners.** Each person gets their own Navidrome account, their own library and their own playlists. Nobody sees anyone else's songs or plays.
- **Listener page** (`:4541`). Everyone signs in with their Navidrome login: onboarding, song search and requests (admins
  approve them), and a Home tab with their own stats, mixes and Discovery. Navidrome admins also get the dashboard there.
- **A dashboard.** It shows today's plays, the health of every scheduled job, backups, and the listeners. It works on a phone too.
- **Backups and alerts.** A nightly encrypted backup (restic) of your settings, play history, Navidrome's database and covers, to
  another disk or a cloud drive ([docs/BACKUPS.md](docs/BACKUPS.md)), and phone alerts plus an outside check-in when something
  breaks ([docs/HEALTH.md](docs/HEALTH.md)).
- **Automatic updates.** Stable or Beta channel, installed in a time window you pick, with a copy taken first and a rollback
  if the health check fails ([docs/UPDATING.md](docs/UPDATING.md)).
- **Tags, covers and lyrics.** Clean title and artist, MusicBrainz IDs only when the match is certain, genres, a square cover
  you can redo, and synced lyrics saved beside the track.
- **Playlist sync.** Add a YouTube playlist, and new songs in it are downloaded as MP3s on a schedule. Songs you remove from the playlist leave your library.
- **SoundCloud and Bandcamp.** Links from both work too. New songs wait in a quarantine folder until you promote them
  (`python extsources.py promote <key|all> --apply`), or the nightly run promotes them for you when `sources.auto_promote`
  is `"matched"` (a confident MusicBrainz match) or `"all"`.
- **Playlist box** (off by default). Describe a playlist in words and get one from your own library, using AudioMuse-AI's
  sound analysis as its own Docker service (`audiomuse/`).
- **A Worker computer** (optional). A second PC or laptop with a graphics card can take the AI jobs when it is free, and
  waits while you're using it ([docs/WORKER-SETUP.md](docs/WORKER-SETUP.md)).
- **Browser listening (optional).** [Web Scrobbler](https://github.com/web-scrobbler/web-scrobbler#installation) can send YouTube and YouTube Music listens to
  Sonomill's private receiver, so browser plays can appear in listening history and inform the taste profile. See the
  [browser listens guide](docs/BROWSER-LISTENS.md), with steps for listeners and admins.
- **Navidrome in Docker.** It serves the library to any Subsonic app, with lyrics, covers and play counts.
- **Optional extras:** weekly Discovery picks from YouTube Mix radios, a talk-vs-music classifier that keeps podcasts out of mixes, a second lyrics source, and cover cropping.

What playlist sync does to a song:

<p align="center"><img src="docs/media/sonomill-hero.gif" width="800" alt="Four messy YouTube video titles become tagged songs with title, artist, album, year, genre and a square cover, then appear as albums in a music app on a phone."></p>

## Requirements

- **Docker** (recommended): Docker Engine with Compose on Linux or a NAS, or Docker Desktop on Windows/macOS. Nothing else:
  Python, yt-dlp and ffmpeg are in the image.
- **Or pipx**, for Windows users who will not install Docker: Git, Python 3.11 or newer, ffmpeg and restic, and Navidrome
  running however you like. [INSTALL.md](INSTALL.md#b-pipx-no-docker) has the commands, starting from a clean Windows.
- Optional: a local model server for tagging and playlist names (LM Studio, Ollama, or the bundled Ollama container, CPU or
  NVIDIA GPU). Everything else runs on the CPU. [INSTALL.md](INSTALL.md#hardware) has a hardware table for each setup.
- To listen away from home: Tailscale, or your own domain with Caddy or nginx; or keep it on your home network.
  [docs/EXPOSURE.md](docs/EXPOSURE.md) has a recipe for each

## Quick start

Docker is the quickest way in. You need Docker with Compose and a folder for the music.

```sh
git clone https://github.com/1maginated/sonomill
cd sonomill
cp .env.example .env     # set SONO_MUSIC_DIR, SONO_BACKUP_DIR and TZ in it
docker compose up -d     # the first start builds the image, a few minutes
```

To skip the build, set `SONO_IMAGE` in `.env` to a ready-made image from `ghcr.io/1maginated/sonomill` (`:latest` for
the newest stable release, `:beta` for the Beta channel) and run `docker compose pull` first.

Then, in a browser:

1. Open `http://localhost:4533` and create the first Navidrome account. It is the server's admin.
2. Open `http://localhost:4541/sonomill/`, sign in with that account and open **Admin**. **Settings > Get started** opens
   by itself on a new install: it links your account, takes your playlist link, starts the first sync and checks backups
   and alerts.
3. Add your phone: any Subsonic app, pointed at the server with your Navidrome login, with "report plays" switched on.

Already have a music library? Read
[the guide for existing libraries](https://1maginated.github.io/sonomill/guides/existing-library/) first; it shows what
Sonomill does to your files. [INSTALL.md](INSTALL.md) has every setting, phone access from outside your home, and each
step as a command. Releases and their notes are on the [Releases page](https://github.com/1maginated/sonomill/releases).

Without Docker: [INSTALL.md, section B](INSTALL.md#b-pipx-no-docker) goes from a clean Windows or Linux to the first song with
`pipx install git+https://github.com/1maginated/sonomill`, `sonomill setup` and `sonomill run`.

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
  ([docs/KEYS.md](docs/KEYS.md)); the dashboard never shows a saved key in full.

## Legal notice

Sonomill is a library manager. It runs yt-dlp and other tools as separate programs on your own computer; it does not host,
share or sell music. You are responsible for following the terms of the services you use and the copyright law where you
live: only download what you have the right to keep, and keep your server private. New installs have admin-created
accounts only, no public sign-up and share links off, and Sonomill warns before you add a second listener.

Sonomill is not affiliated with, endorsed by or sponsored by YouTube, Google, SoundCloud, Bandcamp, Spotify or Navidrome.
This is not legal advice.

## Status and contributing

Sonomill is a personal project that grew into something shareable. Expect rough edges, and please open an issue when
something breaks. Common questions (legality, hardware, other tools, telemetry) are answered in [docs/FAQ.md](docs/FAQ.md), and
[docs/PRIVACY.md](docs/PRIVACY.md) lists what each outside service sees.

Sonomill was built with a lot of help from Claude, an AI coding assistant. For each pull request
the author reads the summary, tries it on their own server and goes by the test suite (about 2,000 tests), which runs on Windows
and Linux; see [CONTRIBUTING.md](CONTRIBUTING.md). Design rules, the logo and brand assets live in [design-system/](design-system/README.md).
Security problems: [SECURITY.md](SECURITY.md).

Sonomill is free. If it saves you time and you want to say thanks, you can [sponsor its author on GitHub](https://github.com/sponsors/1maginated).

## License

MIT. See [LICENSE](LICENSE). GPL and AGPL tools (for example AudioMuse-AI) run as separate programs that Sonomill talks to; none of their code is
bundled into Sonomill.
