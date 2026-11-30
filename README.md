# Sonomill

**Turn your YouTube playlists into your own music server.** Sonomill downloads the songs from your YouTube playlists, tags them, and serves them with [Navidrome](https://www.navidrome.org/), so you can stream them on your phone in any Subsonic app (AmpSonic, Symfonium, play:Sub, Substreamer and others), offline included. It also gives you a small dashboard to see what's going on.

> Draft for the first public release. Windows only for now.

## What it does

- **Playlist sync.** Add a YouTube playlist, and new songs in it are downloaded as MP3s (with yt-dlp) on a schedule. Songs you remove from the playlist leave your library.
- **Navidrome in Docker.** It serves the library to any Subsonic app, with lyrics, covers and play counts.
- **Several listeners.** Each person gets their own Navidrome account, their own library and their own playlists. Nobody sees anyone else's songs or plays.
- **Daily mixes.** Playlists built every day from what you actually play, which leave out long mixes, loops and podcasts.
- **A dashboard.** It shows today's plays, the health of every scheduled job, backups, and the listeners. It works on a phone too.
- **Optional extras:** weekly Discovery picks from YouTube Mix radios, a talk-vs-music classifier that keeps podcasts out of mixes, a second lyrics source, and cover cropping.

## Requirements

- Windows 10 or 11
- Docker Desktop
- Python 3.13
- yt-dlp and ffmpeg (both from winget)
- To listen away from home: Tailscale, or your own reverse proxy

## Quick start

See [INSTALL.md](INSTALL.md). In short:

1. Clone this repository and install the Python packages: `py -3.13 -m pip install -r requirements.txt`.
2. Copy `config.example.json` to `dashboard\config.json` and set your music and data folders.
3. Copy `users.example.json` to `users.json` and add your YouTube playlist.
4. Run `docker compose up -d` to start Navidrome, then create your account at `http://localhost:4533`.
5. Run the first sync, then register the scheduled tasks with the `Register-*.ps1` scripts.

## How it fits together

```
YouTube playlists ──yt-dlp──> music library (MP3 + tags + lyrics) ──> Navidrome (Docker) ──> your phone
                                      │                                      │
                                      └── daily mixes, Discovery, talk ──────┘
                                                     │
                                        dashboard (http://localhost:4540)
```

## Safety

- Nothing writes to your music files without a dry run first. Every tag writer has a backup and a rollback.
- Navidrome's database is only ever read from a snapshot.
- Secrets (passwords, keys, tokens) live in files that `.gitignore` keeps out of git.

## Status

Sonomill is a personal project that grew into something shareable. Expect rough edges, and please open an issue when something breaks.

## License

MIT. See [LICENSE](LICENSE).
