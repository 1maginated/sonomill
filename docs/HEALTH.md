# Health checks and alerts

Sonomill watches three layers: the **machine**, **Docker and Sonomill's own programs**, and **Navidrome and your data**.
Everything shows on the listener page's **Admin > System** tab. With alerts set up, problems also reach your phone.

## What is checked

| Layer | Check | Where you see it |
|---|---|---|
| Machine | CPU and RAM (alert after 5 minutes over 90%), free disk space, unexpected restarts | System > Health and Machines |
| Docker | Every container has a health check (`docker compose ps` shows "healthy"). `restart: unless-stopped` restarts a container that crashes, and the dashboard flags any that is unhealthy or stopped. | System > Machines, `docker compose ps` |
| Sonomill | The scheduler writes a heartbeat; every job's last result is checked; the listen receiver and Now Playing poll must be alive | System > Jobs, System > Backups (Safety checks) |
| Your own jobs | A scheduled job on this computer needs a file that is gone, even when the job reports success ("missing job files", [below](#a-job-that-needs-a-file-that-is-gone)) | System > Health |
| Navidrome and data | Navidrome answers; its nightly database backup is under 26 hours old; Sonomill's own backup ran and passed ([BACKUPS.md](BACKUPS.md)) | System > Backups |

Run the same checks by hand at any time; nothing is changed:

```sh
docker compose exec scheduler sonomill script feedhealth.py   # pipx: sonomill script feedhealth.py
docker compose ps                                       # each container healthy?
```

## When a disk fills up

Sonomill's storage guard (`diskguard.py`) watches two drives: the one with your music (library) and the one with
Sonomill's own folder (data). Each has two floors:

| Drive | Shown as low below | Jobs held back below | Held jobs run again from |
|---|---|---|---|
| Library | 50 GB | 10 GB | 15 GB |
| Data | 15 GB | 5 GB | 10 GB |

Below the second floor, the jobs that write to that drive (playlist sync, discovery, cover AI, tempo tiers, backup,
model downloads) wait instead of running half-way, and you get one alert, then a reminder every 6 hours while it lasts.
System > Jobs shows them as "held: disk nearly full". They run again by themselves at their next time once the drive is back
above the last column (so a drive hovering at the floor doesn't switch them on and off), and you get one more alert then. The guard never deletes anything. The dashboard, the
listener page and the alerts keep running.

Change the floors, or switch the guard off, in `users.json`:

```json
"storage_guard": {"enabled": true, "library": {"warn": 50, "stop": 10, "resume": 15}, "data": {"warn": 15, "stop": 5, "resume": 10}}
```

The older `"min_free_gb"` setting still works and sets the library's second floor.

## A job that needs a file that is gone

A server can have jobs of its own next to Sonomill's: a Windows scheduled task, or an entry in `extra_jobs` in
`schedule.json`. When such a job starts or imports one of Sonomill's old script files and an update removes that file, the job
stops working. Task Scheduler may still show success, because a script often ends normally after a step in it failed.

The check "missing job files" (24 Dec 2026) reads the scripts your enabled jobs start and names each file that isn't there. It
also says what to write instead. Two examples:

| In your script | Write |
|---|---|
| the path of an old file, such as `C:\navidrome\digest.py`, after `python` | `-m sonomill.listening.digest` in its place, with the app folder as the working folder ("Start in" of the task) |
| `import durable` | `from sonomill.core import durable`, with the app folder on Python's path |

To see the full paths, run `python -m sonomill.ops.lost_files` in the app folder. If the job isn't needed any more, disable it:
only enabled jobs are read.

The updater looks at the same thing before it installs a version. When your jobs use files that the new version removes, it
doesn't install by itself. You get one message, and Settings > System > Updates names the jobs. Change them, or press **Install anyway**.
`python -m sonomill.ops.lost_files v0.4.1` shows the same for a release you name, once `git fetch --tags` has fetched it.

What it can't see: tasks only an administrator may read, and a path your script puts together in a way it can't work out.

## Watching your own Windows tasks

On a server whose jobs run from Windows Task Scheduler, **Tasks** lists Sonomill's tasks with their last result. To see one of
your own there too, such as a backup, add its exact name to `config.json` (Settings > System, Configuration file):

```json
"watch_tasks": ["My nightly copy"]
```

Sonomill then says when it fails or is gone. It never starts, stops or changes it.

## Getting alerts on your phone

The `health-alerts` job runs every 10 minutes. It sends one message when a check turns bad, a reminder after 24 hours if it
is still bad, and a "Fixed" message when it recovers. The built-in scheduler runs it. If you run Sonomill with Windows scheduled
tasks instead, add its task once: `powershell -ExecutionPolicy Bypass -File contrib\windows\Register-HealthAlertsTask.ps1`. When
alerts are set up and the job hasn't run for an hour, Health and Settings > Notifications say so. Set any of these under
**Settings > Services and keys** (or in `.env`):

**ntfy (recommended, free, no account).** On your phone:

1. Install the ntfy app ([Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy),
   [iPhone](https://apps.apple.com/app/ntfy/id1625396347)).
2. Tap **+** and subscribe to a topic with a long random name, for example `sonomill-` and twenty random letters. Anyone who
   knows the topic name can read the alerts, so make it hard to guess, or run your own ntfy server.
3. Paste `https://ntfy.sh/<that name>` as **Phone alerts (ntfy)** in **Settings > Services and keys**.
4. Open **Settings > Notifications** and press **Send a test**.

**Discord, Slack or anything else:** paste an incoming webhook address as **Alert webhook**.

Test it from a terminal too:

```sh
docker compose exec scheduler sonomill script health_alerts.py --test
```

### Choosing which alerts you get

**Settings > Notifications** (14 Dec 2026) lists every check that can send a push. For each one pick **Warnings and problems**,
**Problems only**, **Off**, or **Usual**, which follows the usual level set at the top of the page. There you also switch
alerts off altogether and set how often a lasting problem is repeated (24 hours unless you change it). The next run, within
10 minutes, uses the new choices. The storage guard's "drive nearly full" message follows its own row. Security changes and
password reset requests always reach you and aren't listed. A reset asked for with a name that has no account reaches your
phone at most three times a day; **Listeners > People** lists the newest ones.

The page saves into `dashboard/config.json`, which you can also edit by hand:
`{"alerts": {"min_level": "bad", "repeat_hours": 12, "checks": {"feed:deps": "off", "users:*": "bad"}}}`.
`users:*` covers the row for each listener. The older `"quiet": ["feed:deps"]` list still works and means "off".

## When the whole machine is down

Nothing on a machine that is off, frozen or offline can send an alert. That needs a service somewhere else that expects to
hear from Sonomill and tells you when it doesn't:

- **[healthchecks.io](https://healthchecks.io)** (free for up to 20 checks): create a check with period 10 minutes and grace
  20 minutes, connect it to e-mail or the ntfy/Discord integration, and paste its ping URL as **Check-in address**.
- **[Uptime Kuma](https://github.com/louislam/uptime-kuma)** on another computer: add a "Push" monitor and paste its URL.
  Uptime Kuma can also watch Navidrome's address from outside.

The check-in is sent every 10 minutes, before any other work, so it keeps working even when other alert settings are empty.

## Keeping Docker itself running

- Let Docker start with the computer: Docker Desktop **Settings > General > Start Docker Desktop when you sign in**; on
  Linux, `sudo systemctl enable docker`.
- On Windows, start or restart Docker Desktop from the Start menu, the tray icon or a scheduled task. **Don't** start it from
  inside another app's terminal (an AI assistant or an IDE): Docker then runs as that app's child and stops whenever the
  app updates or closes.
- Optional watchdog (Windows): a scheduled task every 5 minutes that runs `docker info` and starts Docker Desktop if it
  doesn't answer turns a long outage into a few minutes.
- Docker's memory: on Windows, `%USERPROFILE%\.wslconfig` caps the WSL VM (for example `memory=10GB`). Leave a few GB for
  Windows itself, and more if you run local AI models outside Docker.
