# Updating Sonomill by hand

How to move a running Sonomill to a newer version, how to back up first, and how to go back if something breaks. There are
three layouts; use the one your server runs. The updater below does the same steps for you, with a backup, a health check
and automatic rollback.

Your settings, data and logs are never replaced by an update. Files you edited yourself are kept, with the new version
saved next to them as `<name>.new`.

## The updater (since 14 Dec 2026)

`updater.py` installs a release for you. It runs as its own scheduled job, never inside the dashboard:

- **Windows:** run `contrib\windows\Register-UpdaterTask.ps1` once. It adds the task "Sonomill Updater", which runs
  `python updater.py tick` every 15 minutes.
- **Docker, on the host:** add a cron line in the folder that holds `docker-compose.yml`:
  `*/15 * * * * cd /path/to/sonomill && python3 updater.py tick` and set `"updates": {"layout": "docker"}` in
  `dashboard/config.json`. The updater can't update the containers from inside one, and it needs a git clone: an install
  made from the two files updates by hand, as in [section A](#a-docker-most-installs-3-steps).
- **pipx:** not covered; use `pipx upgrade sonomill`.

Then Admin > Settings > System > Updates has **Install now**. On Windows it starts the Sonomill Updater task at once (since
15 Dec 2026); elsewhere the install waits for the next tick, at most 15 minutes. Until the run ends the page says
"queued, starts by" a time and then "Installing", and checks again by itself while the dashboard restarts. With **Install by itself** on, the updater also installs inside the
maintenance window you pick: patch updates (0.2.0 to 0.2.1) on Stable, minor ones too when you allow them, and every
pre-release on Beta. A new major version is never installed this way; read its notes and run
`python updater.py run --target vX.Y.Z --major` yourself.

Each install, in order:

1. Checks that the folder is a clean checkout of this repository and that the release tag exists. Edited tracked files
   stop the update before anything changes. When it would install by itself and the version removes a file that one of your
   own jobs on this computer uses, it waits and tells you ([HEALTH.md](HEALTH.md#a-job-that-needs-a-file-that-is-gone)).
2. Backs up: `sonomill script backup.py run` when backups are set up, and always a copy of the settings files in
   `local/update-backups/<time>/`.
3. Notes which of the dashboard, the listener page and (with Windows scheduled tasks) the listen receiver answer.
4. Stops the services, checks out the release, runs `pip install -r requirements.txt`, starts the services again. With
   Windows scheduled tasks it then restarts the listen receiver (browser plays, Instant Mix) and the Now Playing poll, if they
   run. They stay up until the new files and packages are there, so only plays sent in those few seconds can be missed.
5. Waits up to 3 minutes for everything from step 3 to answer again, the listen receiver included.
6. If step 4 or 5 fails, it goes back to the commit from before the same way.

A plain checkout that you start yourself (layout `git`) has nothing that restarts it: the new files are there, and
Settings > System > Updates says so until you restart Sonomill.

You get one ntfy (or webhook) message either way. A version that had to be rolled back isn't tried again by itself.
`python updater.py status` shows the last run; `python updater.py rollback` goes back to the commit from before it.

### The Beta channel (since 15 Dec 2026)

After every merge to `main` whose tests pass on Ubuntu and Windows, GitHub publishes a Beta pre-release such as
`v0.3.1-beta.4` ([.github/workflows/beta.yml](../.github/workflows/beta.yml)). Its notes are the changelog lines waiting
for the next release. Servers on Stable never see a Beta.

To get each Beta installed by itself, set Admin > Settings > System > Updates to channel **Beta**, switch **Install by itself**
on and pick the window. On Beta the server asks GitHub every hour instead of every week, and when the window opens it
installs the newest Beta, so several merges in one day arrive together. Each install restarts the dashboard and the
listener page for about a minute, so pick hours when nobody is listening; a wider window gets merges onto the server
sooner.

A Beta goes through the same steps as any install: backup, health check and rollback. A Beta that had to be rolled
back isn't tried again; the next one is. There is no popup or "is out" message for a Beta the updater will install, only
the "Sonomill updated to ..." message after it. A checkout sitting on a Beta tag reports that Beta as its version.

Switching back to Stable never goes backwards by itself: the server stays where it is until a release newer than its
Beta comes out (after `0.3.1-beta.4` that is `0.3.1` or `0.4.0`). Settings > System > Updates says so and names that release.
Going back further is left out on purpose: an older version may not read settings or data a newer one already changed.
`python updater.py rollback` goes back one install, to the version you had just before.

### A server whose folder isn't a checkout yet

The updater needs a checkout of this repository. To turn an older, hand-copied folder into one, with a backup made first:

1. Pause the sync job and stop the dashboard and listener page. Compare the folder with `main` and write down what you
   changed on purpose.
2. Keep your own git history, if there is one, by copying its `.git` somewhere else. Then put a fresh clone's `.git` in
   its place and run `git reset --hard origin/main`. Files git doesn't know stay where they are; never run `git clean`.
3. Keep your own files **untracked, not ignored**: git refuses to overwrite an untracked file, but replaces an ignored one
   without asking. `git config status.showUntrackedFiles no` keeps `git status` readable.
4. Personal dashboard panels go to `local/panels/`. Docker changes go to `docker-compose.override.yml`, for example a
   second address for Navidrome. If your containers were made under another project name, set `COMPOSE_PROJECT_NAME` in
   `.env`, or Docker tries to make a second container with the same name.
5. Run `pip install -r requirements.txt`, `python -m sonomill.ops.deps_check` and `python updater.py status`, then start everything.

## Restarting Sonomill (since 20 Dec 2026)

**Restart Sonomill**, at the top of System > Machines, restarts the dashboard and the listener page. It asks first,
and a sync or nightly job that's running keeps going. The dashboard never stops anything itself; it asks whatever
started them:

- **`sonomill run`** (pipx, `sonomill service install`, a plain checkout): Sonomill's scheduler restarts each of its
  services within a minute.
- **Windows scheduled tasks**: the Sonomill Updater stops and starts the dashboard and listener page tasks at once, and the
  listen receiver and Now Playing poll if they run, then checks they answer again. ntfy hears about it only if one doesn't come back.
- **Docker**: the Sonomill Updater on the host runs `docker compose restart` at its next run, within 15 minutes.

**Stop Sonomill** (since 23 Dec 2026) is on the same card where Sonomill's own scheduler runs everything. It stops the
dashboard, the listener page and every job; Navidrome keeps playing. `sonomill stop` does the same. Start it again with
`sonomill start`, or with the Sonomill icon on Windows. With Docker, use `docker compose stop` on the host.

Without either (a container with no updater on the host, or Sonomill started in a console window), the card says how
to restart it by hand.

## Before any update: back up

```sh
sonomill script backup.py run      # Docker: docker compose exec scheduler sonomill script backup.py run
sonomill script backup.py status   # check the new snapshot is listed
# From a copy of the repository: python -m sonomill.ops.backup run (and status)
```

That backup holds your settings, users, keys and a copy of Navidrome's database (see [BACKUPS.md](BACKUPS.md)). If
backups aren't set up yet, copy these by hand instead: `dashboard/config.json`, `users.json`, `users.secrets.json`,
`dashboard/keys.secrets.json`, and Navidrome's `navidrome.db` (stop Navidrome first so the copy is consistent).

Then read the release notes in [CHANGELOG.md](../CHANGELOG.md) for anything marked as needing a step from you.

## A. Docker (most installs): 3 steps

**Installed from the two files** (`docker-compose.yml` and `.env`, no git):

```sh
cd sonomill
cp docker-compose.yml docker-compose.yml.bak           # keep the old one, in case you go back
curl -fLO https://github.com/1maginated/sonomill/releases/latest/download/docker-compose.yml
docker compose pull && docker compose up -d
```

In Windows PowerShell, type `curl.exe` instead of `curl` and run the last two commands on their own lines. Put your own
changes to the compose file in `docker-compose.override.yml`, so the download doesn't replace them.

To go back, put `docker-compose.yml.bak` back under its old name, set the version you had in `.env`, for example
`SONO_IMAGE=ghcr.io/1maginated/sonomill:0.4.0`, and run the last line again. Set it back to `:latest` when you want updates
again.

**Installed from a git clone:**

```sh
cd sonomill
git rev-parse HEAD > ../sonomill-before-update.txt     # remember where you were
git pull --ff-only
docker compose up -d --build
```

With a ready-made image (`SONO_IMAGE=ghcr.io/1maginated/sonomill:...` in `.env`, since 16 Dec 2026), replace the last line
with `docker compose pull && docker compose up -d`. With a version tag like `:0.3.1`, change it in `.env` first.

Check: Admin > System shows no new red rows, the listener page signs in, and `docker compose ps` shows every service
running.

Rolling back a git clone:

```sh
git checkout "$(cat ../sonomill-before-update.txt)"
docker compose up -d --build
```

If the update also moved Navidrome to a newer version (the `navidrome` image tag in `docker-compose.yml`), Navidrome may
have upgraded its database. Going back to the older Navidrome then needs the database from the backup
([BACKUPS.md](BACKUPS.md), "Restoring").

## B. pipx (no Docker): 2 steps

```sh
sonomill stop
pipx upgrade sonomill
sonomill upgrade
```

Rolling back: `pipx install --force git+https://github.com/1maginated/sonomill@<old tag>` then `sonomill upgrade`.

## C. Windows with scheduled tasks (the original server layout)

This layout runs Sonomill from a folder such as `C:\navidrome` with Windows scheduled tasks
([contrib/windows](../contrib/windows/README.md)). It is only as easy as below when that folder is a plain git checkout
of this repository with no local edits. Check with:

```powershell
cd C:\navidrome
git remote -v      # should show https://github.com/1maginated/sonomill
git status         # should say "nothing to commit, working tree clean"
```

If either is not true (the folder has its own history, or files differ from the repository), don't copy the new
version over it: files you changed on the server would be lost. Bring the folder in line with the repository once
first, and keep server-only scripts in `local/` (git-ignored). After that, an update is these 4 steps:

```powershell
cd C:\navidrome
python -m sonomill.ops.backup run
git rev-parse HEAD | Out-File ..\sonomill-before-update.txt

# 1. Stop the long-running tasks
Stop-ScheduledTask 'Navidrome Dashboard'; Stop-ScheduledTask 'Sonomill Listener Page'

# 2. Get the new version
git pull --ff-only

# 3. New or newer Python packages, then a check
py -3.13 -m pip install -r requirements.txt
python -m sonomill.ops.deps_check

# 4. Start the tasks again
Start-ScheduledTask 'Navidrome Dashboard'; Start-ScheduledTask 'Sonomill Listener Page'
```

Then restart the `YouTube Listen Receiver` and `Navidrome Now Playing Poll` tasks too, if you have them: until then they run the
old version, and Instant Mix with them. `python updater.py` does that by itself. If stopping a task leaves its `python.exe`
behind in Task Manager, end that one as well, or the new one can't start.

The nightly jobs pick up the new files on their next run. Services that run in Docker Desktop (Navidrome, Ollama,
AudioMuse) update separately: change the image tag, then `docker compose up -d <service>` in the folder that holds their
compose file.

Rolling back:

```powershell
cd C:\navidrome
Stop-ScheduledTask 'Navidrome Dashboard'; Stop-ScheduledTask 'Sonomill Listener Page'
git checkout (Get-Content ..\sonomill-before-update.txt)
py -3.13 -m pip install -r requirements.txt
Start-ScheduledTask 'Navidrome Dashboard'; Start-ScheduledTask 'Sonomill Listener Page'
```

Go back to the main branch with `git checkout main` once the fix is out.

### Old copies of Sonomill's scripts

A server that began before Sonomill had its own scheduler can still run copies of a few scripts from the music folder, or from
another folder a scheduled task names. Updates replace the files in the app folder only, so such a copy stays as old as the day
it was made. The health check "old script copies" names each one; `python -m sonomill.ops.old_copies` prints where they are.

For each file it names, first save a copy of it somewhere else. Then:

- **A `.py` script** (`daily-mixes.py`, `prune-removed.py`): replace it with a copy of `contrib/windows/old-name.py` from the
  app folder, under the old script's name. That file is a few lines that start the app's own code, so later updates reach it. It
  finds the app through `sonomill-home.txt` beside it: one line with the app folder's path. A short copy you made before 24 Dec
  2026 keeps working.
- **`task-wrapper.ps1`**: compare the two files. If you never changed yours, replace it with the app folder's.
- **A script that differs in one to three lines only** (a model name, a folder): Health mentions it without a warning, since
  that is most likely your own setting. When an update changes more of the app's file, the warning comes.
- **A script you changed on purpose**: add a comment with `sonomill: keep this copy` to it, and the check leaves it alone.
- **`sync.ps1` and `playlist.ps1` are never named, and must not be replaced**: yours hold your playlist addresses, the app's
  files hold a placeholder, and downloads would stop.

Watch the next run (`task-out.txt` in the music folder). To go back, put the saved file back.

### If git stops on `password-resets.json` or `update-check.json`

Releases before December 2026 tracked two files the app rewrites, `password-resets.json` (forgot-password requests)
and `update-check.json` (the weekly update check), in git by mistake; newer ones don't. On the update that crosses that
change, or a rollback back across it, git can stop with "Your local changes would be overwritten" or "untracked working
tree files would be overwritten". Keep the live copy of the file git names aside for that one step, then put it back
(shown for `password-resets.json`; the same works for `update-check.json`):

```powershell
# Updating
Copy-Item password-resets.json ..\password-resets.keep.json
git checkout -- password-resets.json
git pull --ff-only
Copy-Item ..\password-resets.keep.json password-resets.json

# Rolling back
Move-Item password-resets.json ..\password-resets.keep.json
git checkout (Get-Content ..\sonomill-before-update.txt)
Copy-Item ..\password-resets.keep.json password-resets.json
```

`python updater.py` does this by itself. If a file is lost anyway, the app starts a new one: for `password-resets.json`
only requests waiting for approval (they expire after 7 days) would need to be sent again, and `update-check.json` is
simply checked again.

## Keeping yt-dlp current

YouTube breaks old yt-dlp versions often. Docker updates it each time the scheduler starts. On Windows:
`winget upgrade yt-dlp.yt-dlp`. With pipx: `pipx runpip sonomill install -U "yt-dlp[default,deno]"` (Sonomill uses the copy in its own
folder before any other).
