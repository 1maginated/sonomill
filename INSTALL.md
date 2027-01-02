# Installing Sonomill

This guide takes you from nothing to a working server with backups and alerts. Plan on about 30 minutes, plus the time
your first playlist takes to download.

**How Sonomill starts, in one line per system**

| You installed with | It starts by itself | Start or restart it by hand |
|---|---|---|
| Docker | Yes: Docker starts the containers with the computer (`restart: unless-stopped`) | `docker compose up -d` / `docker compose restart` |
| pipx on Windows | Once **Settings > System > Start-up** (or `sonomill service install`) is on: when you sign in to Windows, without a window | `sonomill start`, or the Sonomill icon / `sonomill stop` then `sonomill start` |
| pipx on Linux | Once **Settings > System > Start-up** (or `sonomill service install`) is on: when you sign in; with the computer after `sudo loginctl enable-linger <you>` | `systemctl --user restart sonomill` |

**Contents:** [Before you start](#before-you-start) · [A. Docker](#a-docker-recommended) ·
[B. pipx (no Docker)](#b-pipx-no-docker) · [After installing](#after-installing-the-checklist) ·
[Extras](#extras) · [Keeping it private](#keeping-it-private) · [Upgrading](#upgrading) · [Changing job times](#changing-job-times) ·
[Troubleshooting](#troubleshooting) · [Uninstalling](#uninstalling)

## Before you start

**You need**

- A computer that stays on: Windows 10/11, Linux, a NAS that runs Docker, or macOS. 2 CPU cores and 4 GB of RAM are
  enough for the core features; local AI models need much more (see [Hardware](#hardware)).
- Disk space for your music (about 8 MB a song, so about 8 GB per 1,000 songs) plus a few GB for Sonomill, and ideally a
  second disk or a cloud drive for backups.
- A YouTube playlist (public, unlisted, or private with cookies). SoundCloud and Bandcamp links work too.
- A Subsonic music app for your phone (any works: AmpSonic, Symfonium, Substreamer, play:Sub ...) or Feishin on a computer.

**Pick one way to run it**

| | A. Docker (recommended) | B. pipx (no Docker) |
|---|---|---|
| For | Linux, a NAS, Windows or macOS with Docker | Windows or Linux without Docker, or a spare laptop |
| Installs | Navidrome and Sonomill together, with health checks and restic/rclone for backups | Sonomill only; you run Navidrome yourself |
| Updates | `docker compose pull && docker compose up -d` | `pipx upgrade sonomill && sonomill upgrade` |

(The original server's layout with about 19 Windows scheduled tasks is in [contrib/windows/README.md](contrib/windows/README.md).)

### Hardware

Pick the row that matches what you want to switch on. Every AI extra is off on a new install, so you can start on the first
row and move up later. Speeds and memory are measured on the project's own machines (8 Dec 2026 model audit): a server with
a 6-core Ryzen 5 PRO 4650G, 32 GB of DDR4 and no graphics card, and a laptop with an RTX 5060 (8 GB) and 32 GB of DDR5.

| Setup | CPU | RAM | Graphics card | What it gives you |
|---|---|---|---|---|
| **Core only** | 2 cores | 4 GB | none | Downloads, MusicBrainz tags, covers (Light preset), lyrics, daily mixes, the listener page, backups |
| **AI on the CPU, light models** (light preset) | 4 cores | 8 GB | none | Genre tagging, the playlist box and the Ask box with Qwen3.5 2B. Answers are weaker than the 4B's; not measured on Sonomill's jobs yet. Switch in Settings > AI and Worker or with `sonomill script model_presets.py --apply light`, which also suggests a preset for your computer |
| **AI on the CPU, small models** (repo defaults) | 4 cores | 16 GB | none | Genre tagging with Qwen3.5 4B (4.7 GB loaded, about 17 s a song) and the Ask box with a 9B |
| **AI on the CPU, large models** (the project's server) | 6 cores | 32 GB | none | Tagging with Qwen3.6 35B-A3B (19.2 GB, about 22 s a song), artist lookup with a 27B (18.9 GB, about 95 s an artist, at night), playlist box recipes with MiniCPM5 15B (9.2 GB, about 10 s). One large model is loaded at a time |
| **Playlist box** (adds AudioMuse-AI) | x86 with AVX2 (Intel 4th gen, AMD Zen or newer) or ARM64 | 4 GB more | none | Describe-a-playlist and sound search. Uses up to 6 cores (`AUDIOMUSE_WORKER_CPUS`); the first scan of a large library takes hours |
| **AI covers** (ComfyUI) | any | 16 GB with a graphics card, 32 GB or more without | optional; NVIDIA with 8 GB for speed | Cover outpainting. With a card: Qwen-Image-Edit-2511 (Q4) used about 6.8 GB and took 85 to 110 s a cover on the RTX 5060. Without one it works but is slow: about an hour a cover on the project's server (from memory, not timed). Your processor and how fast your memory is (DDR4 or DDR5) decide. To skip that: **Settings > Covers > Where it runs > Cloud service**, with a free daily allowance ([docs/KEYS.md](docs/KEYS.md)) |
| **Second computer** ([Sonomill Worker](docs/WORKER-SETUP.md)) | any | 16 GB or more | optional, 8 GB | Runs the AI jobs above on a laptop or desktop when it is idle, so the server can stay on the core row. A job only starts with 12 GB of RAM (8 GB on a desktop profile) and 3 GB of video memory free |
| **Promo video render** (contributors only) | any | 16 GB | NVIDIA, 8 GB | Rendering the project's promo video on the laptop. Not needed to run Sonomill |

Notes:
- Disk: about 8 GB per 1,000 songs, plus each model you download (the sizes above are close to the file sizes).
- The numbers come from 30 tagging items, 30 artists, 8 playlist-box prompts and 10 covers. Your speeds will differ with
  your CPU, memory speed and library.
- Text models also run on a graphics card through LM Studio or Ollama (NVIDIA, AMD or Intel through Vulkan), which is
  faster, but we have not measured Sonomill's jobs that way yet.
- A model bigger than your free memory will not load. Keep the large-model row to one model at a time, or send them to a
  Worker.
- To use the large-model row, name your models in the `local_models` block of `config.json` (for example `big` and
  `tagger`), then run `sonomill script localmodels.py`: it checks that every model Sonomill asks for is really on your AI server.
  `sonomill script model-compare.py` and `sonomill script embed-compare.py` try other text and audio models on a sample of your own library first.

## A. Docker (recommended)

**1. Install Docker.** Windows and macOS: [Docker Desktop](https://www.docker.com/products/docker-desktop/), then in its
settings turn on *Start Docker Desktop when you sign in*. Linux: [Docker Engine](https://docs.docker.com/engine/install/)
and `sudo systemctl enable --now docker`.

**2. Get the two files and set your folders.** They come with the newest release, already set to use its ready-made image.
On a Raspberry Pi or another ARM machine, use [Build the image yourself](#build-the-image-yourself) for this step: the
ready-made image is for Intel and AMD computers.

Windows PowerShell:

```powershell
mkdir sonomill
cd sonomill
curl.exe -fLO https://github.com/1maginated/sonomill/releases/latest/download/docker-compose.yml
curl.exe -fL -o .env https://github.com/1maginated/sonomill/releases/latest/download/env.example
```

macOS, Linux, or a POSIX shell:

```sh
mkdir sonomill
cd sonomill
curl -fLO https://github.com/1maginated/sonomill/releases/latest/download/docker-compose.yml
curl -fL -o .env https://github.com/1maginated/sonomill/releases/latest/download/env.example
```

Open `.env` in a text editor and set at least:

| Setting | What to put |
|---|---|
| `SONO_MUSIC_DIR`, `SONO_LIBRARY`, `SONO_LISTENERS` | where the music goes (forward slashes on Windows: `D:/Music`) |
| `SONO_ND_DATA` | Navidrome's data folder |
| `SONO_BACKUP_DIR` | where the nightly backup goes: best on a **different disk** |
| `TZ` | your time zone, e.g. `America/New_York`, so jobs run at night |
| `SONO_BIND_IP` | leave `127.0.0.1` for now; [docs/EXPOSURE.md](docs/EXPOSURE.md) explains phone access |

The Sonomill containers run as UID/GID `1000:1000` with Linux capabilities dropped. On Linux, set `PUID` and `PGID` to the
owner IDs of the writable Sonomill home, music and backup folders. The entrypoint checks that the home folder is writable
and prints the configured IDs if it is not. On Windows and macOS, the host file-sharing permissions still control access.

**3. Start it.**

```sh
docker compose up -d
docker compose ps        # wait until navidrome, scheduler, dashboard and receiver say "healthy" (a minute or two)
```

The first start downloads the images. `SONO_IMAGE` in `.env` says which Sonomill you get:
`SONO_IMAGE=ghcr.io/1maginated/sonomill:latest` is the newest release, `:beta` the Beta channel, and a version like
`:0.5.0` stays on that version. The [Releases page](https://github.com/1maginated/sonomill/releases) lists what changed in
each one.

**4. Create the Navidrome admin.** Open `http://localhost:4533` and create the first account; it is the server's admin.

> **Easier from here:** open `http://localhost:4541/sonomill/admin/` and sign in with that account. (Up to version 0.4.0 you
> land on your music pages first. Press **Admin** there.)
> **Settings > Get started** opens by itself on a new install. It links your account and saves the scripts' login, takes
> your playlist link, starts the first sync, and then checks backups and alerts, so steps 4 to 7 below can be done there.
> The commands stay here for anyone who prefers them.

To save a login for Sonomill's scripts from the command line:

```sh
docker compose exec -it scheduler sonomill script set-nd-login.py            # your listening account
docker compose exec -it scheduler sonomill script set-nd-login.py --service  # a separate admin only the scripts use, for adding listeners; Listeners > Add someone makes it with one press
```

The first command also puts your Navidrome user id into `users.json`. (If a container named `navidrome` already runs on
this computer, set `SONO_ND_CONTAINER` in `.env` to another name before step 3.)

**5. Add your playlist.** Open `http://localhost:4541/sonomill/` and sign in with your Navidrome account. In **Admin > Listeners > People**, find Owner and choose **Change link** on the main source. Sonomill stores the URL in its private secrets file. You can add playlists there later too; no JSON edit is needed.

For age-restricted or private playlists, export a `cookies.txt` into `sonomill-home/` and set
`SONO_YTDLP_COOKIES=/sonomill/cookies.txt` in `.env`.

**6. Run the first sync.**

```sh
docker compose exec scheduler python scheduler.py now library-sync
```

The first run downloads the whole playlist and can take a while; Navidrome shows new songs within two minutes. After that
the sync runs every 8 minutes by itself (`python scheduler.py list` shows every job).

**7. Continue in the listener page.** As a Navidrome admin you get the **Admin** tab: that is the dashboard. Now do the
[checklist](#after-installing-the-checklist).

### Build the image yourself

For ARM machines (a Raspberry Pi, some NAS models, Apple silicon Macs), for changing the code, and for the playlist box
(`audiomuse/`), get the whole repository instead of the two files. You need [git](https://git-scm.com/downloads). ARM is
[not tested yet](docs/FAQ.md).

```sh
git clone https://github.com/1maginated/sonomill
cd sonomill
cp .env.example .env     # Windows PowerShell: Copy-Item .env.example .env
```

Set your folders in `.env` as in step 2 and leave `SONO_IMAGE` empty. The first `docker compose up -d` then builds the image,
which takes a few minutes. This gets the newest code on `main`; for a tested release add its tag to the clone:
`git clone --branch v0.5.0 https://github.com/1maginated/sonomill`. The
[updater](docs/UPDATING.md#the-updater-since-14-dec-2026) also needs this kind of install.

## B. pipx (no Docker)

**1. Install the tools.** Windows (PowerShell; `winget` comes with Windows 11 and current Windows 10):

```powershell
winget install -e --id Git.Git --source winget
winget install -e --id Python.Python.3.13 --source winget
winget install -e --id Gyan.FFmpeg --source winget
winget install -e --id restic.restic --source winget
winget install -e --id Rclone.Rclone --source winget
```

A PowerShell window only knows the programs that were there when it opened, so **close it and open a new one**. Then:

```powershell
py -3.13 -m pip install --user pipx
py -3.13 -m pipx ensurepath
```

restic makes the backups. If you leave its line out, **Get it** under Admin > Settings > Get started fetches it later.

Linux: install Python 3.11+, git, pipx, ffmpeg, restic and rclone from your package manager (`sudo apt install git python3 pipx
ffmpeg restic rclone`), then run `pipx ensurepath`.

**2. Install Sonomill.** In another **new** window:

```sh
pipx install git+https://github.com/1maginated/sonomill
sonomill setup
```

`sonomill setup` puts the app in its home folder, creates your settings files and lists the tools; none should say
MISSING. The home folder is `%USERPROFILE%\Sonomill` on Windows and `~/sonomill-home` on Linux and macOS (installs made before
9 Dec 2026 keep `~/sonomill`), so it never clashes with a `git clone` of this repository. `sonomill home` prints it, and
`SONO_HOME` changes it. For a tested release instead of the newest code, put its tag at the end:
`pipx install git+https://github.com/1maginated/sonomill@v0.5.0`.

**3. Run Navidrome** with these two folders, and Sonomill finds everything by itself:

| | Windows | Linux, macOS |
|---|---|---|
| Music folder | `%USERPROFILE%\Sonomill\music\library` | `~/sonomill-home/music/library` |
| Data folder | `%USERPROFILE%\Sonomill\navidrome-data` | `~/sonomill-home/navidrome-data` |

- **Windows, to keep:** download the `windows_amd64_installer.msi` file from
  [Navidrome's releases](https://github.com/navidrome/navidrome/releases) and give it the two folders when it asks. Navidrome
  then starts with Windows. Its settings are in `navidrome.ini` in the folder it was installed to.
- **Windows, to try it out:** download the `windows_amd64.zip` file from the same page, unpack it, and run this in the
  unpacked folder. Navidrome runs until you close the window.

  ```powershell
  $env:ND_MUSICFOLDER = "$HOME\Sonomill\music\library"
  $env:ND_DATAFOLDER = "$HOME\Sonomill\navidrome-data"
  .\navidrome.exe
  ```
- **Anything else:** [Navidrome's own guide](https://www.navidrome.org/docs/installation/), or
  `docker compose up -d navidrome` from a clone of this repository.

If Navidrome already uses your library, keep its folders and set the same ones in Sonomill: **Settings > System > Configuration file**, `library`, `nd_data` and,
if Navidrome is not at `http://127.0.0.1:4533`, `navidrome_url`. Turn on Navidrome's nightly database backup as well
(`ND_BACKUP_PATH`, `ND_BACKUP_SCHEDULE`, `ND_BACKUP_COUNT`; the compose file has working values). **Settings > Navidrome** lists
how Navidrome is set up and warns when one of its settings stops something in Sonomill. **Change Navidrome's settings** on the same
page gives you the lines to write for the 15 most people need, such as downloads, share links and Last.fm.

Open `http://127.0.0.1:4533` and create the first account. It is the server's admin.

**4. Start Sonomill** and leave the window open:

```sh
sonomill run
```

After a minute or two it says "Sonomill is running", or why it couldn't start. Open `http://127.0.0.1:4540` on the same
computer. **Settings > Get started** opens by itself on a new install. Sign in there with the account from step 3, paste
your playlist link and press **Start it now**: the first songs show in Navidrome a few minutes later. **Settings >
System > Start-up** (or `sonomill service install`) starts Sonomill when you sign in to the computer, without a window, so you can
close this one then.

`sonomill stop` stops Sonomill, and so does **System > Machines > Stop Sonomill**. `sonomill start` starts it without a window. On
Windows, `sonomill shortcuts install` (or **Settings > System > Start-up**) puts a Sonomill icon on the desktop and in the Start menu: it opens the
dashboard, and starts Sonomill first if it's off. Without a window, what Sonomill says goes to `digest/scheduler/sonomill.log` in its home folder.

Listeners, and you on your phone, use `http://localhost:4541/sonomill/`. Now do the checklist below.

<details><summary>The same from the command line</summary>

1. `sonomill script set-nd-login.py` saves the scripts' Navidrome login and fills your user id into `users.json`.
2. In **Listeners > People** on `http://127.0.0.1:4540`, use **Change link** on Owner's main source to save your playlist. The
   link is kept in Sonomill's private secrets file; you do not need to edit JSON.
3. `sonomill now library-sync` runs one sync. Do this while `sonomill run` is stopped.

</details>

With pipx, leave out `docker compose exec scheduler` in these docs: `python X` becomes `sonomill script X`.

## After installing: the checklist

Do these once. Each takes a few minutes and they are what keep a server safe for years. **Admin > Settings > Get started**
checks the first three for you and shows which are still open.

1. **Your contact and keys.** **Admin > Settings > Services and keys**: put your e-mail as the MusicBrainz contact (services
   ask every app for one). No other key is needed to start: similar artists for discovery come from Deezer's public catalogue. Every service is explained in [docs/KEYS.md](docs/KEYS.md).
2. **Backups off the machine.** Sonomill backs up its settings, play history, Navidrome's database and covers every night
   with restic, first to `SONO_BACKUP_DIR`. Add a second disk or a cloud drive and **write down the backup password**
   (`sonomill script backup.py password`). Steps: [docs/BACKUPS.md](docs/BACKUPS.md).
3. **Alerts.** Paste an ntfy topic (free phone app) as *Phone alerts*, and a healthchecks.io ping URL as *Check-in address*
   so you hear about it even when the whole machine is down. Test with `sonomill script health_alerts.py --test`.
   Details: [docs/HEALTH.md](docs/HEALTH.md).
4. **Your phone.** Add the server to your Subsonic app with your listening account and turn on "report plays" (scrobbling),
   so Sonomill can learn from what you play. For listening away from home, pick a recipe in
   [docs/EXPOSURE.md](docs/EXPOSURE.md) (home network, Tailscale, or your own domain with HTTPS).
5. **Songs you play on YouTube (optional).** If you play music on YouTube or YouTube Music in a browser, a free add-on called
   [Web Scrobbler](https://github.com/web-scrobbler/web-scrobbler#installation) can tell Sonomill, so those songs shape your mixes too. Open your listener page
   (`http://localhost:4541/sonomill/`), go to **You > Count what you play on YouTube** and follow the steps there. The page
   gives you the two details to paste. Everyone you invite has the same steps on their own page. The songs stay on your
   server; nothing goes to ListenBrainz. More help, including listeners outside your home: [docs/BROWSER-LISTENS.md](docs/BROWSER-LISTENS.md).
6. **Check it.** Admin > System > Backups lists every safety check. After the first night, everything there should be green.

## Extras

Heavy features are off until you switch them on; models download only then.

**Local AI (optional).** See [Hardware](#hardware) for what each extra needs. Sonomill talks to any OpenAI-style model server. LM Studio on the same computer works as is
(`SONO_AI_BACKEND=lmstudio`, reached through `host.docker.internal`). For a bundled Ollama, set `COMPOSE_PROFILES=sonomill,ollama`
(CPU) or `sonomill,gpu` (NVIDIA; needs the NVIDIA Container Toolkit, or Docker Desktop with WSL2 on Windows), plus
`SONO_AI_BACKEND=ollama` and `SONO_AI_HOST=ollama`. Models download only for the extras you switch on in
`sonomill-home/dashboard/config.json` (`"extras": {"tagger": true}`); see `sonomill script models.py list`.

**Lyrics timing (optional, `"extras": {"lyrics_align": true}`).** Synced lyrics from LRCLIB are timed against someone
else's copy of a song, so on a YouTube upload they can run a second early or late. With this extra on, the nightly
`lyrics-align.py` step listens to your own file with a small Whisper model (CPU is fine; `pip install stable-ts`, about
140 MB of model on first use) and moves each song's lyrics by one offset, only when most lines agree. Originals are kept
in the AI folder; `python -m sonomill.lyrics.align --undo` puts them back.

**AI lyrics and lyrics in recommendations (optional, `"lyrics_transcribe"` and `"lyrics_similarity"` extras).** Songs
with no lyrics anywhere can get words from the singing itself (Qwen3-ASR, `pip install qwen-asr`, about 4 GB of model on
first use; Whisper large-v3 as fallback), clearly marked as AI and replaced as soon as real lyrics turn up. Lyrics can
also count towards "sounds like" in recommendations. Both are switched on and tuned in Settings > Lyrics; see
[docs/LYRICS.md](docs/LYRICS.md).

**Remote laptop AI (optional).** This repository includes a Windows laptop agent and installer. Use a private LAN or
Tailscale address, restrict the agent port (8189 by default) to the Sonomill server, and create a unique token with
`python worker/create-token.py`. Start with [the Sonomill Worker setup guide](docs/WORKER-SETUP.md); local LM Studio
or bundled Ollama work without a second computer.

**The Navidrome plugin** (Sonomill Bridge, `navidrome-plugin/dist/sonomill.ndp`) records exact plays and skips from
every player. Open **Settings > Navidrome** and press **Connect**: Sonomill copies the plugin into Navidrome's
plugins folder, points it at the receiver with its own token and switches it on, through Navidrome's admin interface
(Navidrome 0.64 or newer, no restart). The same from a shell, in the home folder: `python -m sonomill.ops.bridge connect`. With
Docker, Navidrome's data folder is read-only to Sonomill, so first copy `sonomill.ndp` from `navidrome-plugin/dist` in
Sonomill's home folder (`SONO_HOME_DIR`, default `sonomill-home`) into `<SONO_ND_DATA>/plugins`, then press Connect.
Instant Mix uses Sonomill's picks when `sonomill` is first in Navidrome's agents. This repository's `docker-compose.yml` sets that
(`SONO_ND_AGENTS` in `.env` changes it). Navidrome reads it when its container is made, so after an update that changes it, run
`docker compose up -d --no-deps navidrome`; a restart isn't enough. Without Docker, put `Agents = "sonomill,deezer,lastfm,listenbrainz"`
in `navidrome.toml` and restart Navidrome. The same page says whether Navidrome really asks Sonomill.
Sonomill's picks need sound data of your songs (below); until it is there Navidrome's other sources answer.

**Sound data.** The Radio mix, "New in your rotation", the lists made from your taste, Sonomill's picks in Instant Mix and
activity tags that find more songs need to know how your songs sound. Switch it on in Admin > Settings > AI and Worker > **Sound
data** (or `"extras": {"sound_data": true}` in `config.json`). It downloads a 118 MB model once (the audio half of
[CLAP](https://huggingface.co/laion/clap-htsat-unfused), Apache-2.0) and then works for 15
minutes of every hour until all songs are done, at about a second a song on a 4-core processor. No graphics card is needed, about 0.6 GB of
memory is used while it runs, your music files are only read, and nothing is sent anywhere. Not available on a Mac with an
Intel processor. On Windows it may ask for Microsoft's Visual C++ Redistributable. A server that runs its jobs as Windows
scheduled tasks needs one that runs `python -m sonomill.audio.sound_data` every hour. For a computer without internet, set
`SONOMILL_CLAP_MODEL` to your own copy of the file.

**Listener page** (`http://localhost:4541/sonomill/`). Every listener signs in with their Navidrome login. Switch it off
with `"listener_web": {"enabled": false}` in `dashboard/config.json`. Navidrome admins get the Admin tab (the dashboard);
switch that off with `"admin_web": {"enabled": false}`. Its address, path and proxies are in
[docs/EXPOSURE.md](docs/EXPOSURE.md).

**More listeners.** First give Sonomill a Navidrome admin of its own that only its jobs use: make the account in
Navidrome, then run `sonomill script set-nd-login.py --service` (from a copy of the repository: `python -m sonomill.accounts.set_login --service`).
In Admin > Settings > Library, switch off "New accounts get it" on your music library, so a new account sees nothing until
its own library is made. Then switch on multi-user in Admin > Settings > People and add them from Admin >
Listeners > Add someone, or:

```sh
sonomill script users-admin.py add --uid u2 --display "Name" --youtube <playlist link> --nd-login <their login>
python listener_library.py setup u2 --apply
```

Every command is a dry run until you add `--apply`.

**Gym labels.** `Gym` is a personal workout-context label, not a standard genre. The starter `users.example.json` has no Gym source, and a fresh install does not add the tag from generic genre, keyword or model scores. Tracks you explicitly put in your own `Gym Seed` playlist are positive examples; automatic classification beyond those seeds starts only after at least 8 matched seed tracks, or an accepted Gym source playlist with at least 50 tracks. Configure the optional Gym source in that install's `users.json` and `users.secrets.json`, or keep a local seed list. Daily Gym mixes are skipped when too few songs match. Keep each install's seeds and classifier output local; never copy training data or a classifier from another library.

**SoundCloud and Bandcamp.** `extsources.py fetch <link>` puts new songs in the quarantine folder (`<music>/incoming`).
`extsources.py list` shows them, `promote <key|all> --apply` moves them into the library and `reject <key>` sets one aside
for good. To let the nightly run promote them, pick it in **Settings > Music sources** under "Add new songs to the library":
only the songs MusicBrainz is sure of, or every song. A song waits 24 hours first, unless you change that too.

**Covers.** Admin > Settings > Covers picks how a YouTube thumbnail becomes a square cover: a preset (Light: CPU only,
never AI, the default; Balanced; Best) or a method per shape (Custom), official album art from Cover Art Archive (off by
default), and where AI outpaint runs (off, this computer, or ComfyUI on another computer, whose address goes in below it). Every
original thumbnail is kept in `<covers>/orig`, so **Redo covers** can rebuild them all when the settings change
(`python -m sonomill.covers.router redo` previews, `--apply` writes and keeps each old cover in `<covers>/backup`).
AI outpaint (Balanced, Best or Custom, with "Where it runs" set) needs ComfyUI. The nightly `cover-ai` job paints the
waiting covers in the quiet hours, up to the nightly limit; with New AI covers on "Ask me first" (the default) they wait under
**Library > Cover review** until an admin picks Use, Skip or Flag, one by one or with **Use all**. On "Use automatically" (on that
page, and in Settings > Covers) they go into the songs by themselves, except one that shows a line. **In songs** on that page lists every cover Sonomill put into a song, also crops, fills, official art and found covers,
with an Undo (`<covers>/changes.jsonl` is the record). The old pictures of crops, fills and official art take at most 500 MB in
`<covers>/backup`; the oldest go first, and then a plain crop of the kept thumbnail stands in for Undo. The default graph (`cover_ai_workflow.json`) uses core nodes and an
SDXL-style inpainting checkpoint (`"comfyui_checkpoint"`). More than one place can paint at the same time: tick the others
under **Paint here too, at the same time**. This computer, another computer and the cloud service then share one queue, no
cover is painted twice, each can have its own hours, and a place that is slow, busy or switched off doesn't hold up the
others. "Most AI covers a night" counts them all together. **Redo covers** shows what each place is doing and how long a
cover takes there (`python -m sonomill.covers.lanes` prints the same).
To use another graph, point `"comfyui_workflow"` at your own API-format graph for FLUX.2 klein (Apache-2.0) or anything else, and use `"comfyui_workflow_by_shape"` (for example
`{"inset_rect": "flux2-klein.json", "wide_title": "my-other-graph.json"}`) to give each cover shape its own graph. Check the
licence of any model you plug in: Qwen-Image 2.1, for one, is under a research-only licence, so Sonomill never uses it by
default. Sonomill cannot tell art from live action, so every picture is treated as art and real people can get odd faces at the
edges; Undo takes such a cover out. Text-only lyric cards and big titles are found by a small text detector
(PP-OCRv3, Apache-2.0, 2.4 MB, fetched once with the face model; `SONOMILL_TEXTDET_MODEL` points at a local copy for offline
installs). Without it those covers are treated as plain pictures. `python -m sonomill.covers.ai status | run --dry-run | approve all`.
A sharp picture on a blurred copy of itself is cut out first. Each painted cover is checked for a line where the picture
ends; one with a line is painted once more, so a cover can take twice as long, and the better of the two stays. With a graph
that shows the model the whole canvas (Qwen-Image, FLUX.2 klein), painting starts from flat grey.
`python -m sonomill.covers.ai trial --out FOLDER` paints 20 covers into a folder only, to compare before and after.

**Taste layer.** **Settings > Mixes and Discovery > Learn from what people play** turns on the short- and long-term taste
profile and the "New in your rotation" mix. It runs in the nightly job, and it needs **sound data** of your songs (see above).

**Release Radar.** **Settings > Mixes and Discovery > Release Radar** gives each listener a playlist of new songs by the artists
they play. Off by default, because it downloads songs: up to 3 GB for everybody together, which you can change there. Songs
nobody keeps leave after four weeks and are deleted 30 days later. `python -m sonoweb.radar --dry-run` lists what it would add, takes up to 15 minutes and changes no songs or playlists.

**Playlist box.** Needs AudioMuse-AI (AGPL-3.0), which runs as its own Docker stack: `sonomill script audiomuse_setup.py --write`
writes `audiomuse/.env` with fresh secrets, then `docker compose -f audiomuse/docker-compose.yaml up -d`. Its first scan
of a large library takes hours. Then switch it on under **Library > Playlist box**.

## Keeping it private

- **The admin dashboard is the listener page's Admin tab** (`/sonomill/admin`), open only to Navidrome admins. The dashboard
  program behind it (port 4540) has no login of its own, so it only listens on this computer: inside the container with
  Docker (the port is not published), on 127.0.0.1 with pipx. Don't publish or forward 4540.
- **The listener page (:4541)** uses Navidrome logins. To reach it from phones, put it behind HTTPS (Tailscale Serve or
  Funnel, or Caddy/nginx; see [docs/EXPOSURE.md](docs/EXPOSURE.md)). Never forward 4533, 4541 or 8766 on your router
  directly: forward only 80 and 443 to a reverse proxy. Sessions last `listener_web.session_hours` (72 by default). Someone who
  ticks "Keep me signed in on this device" stays signed in while they use it at least every `listener_web.keep_days` (30 by
  default, 0 takes the box away), 180 days at most; the Admin tab still asks for the password after `session_hours`.
- **The listen receiver (:8766)** needs its token on every request.
- **Docker** runs Sonomill's containers as UID/GID `1000:1000` by default, with all Linux capabilities dropped and
  `no-new-privileges` enabled. Set `PUID`/`PGID` in `.env` to match writable host-folder ownership on Linux.
- Keep `.env`, `users.secrets.json`, `*.token`, `*.key`, `rclone.conf` and `cookies.txt` private; `.gitignore` already keeps
  them out of git. The backup is encrypted, but its password is in `dashboard/keys.secrets.json`: keep a copy elsewhere.

## Upgrading

```sh
# Docker, installed from the two files (Windows PowerShell: curl.exe)
curl -fLO https://github.com/1maginated/sonomill/releases/latest/download/docker-compose.yml
docker compose pull && docker compose up -d
# Docker, from a git clone that builds its own image
git pull && docker compose up -d --build
# Docker, from a git clone with a ready-made image (SONO_IMAGE in .env)
git pull && docker compose pull && docker compose up -d
# pipx
sonomill stop
pipx upgrade sonomill
sonomill upgrade
sonomill start
```

**Upgrading a Docker install made before 4 Dec 2026.** Older versions ran the containers as root, so on Linux the
`sonomill-home`, music and backup folders belong to root and the new non-root containers stop with a message saying so.
Fix it once with `sudo chown -R 1000:1000 sonomill-home music sonomill-backups` (your folders and your `PUID:PGID`), or
keep running as root by setting `PUID=0` and `PGID=0` in `.env`. Windows and macOS (Docker Desktop) are not affected.

**yt-dlp.** YouTube breaks old yt-dlp versions, so the scheduler container fetches the current yt-dlp into
`sonomill-home/.tools/` each time it starts and uses it instead of the image's copy. Offline, it keeps the last good copy.
Restart it to update (`docker compose restart scheduler`); set `SONO_YTDLP_UPDATE=0` in `.env` to keep the image's version.

On start, the new app files are copied into the home folder. Your settings, data and logs are never touched, and a file you
edited yourself is kept, with the new version next to it as `<name>.new`. A backup before a big upgrade never hurts:
`sonomill script backup.py run`. Full steps, including how to roll back and the Windows scheduled-task layout:
[docs/UPDATING.md](docs/UPDATING.md).

## Changing job times

`schedule.default.json` lists every job; don't edit it (an upgrade replaces it). Put changes in `schedule.json` next to it:

```json
{"jobs": {"library-sync": {"every": "15m"},
          "backup": {"daily": "04:00"},
          "discovery-weekly": {"enabled": false},
          "nightly-digest": {"daily": "02:45", "steps": {"digest": {"timeout": 900}}}}}
```

The scheduler picks the change up within a minute. Triggers: `every` ("30m"), `daily` ("03:30"), `weekly` ("mon 03:05"),
`cron` ("*/30 * * * *"). Times are local (`TZ` in Docker).

## Troubleshooting

| What you see | What to do |
|---|---|
| A container is not "healthy" in `docker compose ps` | `docker compose logs --tail 100 <name>`. Most often a folder in `.env` is wrong or not shared with Docker Desktop. |
| No songs appear | `docker compose exec scheduler python scheduler.py now library-sync` and read its output; job logs are in `digest/scheduler/` in the home folder. Check the playlist link in `users.secrets.json`. |
| YouTube asks to "confirm you're not a bot" or a video is age-restricted | It often passes by itself: Sonomill waits, tries again less and less often, and no song is lost. If it keeps happening, or for an age-restricted video, set YouTube cookies: in **Settings > Music sources** (a browser name such as `firefox`, or the path of a `cookies.txt`), or with Docker as in step 5. A cookie is a full login to that account, and YouTube may restrict an account used for downloading, so don't use your main one. |
| The listener page says "admin dashboard is not running" | `docker compose restart dashboard`, then `docker compose logs dashboard`. |
| Phone can't connect from outside | Follow one recipe in [docs/EXPOSURE.md](docs/EXPOSURE.md); `127.0.0.1` in `SONO_BIND_IP` means this computer only. |
| Backups fail | `docker compose exec scheduler sonomill script backup.py status`, then [docs/BACKUPS.md](docs/BACKUPS.md). A "wrong password" means the saved password is not the one this backup was made with. |
| Everything stopped at once | Is Docker running? Start Docker Desktop from the Start menu or tray (not from another app's terminal) and see "Keeping Docker itself running" in [docs/HEALTH.md](docs/HEALTH.md). |

Anything else: `sonomill script feedhealth.py` lists every check with what is wrong, and you can open an issue on GitHub.

## Uninstalling

```sh
docker compose down            # stops and removes the containers; your folders stay
```

Your music, `sonomill-home`, Navidrome's data and the backups are ordinary folders; delete them only if you are sure. With
pipx: `sonomill stop`, `sonomill service remove` and `sonomill shortcuts remove` (if you used them), then `pipx uninstall sonomill`.
