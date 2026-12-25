<picture>
  <source media="(prefers-color-scheme: dark)" srcset="design-system/brand/logo-color-dark.svg">
  <img src="design-system/brand/logo-color.svg" alt="Sonomill" width="220">
</picture>

# Sonomill

<p align="center">
  <img src="docs/media/sonomill-banner.webp" width="880" alt="Sonomill, the all-in-one companion for Navidrome, with demo data: the admin dashboard's Home page says music is up and everything is safe, and two phones show the listener page, Home with the song playing now and a Your week card, and Find a song listing four songs on the server">
</p>

**Sonomill is the all-in-one companion for [Navidrome](https://www.navidrome.org/).** Everyone on your server gets daily
mixes from what they play and their own home page, and you can fill the library from your own files or the playlists you
follow. It's free and self-hosted, and you keep listening in any Subsonic app (AmpSonic, Symfonium, play:Sub, Substreamer
and others).

- **Mixes made from your own plays.** New ones every day for each person, without the loops and hour-long mixes.
- **New songs by the artists they play.** An optional Release Radar playlist for each listener. Off until you switch it on.
- **A page for each listener.** They sign in with their Navidrome login to see their week, open their mixes, find a song or
  ask you for one.
- **A server you don't have to watch.** Nightly backups to another disk or a cloud drive, and an alert on your phone when
  something breaks.

It can also add songs from YouTube, SoundCloud and Bandcamp playlists you choose, using [yt-dlp](https://github.com/yt-dlp/yt-dlp).
Each song gets proper tags, a square cover and lyrics. [Everything it does](docs/FEATURES.md) has the full list.

> Built with a lot of help from Claude, an AI coding assistant. Every change goes in as a pull request. The author reads its
> summary, tries it on their own server and goes by the test suite, which runs on Windows and Linux each time. See
> [Status and contributing](#status-and-contributing).

## Quick start

You need Docker with Compose, and a folder for the music. Two files are enough; Docker downloads the rest:

```sh
mkdir sonomill
cd sonomill
curl -fLO https://github.com/1maginated/sonomill/releases/latest/download/docker-compose.yml
curl -fL -o .env https://github.com/1maginated/sonomill/releases/latest/download/env.example
```

In Windows PowerShell, type `curl.exe` instead of `curl`. Open `.env` in a text editor, set `SONO_MUSIC_DIR`,
`SONO_LIBRARY`, `SONO_LISTENERS`, `SONO_BACKUP_DIR` and `TZ`, then start it:

```sh
docker compose up -d
```

Then, in a browser:

1. Open `http://localhost:4533` and create the first Navidrome account. It is the server's admin.
2. Open `http://localhost:4541/sonomill/`, sign in with that account and open **Admin**. **Settings > Get started** opens
   by itself on a new install and takes you through the rest.
3. Add your phone: any Subsonic app, pointed at the server with your Navidrome login, with "report plays" switched on.

**Already have a music library?** Read [the guide for existing libraries](https://1maginated.github.io/sonomill/guides/existing-library/)
first; it shows what Sonomill does to your files.

**Raspberry Pi, an ARM NAS or an Apple silicon Mac?** The ready-made image (`ghcr.io/1maginated/sonomill`) is for Intel and
AMD computers. [INSTALL.md](INSTALL.md#a-docker-recommended) shows how to build your own from the code.

**Without Docker:** [INSTALL.md, section B](INSTALL.md#b-pipx-no-docker) goes from a clean Windows or Linux to the first song
with pipx.

[INSTALL.md](INSTALL.md) has every setting and phone access from outside your home. [Releases](https://github.com/1maginated/sonomill/releases)
lists what changed in each version.

## What it runs on

Windows, Linux, macOS or a NAS, with 2 CPU cores and 4 GB of memory. No graphics card. The AI extras (genre tagging, playlists from
a description, AI covers) are off until you switch them on, and need more: see the [hardware table](INSTALL.md#hardware).

## Guides

They work with or without Sonomill:
[YouTube playlist to Navidrome](https://1maginated.github.io/sonomill/guides/youtube-playlist-to-navidrome/),
[yt-dlp for Navidrome](https://1maginated.github.io/sonomill/guides/yt-dlp-navidrome/) and
[SoundCloud and Bandcamp to Navidrome](https://1maginated.github.io/sonomill/guides/soundcloud-bandcamp-to-navidrome/).
More are on the [website](https://1maginated.github.io/sonomill/).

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
