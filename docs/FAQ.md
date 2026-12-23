# Questions people ask

Short answers, with links to the full docs. If yours is missing, open an issue.

## Is this legal?

Sonomill is a library manager that runs on your own computer. It runs yt-dlp and other tools as separate programs, and it
does not host, share or sell music. Whether you may keep a copy of a song depends on where you live and on the terms of
the site it came from, so only download what you have the right to keep, and keep your server private. New installs have
no public sign-up and share links are off. See the [legal notice](../README.md#legal-notice). This is not legal advice.

## Was it built with AI?

Yes. The author wrote Sonomill with a lot of help from Claude, an AI coding assistant, and is upfront about it. Every
change goes in through a pull request on GitHub that the author reads and merges, the test suite runs on every pull
request, and the project had a pre-release audit of its recent pull requests and a bug hunt before v0.1.0. The pull
requests are public, so you can see how each part was made. More in [How we build](HOW-WE-BUILD.md).

## How is it different from yt-dlp, ytdl-sub or Lidarr?

- **yt-dlp** downloads one video at a time. Sonomill uses it to download, then does the rest: keeps the library in step
  with the playlist, tags songs from MusicBrainz, adds lyrics and covers, and builds mixes from what you play.
- **ytdl-sub** and similar tools turn YouTube channels and playlists into files for a media server. They are a good fit
  if files on disk are all you want. Sonomill is built around Navidrome and its listeners: per-user libraries,
  plays and skips, daily mixes, a listener page and an admin page.
- **Lidarr** manages a collection of albums from release groups and indexers. Sonomill starts from the playlists you
  already have and works song by song, which suits singles, remixes and things that never had an album.

## What hardware do I need?

Without the AI extras, 2 CPU cores and 4 GB of RAM, plus about 8 GB of disk per 1,000 songs. No graphics card. Every AI
extra is off on a new install. The [hardware table](../INSTALL.md#hardware) lists what each extra needs, measured on the
project's own machines.

## Does it need a GPU or a cloud AI service?

No. The core runs on the CPU and calls no AI service. The optional AI extras use a model server on your own machine (LM
Studio or Ollama, CPU or GPU), or a second computer through the [Worker](WORKER-SETUP.md).

## Docker or pipx?

Docker if you can: one `docker compose up -d` starts Navidrome and Sonomill together. pipx is for Windows or Linux
machines where you do not want Docker; you run Navidrome yourself. Both are in [INSTALL.md](../INSTALL.md).

## Does it work on a Raspberry Pi or another ARM board?

The core is Python plus ffmpeg, so it should, but nobody has tested it on a Pi yet. If you try, please open an issue
with what happened. The playlist box needs AudioMuse-AI, which needs an x86 CPU with AVX2 or ARM64.

## Does it phone home?

No. There is no telemetry and no analytics, and it never contacts the project. Sonomill talks only to the services it
uses for your library: YouTube, SoundCloud or Bandcamp for the songs you added, MusicBrainz for tags, LRCLIB for lyrics,
Deezer and iTunes for how slowed a song is, Deezer for artists like yours, and whatever you set up yourself (backups,
alerts, a service's key).
[PRIVACY.md](PRIVACY.md) lists what each one sees.

## Can it import Spotify playlists?

Not yet. A Spotify playlist import is planned but not built. SoundCloud and Bandcamp links work today.

## Which apps can I listen with?

Any Subsonic app, because Navidrome serves the library: for example AmpSonic, Symfonium, play:Sub or Substreamer on a
phone, and Feishin on a computer. Downloads for offline listening are done by the app.

## Can I bring in playlists from a file?

Yes. Under You > Your source playlists, "Add playlists from a file" takes Spotify's own data download or a CSV from a playlist
exporter:

1. On Spotify's account page, open Privacy and ask for "Account data". Spotify mails you when it's ready, usually after a few
   days.
2. Unzip it and choose `Playlist1.json`, and `YourLibrary.json` for your Liked Songs.
3. Tick the playlists you want.

It needs no Premium, no key and no other account, and has no limit of 200 songs. It is a copy from the day Spotify made the
file: later changes on Spotify don't arrive by themselves, but adding a newer file updates the playlists with the same names.
Each server allows 6 playlists per listener unless the admin raises it (Settings, "Most playlists per listener").

## Can I use it with an existing music library?

Yes, with limits for now. Accounts, the dashboard, stats from plays, backups of Navidrome's database and updates work
whatever the songs are. Lyrics, genres and mixes reach songs inside Sonomill's library folder (mixes only MP3 files), and
the nightly jobs write tags into those MP3s. [docs/EXISTING-LIBRARY.md](EXISTING-LIBRARY.md) has the two ways to set it
up and what each one does to your files.

## Can my family use it?

Yes. Each person gets their own Navidrome login, their own library and their own playlists, and nobody sees anyone
else's songs or plays. Sonomill warns before you add a second listener, because sharing music with other people is
where copyright law starts to matter.

## Can it count what we play on YouTube in a browser?

Yes, with the free Web Scrobbler browser add-on. Each listener pastes an address and their own token into it once, and
their YouTube plays then count toward their Home tab and mixes. The steps, for listeners and for the admin, are in
[BROWSER-LISTENS.md](BROWSER-LISTENS.md).

## Something broke. Where do I report it?

[Open an issue](https://github.com/1maginated/sonomill/issues/new/choose) with the bug form. For security problems use
[SECURITY.md](../SECURITY.md) instead.
