# Sonomill

**Turn your YouTube playlists into your own music server.** Sonomill downloads the songs from your YouTube playlists, tags them, and serves them with [Navidrome](https://www.navidrome.org/), so you can stream them on your phone in any Subsonic app (AmpSonic, Symfonium, play:Sub, Substreamer and others), offline included. It also gives you a small dashboard to see what's going on.

> Draft for the first public release. Runs on Windows, Linux and a NAS: with Docker, or with pipx where Docker is not wanted.

## What it does

- **Playlist sync.** Add a YouTube playlist, and new songs in it are downloaded as MP3s (with yt-dlp) on a schedule. Songs you remove from the playlist leave your library.
- **Navidrome in Docker.** It serves the library to any Subsonic app, with lyrics, covers and play counts.
- **Several listeners.** Each person gets their own Navidrome account, their own library and their own playlists. Nobody sees anyone else's songs or plays.
- **Daily mixes.** Playlists built every day from what you actually play, which leave out long mixes, loops and podcasts.
- **A dashboard.** It shows today's plays, the health of every scheduled job, backups, and the listeners. It works on a phone too.
- **Optional extras:** weekly Discovery picks from YouTube Mix radios, a talk-vs-music classifier that keeps podcasts out of mixes, a second lyrics source, and cover cropping.

## Requirements

- **Docker** (recommended): Docker Engine with Compose on Linux or a NAS, or Docker Desktop on Windows/macOS. Nothing else:
  Python, yt-dlp and ffmpeg are in the image.
- **Or pipx**, for Windows users who will not install Docker: Python 3.11 or newer, ffmpeg (`winget install Gyan.FFmpeg`),
  and Navidrome running however you like.
- Optional: a local model server for tagging and playlist names (LM Studio, Ollama, or the bundled Ollama container, CPU or
  NVIDIA GPU). Everything else runs on the CPU.
- To listen away from home: Tailscale, or your own reverse proxy

## Quick start

See [INSTALL.md](INSTALL.md). With Docker, in short:

1. Clone this repository, copy `.env.example` to `.env` and set your folders in it.
2. `docker compose up -d` starts Navidrome, the Sonomill scheduler, the dashboard (`http://localhost:4540`) and the listen receiver.
3. Create your Navidrome account at `http://localhost:4533`, then save its login for Sonomill:
   `docker compose exec -it scheduler python set-nd-login.py`.
4. Put your playlist link in `sonomill-home/users.secrets.json` and your Navidrome user id in `sonomill-home/users.json`.
   The playlist syncs every 30 minutes; `docker compose exec scheduler python scheduler.py now library-sync` starts one now.

Without Docker: `pipx install git+https://github.com/1maginated/sonomill`, then `sonomill setup` and `sonomill run`
(`sonomill service install` starts it at logon).

## How it fits together

```
YouTube playlists ──yt-dlp──> music library (MP3 + tags + lyrics) ──> Navidrome (Docker) ──> your phone
                                      │                                      │
                                      └── daily mixes, Discovery, talk ──────┘
                                                     │
                                        dashboard (http://localhost:4540)
```

Sonomill's own scheduler (`scheduler.py`, times in `schedule.default.json`) runs the jobs: the playlist sync every 30 minutes,
the nightly digest, brain and playlists at 3:30, weekly discovery on Monday, a morning check, and the long-running listen
receiver, now-playing poll and dashboard.

## Safety

- Nothing writes to your music files without a dry run first. Every tag writer has a backup and a rollback.
- Navidrome's database is only ever read from a snapshot.
- Secrets (passwords, keys, tokens) live in files that `.gitignore` keeps out of git.

## Status

Sonomill is a personal project that grew into something shareable. Expect rough edges, and please open an issue when something breaks.

## License

MIT. See [LICENSE](LICENSE).
