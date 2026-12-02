# Installing Sonomill (draft)

There are three ways to run Sonomill. Pick one.

| | Docker (recommended) | pipx (no Docker) | Windows scheduled tasks |
|---|---|---|---|
| For | Linux, a NAS, Windows or macOS with Docker | Windows (or Linux) without Docker; the laptop helper | the original server, until it switches over |
| Runs the jobs | the scheduler container | `sonomill run` | about 19 Task Scheduler tasks |
| Updates | `git pull && docker compose up -d --build` | `pipx upgrade sonomill && sonomill upgrade` | by hand |

## A. Docker

1. Get Sonomill and set your folders:

   ```sh
   git clone https://github.com/1maginated/sonomill && cd sonomill
   cp .env.example .env          # then edit .env: SONO_MUSIC_DIR, SONO_ND_DATA, TZ, SONO_BIND_IP
   docker compose up -d
   ```

   This starts four containers: `navidrome` (:4533), `scheduler`, `dashboard` (the listener page on :4541; the dashboard itself
   stays inside the container and opens from the listener page's Admin tab) and
   `receiver` (:8766), each with a
   health check (`docker compose ps` shows them healthy within a minute or two). Everything listens on `SONO_BIND_IP`, which
   is 127.0.0.1 (this computer only) until you change it. To reach it from your phone, follow one recipe in
   [docs/EXPOSURE.md](docs/EXPOSURE.md): home network only, Tailscale, or your own domain with Caddy or nginx.
2. Open `http://localhost:4533` and create the first account (the admin). Then save a login for Sonomill's scripts:

   ```sh
   docker compose exec -it scheduler python set-nd-login.py            # your listening account
   docker compose exec -it scheduler python set-nd-login.py --service  # optional: a separate admin only the scripts use
   ```
   The first command also puts your Navidrome user id into `users.json`. If a container named `navidrome` already runs on
   this computer, set `SONO_ND_CONTAINER` in `.env` to another name.
3. Your settings live in `sonomill-home/` (the `SONO_HOME_DIR` folder): check `users.json` and put your
   playlist link in `users.secrets.json` (`{"u1": {"sources": {"main": "https://www.youtube.com/playlist?list=..."}}}`).
   For age-restricted or private playlists, export a `cookies.txt` into `sonomill-home/` and set
   `SONO_YTDLP_COOKIES=/sonomill/cookies.txt` in `.env`.
4. Add your own keys and contact: listener page > Admin > **Settings > Services & keys** (or the `SONO_*` lines in `.env`).
   At least set your e-mail as the MusicBrainz contact; a Last.fm key is free and improves discovery. Nothing is preset.
   [docs/KEYS.md](docs/KEYS.md) lists every service, what it needs and what happens without it.
5. Check the jobs and run one now:

   ```sh
   docker compose exec scheduler python scheduler.py list
   docker compose exec scheduler python scheduler.py now library-sync
   ```

**Local AI (optional).** Sonomill talks to any OpenAI-style model server. LM Studio on the same computer works as is
(`SONO_AI_BACKEND=lmstudio`, reached through `host.docker.internal`). For a bundled Ollama, set `COMPOSE_PROFILES=sonomill,ollama`
(CPU) or `sonomill,gpu` (NVIDIA; needs the NVIDIA Container Toolkit, or Docker Desktop with WSL2 on Windows), plus
`SONO_AI_BACKEND=ollama` and `SONO_AI_HOST=ollama`. Models download only for the extras you switch on in
`sonomill-home/dashboard/config.json` (`"extras": {"tagger": true}`); see `python models.py list`.

**The Navidrome plugin** (Sonomill Bridge, `navidrome-plugin/dist/sonomill.ndp`): copy it into `<SONO_ND_DATA>/plugins`, and in
Navidrome set its event URL to `http://receiver:8766/plugin` (the containers share a network) and its auth token to the
contents of `sonomill-home/listen-receiver-plugin.token`.

**Upgrading** rebuilds the image; on start the containers copy the new app files into `sonomill-home/`. Your settings, data
and logs are never touched, and a file you edited yourself is kept, with the new version next to it as `<name>.new`.

## B. pipx (no Docker)

```powershell
winget install Python.Python.3.13
winget install Gyan.FFmpeg
py -3.13 -m pip install --user pipx
py -3.13 -m pipx ensurepath  # then close PowerShell and open a new one, so the pipx and sonomill commands are found
pipx install git+https://github.com/1maginated/sonomill
sonomill setup            # copies the app into %USERPROFILE%\Sonomill (or SONO_HOME) and checks the tools
sonomill run              # the scheduler with the dashboard, listen receiver and now-playing poll
sonomill service install  # optional: start it at logon (one scheduled task instead of 19; systemd --user on Linux)
```

Navidrome runs however you like (its own installer, or `docker compose up -d navidrome`). Settings are the same files as in
Docker, in the home folder: `dashboard\config.json`, `users.json`, `users.secrets.json`, `schedule.json`. The scripts run
from the home folder exactly as on the original server: `sonomill script users.py`, `sonomill now nightly-digest`.
Save the scripts' Navidrome login with `sonomill script set-nd-login.py`; it also fills your Navidrome user id into
`users.json`. The listener page is `http://localhost:4541/sonomill/`; to reach it from your phone see
[docs/EXPOSURE.md](docs/EXPOSURE.md). Then add your own keys and contact under Admin > Settings > Services & keys
([docs/KEYS.md](docs/KEYS.md)).

## Extras

**Listener page** (`http://localhost:4541/sonomill/`). Every listener signs in with their Navidrome login. Switch it off
with `"listener_web": {"enabled": false}` in `dashboard/config.json`. Navidrome admins get the Admin tab (the dashboard);
switch that off with `"admin_web": {"enabled": false}`. Its address, path and proxies are in
[docs/EXPOSURE.md](docs/EXPOSURE.md).

**SoundCloud and Bandcamp.** `sonomill script extsources.py fetch <link>` (Docker: `docker compose exec scheduler python
extsources.py fetch <link>`) puts new songs in the quarantine folder (`<music>/incoming`). `extsources.py list` shows them,
`promote <key|all> --apply` moves them into the library and `reject <key>` sets one aside for good. To let the nightly run
promote them, set `"sources": {"auto_promote": "matched"}` (only confident MusicBrainz matches) or `"all"`, and
`"auto_promote_hours"` for how long a song waits first (24 by default).

**Covers.** Admin tab > Settings > Covers picks how a YouTube thumbnail becomes a square cover: a preset (Light: CPU
only, never AI, the default; Balanced; Best) or a method per shape (Custom), official album art from Cover Art Archive
(off by default), and where AI outpaint runs (off, this computer, or ComfyUI on another computer at `"comfyui_url"`).
Every original thumbnail is kept in `<covers>/orig`, so **Redo covers** can rebuild them all when the settings change
(`python cover_router.py redo` previews, `--apply` writes and keeps each old cover in `<covers>/backup`).
AI outpaint (Balanced, Best or Custom, with "Where it runs" set) needs ComfyUI. The nightly `cover-ai` job paints the
waiting covers in the quiet hours, up to the nightly limit; with "Hold AI covers for review" on they wait under **Review AI
covers** until an admin picks Use it or Skip. The default graph (`cover_ai_workflow.json`) uses core nodes and an
SDXL-style inpainting checkpoint (`"comfyui_checkpoint"`); point `"comfyui_workflow"` at your own API-format graph for
FLUX.2 klein (Apache-2.0) or anything else, and use `"comfyui_workflow_by_shape"` (for example
`{"inset_rect": "flux2-klein.json", "wide_title": "my-other-graph.json"}`) to give each cover shape its own graph. Check the
licence of any model you plug in: Qwen-Image 2.1, for one, is under a research-only licence, so Sonomill never uses it by
default. While "Hold AI covers for review" is on, pictures Sonomill cannot tell apart (art or live action) are treated as
art, because an admin sees every AI cover first. Text-only lyric cards and big titles are found by a small text detector
(PP-OCRv3, Apache-2.0, 2.4 MB, fetched once with the face model; `SONOMILL_TEXTDET_MODEL` points at a local copy for offline
installs). Without it those covers are treated as plain pictures. `python cover_ai.py status | run --dry-run | approve all`.

**Taste layer.** `"taste": {"enabled": true}` turns on the short- and long-term taste profile and the "New in your rotation"
mix. It runs in the nightly job; nothing to download.

**Playlist box.** Needs AudioMuse-AI (AGPL-3.0), which runs as its own Docker stack: `python audiomuse_setup.py --write`
writes `audiomuse/.env` with fresh secrets, then `docker compose -f audiomuse/docker-compose.yaml up -d`. Its first scan
of a large library takes hours. Then switch on `"playlist_box": {"enabled": true}`.

## Keeping it private

- **The admin dashboard is the listener page's Admin tab** (`/sonomill/admin`), open only to Navidrome admins. The dashboard
  program behind it (port 4540) has no login of its own, so it only listens on this computer: inside the container with
  Docker (the port is not published), on 127.0.0.1 with pipx. Don't publish or forward 4540. Opening it on the server
  itself (`http://localhost:4540`, pipx) shows the owner-only parts too.
- **The listener page (:4541)** uses Navidrome logins. To reach it from phones, put it behind HTTPS (Tailscale Serve or
  Funnel, or Caddy/nginx; see [docs/EXPOSURE.md](docs/EXPOSURE.md)); the session cookie is then marked Secure. Never
  forward 4533, 4541 or 8766 on your router directly: forward only 80 and 443 to a reverse proxy. Sessions last `listener_web.session_hours` (72 by default);
  a user you take admin rights from keeps them until their session ends or the page restarts.
- **The listen receiver (:8766)** needs its token on every request.
- **Docker** runs Sonomill's containers as root unless you set `PUID`/`PGID` in `.env`; set them on a shared machine.
  AudioMuse-AI's compose file uses its `latest` image; pin a version with `AUDIOMUSE_IMAGE` if you want repeatable updates.
- Keep `.env`, `users.secrets.json`, `*.token`, `*.key` and `cookies.txt` private; `.gitignore` already keeps them out of git.

## Changing job times

`schedule.default.json` lists every job; do not edit it (an upgrade replaces it). Put changes in `schedule.json` next to it:

```json
{"jobs": {"library-sync": {"every": "15m"},
          "discovery-weekly": {"enabled": false},
          "nightly-digest": {"daily": "02:45", "steps": {"digest": {"timeout": 900}}}}}
```

The scheduler picks the change up within a minute. Triggers: `every` ("30m"), `daily` ("03:30"), `weekly` ("mon 03:05"),
`cron` ("*/30 * * * *"). Times are local (`TZ` in Docker).

---

# C. Windows scheduled tasks (the original setup)


> Draft. Some steps assume the path clean-up in the release plan is done (every path read from `config.json`). Until then the scripts expect `C:\navidrome` and `D:\Music`.

## 1. Install the tools

Run these in PowerShell:

```powershell
winget install Python.Python.3.13
winget install Docker.DockerDesktop
winget install yt-dlp.yt-dlp
winget install Gyan.FFmpeg
```

Start Docker Desktop once and let it finish setting up.

## 2. Get Sonomill

```powershell
git clone https://github.com/<you>/sonomill C:\sonomill
cd C:\sonomill
py -3.13 -m pip install -r requirements.txt
python deps-check.py
```

`deps-check.py` lists anything that is missing.

## 3. Choose your folders

Copy `config.example.json` to `dashboard\config.json` and set:

| Key | What it is | Example |
|---|---|---|
| `nav` | where Sonomill lives | `C:\sonomill` |
| `music` | the music folder (library, covers, playlists) | `D:\Music` |
| `nd_data` | Navidrome's data folder (its database and backups) | `D:\NavidromeData` |
| `tailscale_ip` | optional: this PC's Tailscale address, to listen away from home | leave empty |

Any value can also be set with an environment variable, `SONO_<KEY>` (for example `SONO_MUSIC`).

### Player switches (`players` block)

Sonomill works with any Subsonic player. A few features only make sense with AmpSonic on iPhone, so each has a switch in the `players` block of `dashboard\config.json`. The example file has the values for a new install. Any switch can also be set with `SONO_PLAYERS_<NAME>`, for example `SONO_PLAYERS_QUEUE_REFILL=0`. Long-running tasks pick up a change within 30 seconds.

| Switch | What it does | New install |
|---|---|---|
| `ampsonic_features` | Master switch. `false` turns `queue_refill` and `gap_recovery` off and makes the welcome text generic | `false` unless your listeners use AmpSonic |
| `queue_refill` | `brain_radio_refill.py` tops up AmpSonic's server-synced queue with Brain Radio picks (AmpSonic only) | `false` |
| `nowplaying_poll` | `nowplaying_poll.py` records track starts from Navidrome's getNowPlaying. The plugin below does this better | `true` until the plugin is installed |
| `gap_recovery` | Recovers missed days from screenshots of AmpSonic's statistics screen (owner-only) | `false` |
| `plugin_events` | `listen_receiver.py` accepts the Sonomill Bridge Navidrome plugin's play, pause, stop and skip events on `/plugin` | `true` |
| `onboarding_player` | Which app's settings the welcome message lists: `ampsonic`, `feishin`, `symfonium` or `other` | `other` |
| `player_label` | How dashboard and digest text name the phone app | `phone app` |
| `autoplay_client` | Client name `autoplay-endpoints.py` reports on | `ampsonic` |
| `stream_start_users` | Navidrome usernames whose stream log lines count as track starts (players that stream every play, such as the browser or Feishin). AmpSonic plays from its cache, so leave AmpSonic listeners out | `[]` |

### Navidrome plugin (Sonomill Bridge)

Needs Navidrome 0.64 or newer. Copy `sonomill.ndp` into Navidrome's `plugins` folder, then in Navidrome go to **Settings > Plugins > Sonomill Bridge**, set **event URL** to `http://<receiver address>:8766/plugin` and **auth token** to the contents of `listen-receiver-plugin.token` (made by `listen_receiver.py` on its first start), tick the users whose plays Sonomill should see, and turn it on. In Docker, `127.0.0.1` is the container itself: use the address the receiver listens on (for example your Tailscale address). Leave the similar-songs URL empty for now.

## 4. Start Navidrome

Copy `.env.example` to `.env` and set your folders and listen address in it (Docker Compose reads it automatically; `docker-compose.yml` itself needs no edits), then:

```powershell
docker compose up -d
```

Open `http://localhost:4533` and create the first account. It is the server's admin. Then create a second, normal account for yourself to listen with, and keep the admin login in a key file (see `nd_admin.py`).

## 5. Add your playlist

Copy `users.example.json` to `users.json`. Put your Navidrome user id and your YouTube playlist under `sources`. Check it:

```powershell
python users.py
```

## 6. First sync

```powershell
powershell -ExecutionPolicy Bypass -File sync.ps1
```

The first run downloads the whole playlist and can take a while. Navidrome picks up new files within two minutes.

## 7. Schedule it

Each `Register-*.ps1` script registers one Windows scheduled task. Start with the nightly digest and the boot check. The dashboard has its own script, `dashboard\Register-DashboardTask.ps1`. (The playlist sync is a scheduled task on the original server too, but it doesn't have a `Register-*.ps1` script yet. Adding one is on the release plan.)

```powershell
powershell -ExecutionPolicy Bypass -File Register-BootCheckTask.ps1
powershell -ExecutionPolicy Bypass -File Register-DigestTask.ps1
```

Then open the listener page at `http://localhost:4541/sonomill/` and sign in with a Navidrome admin login; the dashboard
is its Admin tab (on the server itself it also opens at `http://localhost:4540`).

## 8. Your phone

Install a Subsonic app and add the server `http://<this PC>:4533` with your listening account. Turn on "report plays" (scrobbling) so your daily mixes learn from what you play. To listen away from home, put this PC and your phone on the same Tailscale network.

## 9. Add another listener (optional)

Create their Navidrome account, then:

```powershell
python users-admin.py add --uid u2 --display "Name" --youtube <playlist link> --nd-login <their login>
python listener_library.py setup u2 --apply
```

Every command is a dry run until you add `--apply`.

## Checking that everything works

```powershell
python feedhealth.py
```

It checks every scheduled job, the feeds, the backups and the free space, and it changes nothing.
