# The original Windows setup (scheduled tasks, legacy)

> Legacy and optional. The built-in scheduler (`scheduler.py` with `schedule.default.json`) is the supported way to run
> Sonomill. These scripts stay for servers that already use Windows scheduled tasks. Run them from the app folder.
>
> One copy per computer: the task names are fixed, so running these scripts from a second Sonomill folder replaces the first
> one's tasks. Try a second copy with pipx or `sonomill run`, or on a virtual machine.

Most people should use Docker or pipx ([INSTALL.md](../../INSTALL.md)). This is how the very first Sonomill server runs: about 19 Windows
scheduled tasks instead of the built-in scheduler. It is kept for that server and for anyone who wants the same layout.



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
git clone https://github.com/1maginated/sonomill C:\sonomill
cd C:\sonomill
py -3.13 -m pip install -r requirements.txt
python -m sonomill.ops.deps_check
```

`sonomill.ops.deps_check` lists anything that is missing.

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

Needs Navidrome 0.64 or newer. Copy `sonomill.ndp` into Navidrome's `plugins` folder, then in Navidrome go to **Settings > Plugins > Sonomill Bridge**, set **event URL** to `http://<receiver address>:8766/plugin` and **auth token** to the contents of `listen-receiver-plugin.token` (made by `listen_receiver.py` on its first start), tick the users whose plays Sonomill should see, and turn it on. In Docker, `127.0.0.1` is the container itself: use the address the receiver listens on (for example your Tailscale address). To have Instant Mix, AutoPlay and Song Path in every player use Sonomill's picks, also set the similar-songs URL to the same address with `/similar` in place of `/plugin`, and put `sonomill` first in Navidrome's `Agents` setting (only `getSimilarSongs` needs that).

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

Each `Register-*.ps1` script registers one Windows scheduled task. Start with the nightly digest and the boot check. The dashboard has its own script, `contrib\windows\Register-DashboardTask.ps1`. Updates from Admin > Settings > System > Updates need `Register-UpdaterTask.ps1` ([UPDATING.md](../../docs/UPDATING.md)). (The playlist sync is a scheduled task on the original server too, but it doesn't have a `Register-*.ps1` script yet. Adding one is on the release plan.)

```powershell
powershell -ExecutionPolicy Bypass -File contrib\windows\Register-BootCheckTask.ps1
powershell -ExecutionPolicy Bypass -File contrib\windows\Register-DigestTask.ps1
powershell -ExecutionPolicy Bypass -File contrib\windows\Register-BackupTask.ps1
powershell -ExecutionPolicy Bypass -File contrib\windows\Register-TempoTiersTask.ps1
powershell -ExecutionPolicy Bypass -File contrib\windows\Register-HealthAlertsTask.ps1
```

`Register-HealthAlertsTask.ps1` adds the job that sends alerts to your phone, every 10 minutes ([HEALTH.md](../../docs/HEALTH.md)). Without
it, problems only show on the dashboard.

The nightly digest also writes Slowed / Sped Up / Nightcore and your activity tags into the Genre field, but only after you
have written them once by hand (`python -m sonomill.audio.tempo_tags --apply`, then `python -m sonomill.tags.activity_tags --apply`). Until then each night
is a dry run that refreshes the previews in Library > Overview and Library > Activity tags. `Register-TempoTiersTask.ps1` adds the weekly speed
measuring that gives slowed songs their tier ([TEMPO-TAGS.md](../../docs/TEMPO-TAGS.md)).

Then open the listener page at `http://localhost:4541/sonomill/` and sign in with a Navidrome admin login; the dashboard
is its Admin tab (on the server itself it also opens at `http://localhost:4540`).

## 8. Your phone

Install a Subsonic app and add the server `http://<this PC>:4533` with your listening account. Turn on "report plays" (scrobbling) so your daily mixes learn from what you play. To listen away from home, put this PC and your phone on the same Tailscale network.

## 9. Add another listener (optional)

Create their Navidrome account, then:

```powershell
python -m sonomill.accounts.admin add --uid u2 --display "Name" --youtube <playlist link> --nd-login <their login>
python listener_library.py setup u2 --apply
```

Every command is a dry run until you add `--apply`.

## Checking that everything works

```powershell
python -m sonomill.ops.feedhealth
```

It checks every scheduled job, the feeds, the backups and the free space, and it changes nothing.
