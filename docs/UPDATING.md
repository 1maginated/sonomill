# Updating Sonomill by hand

How to move a running Sonomill to a newer version, how to back up first, and how to go back if something breaks. There are
three layouts; use the one your server runs. An automatic updater (roadmap item 30) will do the same steps for you later.

Your settings, data and logs are never replaced by an update. Files you edited yourself are kept, with the new version
saved next to them as `<name>.new`.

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

```sh
cd sonomill
git rev-parse HEAD > ../sonomill-before-update.txt     # remember where you were
git pull --ff-only
docker compose up -d --build
```

Check: Admin > System shows no new red rows, the listener page signs in, and `docker compose ps` shows every service
running.

Rolling back:

```sh
git checkout "$(cat ../sonomill-before-update.txt)"
docker compose up -d --build
```

If the update also moved Navidrome to a newer version (the `navidrome` image tag in `docker-compose.yml`), Navidrome may
have upgraded its database. Going back to the older Navidrome then needs the database from the backup
([BACKUPS.md](BACKUPS.md), "Restoring").

## B. pipx (no Docker): 2 steps

```sh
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
python deps-check.py

# 4. Start the tasks again
Start-ScheduledTask 'Navidrome Dashboard'; Start-ScheduledTask 'Sonomill Listener Page'
```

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

## Keeping yt-dlp current

YouTube breaks old yt-dlp versions often. Docker updates it each time the scheduler starts. On Windows:
`winget upgrade yt-dlp.yt-dlp`. With pipx: `pipx upgrade yt-dlp` if you installed it that way.
