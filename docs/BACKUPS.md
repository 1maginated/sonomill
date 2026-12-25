# Backups

Sonomill backs itself up every night with [restic](https://restic.net), a free, open-source backup program. restic
encrypts everything before it leaves the machine and only stores what changed since the last run, so a nightly backup of
a few hundred MB takes seconds once the first one is done. Sonomill calls restic as a separate program (the `backup` job,
`backup.py`). The Docker image already contains restic and rclone.

Without Docker, restic may be missing. **Get it** (Admin > Settings > Get started, or System > Backups) then downloads the
restic project's own release from GitHub (about 14 MB, 40 MB on disk) once you say yes. Sonomill checks the file against a
checksum it carries and keeps the program in its `helpers` folder, so nothing is installed in the system. A restic you
already have, from winget, apt or Homebrew, is used instead and never replaced. To go to the version a newer Sonomill
names, delete the program from `helpers` and press Get it again.

## What is saved

| What | Why it matters | Default |
|---|---|---|
| Sonomill's home folder: `dashboard/config.json`, `users.json`, `users.secrets.json`, `dashboard/keys.secrets.json`, tokens, `schedule.json`, `digest/` (play history, taste profile, mixes, requests) | Months of listening history and every setting. None of it can be downloaded again. | always |
| Navidrome's database (the newest copy from Navidrome's own nightly backup, or a safe snapshot of the live one) | Every account, play count, star, rating and playlist | always |
| Covers (`<music>/covers`, including the original thumbnails) | Hours of cover work (AI covers especially) | on |
| The music itself | Most songs can be downloaded again from the playlists | off |

Logs, caches, `__pycache__`, the `ai/` model folder and the programs in `helpers/` are left out.

Switch covers or music on or off in `dashboard/config.json`:

```json
{"backup": {"covers": true, "music": false, "keep": {"daily": 7, "weekly": 4, "monthly": 6}, "check_day": "sun"}}
```

`"enabled": false` turns backups off; the dashboard then warns about it.

## Where it goes

Out of the box the backup goes to a folder on the same computer: `SONO_BACKUP_DIR` in `.env` with Docker
(`./sonomill-backups` by default), or `sonomill-backups` next to the home folder with pipx. That copy protects you from
mistakes and a damaged database, but **not from a dead disk, theft or fire**. Do at least one of these:

- **Another disk.** Point `SONO_BACKUP_DIR` at an external drive or a NAS share (Docker), or choose the drive and folder
  in **Admin > Settings > Storage and backups > Backups** (`D:\SonomillBackups`, `/mnt/nas/sonomill`).
- **A cloud drive through rclone** (Google Drive, OneDrive, Dropbox, Backblaze B2, S3 and about 70 more):

  ```sh
  # Docker
  docker compose exec -it scheduler rclone config --config /sonomill/rclone.conf
  # pipx / Windows
  rclone config --config "%USERPROFILE%\Sonomill\rclone.conf"
  ```

  Make a remote (for example `gdrive`), then set Backup location to `rclone:gdrive:sonomill`. Sonomill finds
  `rclone.conf` in its home folder by itself. On a server without a browser, rclone prints a command to run on a computer
  that has one ("remote config"), so you can sign in there.
- **Another computer over SSH:** `sftp:you@nas.local:/backups/sonomill` (set up an SSH key first).

The dashboard (**Admin > System > Backups**) shows where backups go, when the last one ran, its size and the snapshots
kept, and warns while they only live on this computer.

## The password

restic encrypts the backup with a password. Sonomill makes one on the first run and keeps it in
`dashboard/keys.secrets.json`. **Without it the backup cannot be read**, and that file is inside the backup. So print it
once and keep it in a password manager or on paper:

```sh
docker compose exec scheduler sonomill script backup.py password   # Docker
sonomill script backup.py password                          # pipx
```

## Commands

```sh
sonomill script backup.py run             # back up now (add --dry-run to see what would be saved)
sonomill script backup.py status          # where backups go and how the last run went
sonomill script backup.py snapshots       # list snapshots
sonomill script backup.py check           # verify the repository (the nightly job also does this every Sunday)
```

The built-in scheduler runs the backup every night. A server that uses Windows scheduled tasks instead needs its own task,
once: `powershell -ExecutionPolicy Bypass -File contrib\windows\Register-BackupTask.ps1` (2:30 AM).

With Docker, put `docker compose exec scheduler` in front. Running from a copy of the repository without pipx, use
`python -m sonomill.ops.backup` in place of `sonomill script backup.py` (the backup code moved into the sonomill package;
the old name keeps working through `sonomill script` and the scheduler).

## Restoring

Restores always go into an **empty** folder, so nothing live is overwritten by mistake. You then copy back what you need.

**One file or a setting** (say `users.json` from last week):

```sh
sonomill script backup.py snapshots
sonomill script backup.py restore <snapshot id> --target /tmp/restore --include /sonomill/users.json
```

In Docker, paths inside the backup are the container's: `/sonomill/...` (home folder), `/navidrome-data/backup/...`
(Navidrome database) and `/music/covers/...`. Copy the file back into the matching folder on your computer.

**Everything, on the same or a new machine:**

1. Install Sonomill as in [INSTALL.md](../INSTALL.md) but don't start it yet (Docker: stop after editing `.env`).
2. Make the backup location reachable again: the same disk or folder, or `rclone config` with the same remote, and set
   `SONO_BACKUP_REPOSITORY` in `.env` (or Backup location in Settings once it runs).
3. Give it the old password: `SONO_BACKUP_PASSWORD=...` in `.env`, or `sonomill script backup.py password --set`.
4. `docker compose run --rm scheduler sonomill script backup.py restore latest --target /sonomill/restore` (pipx: `sonomill script
   backup.py restore latest --target <empty folder>`).
5. Copy the restored home folder's contents over the new home folder, and the Navidrome backup file into the Navidrome
   data folder as `navidrome.db` (with Navidrome stopped; delete any `navidrome.db-wal` and `navidrome.db-shm` there).
   Copy covers back into `<music>/covers`.
6. Start everything (`docker compose up -d`) and check **Admin > System > Backups**.

Music that was not in the backup downloads again from the playlists on the next sync.

## Already using another backup tool?

That's fine. Back up the same folders with it (the Sonomill home folder, Navidrome's `backup` folder, `<music>/covers`) and
set `"backup": {"enabled": false}`. If you'd like a web page for restic itself, [Backrest](https://github.com/garethgeorge/backrest)
is a free UI for restic that can open the same repository.
