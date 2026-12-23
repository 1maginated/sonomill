# Item 44: admin first-run setup guide (plan, 15 Dec 2026)

The owner asked on 15 Dec for "very simple onboarding for admins", like the one listeners already get, shown the first time
an admin opens the Admin tab, and said they were not sure what the setup steps really are. This note finds the real steps
by running a fresh install, says which are required, and proposes the guide. **Approved by the owner on 15 Dec 2026, with
two picks: backups are recommended (with a clear warning when they're on the same disk), not required; and one shared setup
state for all admins.** Where this plan still says backups are required, the pick wins. The original note: **Plan only: nothing is built until the owner
says yes.** The roadmap item is 44 in [../ROADMAP.md](../ROADMAP.md), Theme F.

## How the steps were found

On 15 Dec, in a cloud Linux box (no graphics card, 4 cores, 16 GB):

1. `python -m sonomill setup --home <new folder>` from a clone of `main` (9a176a7), the pipx path in
   [../../INSTALL.md](../../INSTALL.md). The Docker path was read, not run: the repo's rules say an agent never starts Docker.
2. Started the dashboard (`dashboard/server.py`) on the new home and read every panel a new admin would see.
3. Started the listener page (`python -m sonoweb.server`) against a small stand-in for Navidrome (login and an empty
   Subsonic API) and signed in as a brand-new Navidrome admin, before `set-nd-login.py` had run.
4. Ran `feedhealth.py`, `backup.py status` and `sonomill doctor` on the new home.

Not tested from the cloud: a real Navidrome and its first scan, a real playlist download (yt-dlp and restic are not
installed there, and installing what the project lists waits for the owner's yes), the Docker start and its health
checks, LM Studio, a graphics card, a Worker laptop, phone apps and ntfy on a phone. Those are marked **[PC]** below.

## The real setup, in order

Before the Admin tab can open at all (stays in INSTALL.md; the guide can't help here):

- Install (Docker: `.env` folders, `docker compose up -d`; pipx: `sonomill setup`).
- Create the first Navidrome account in Navidrome itself. It is the server's admin.

After that, what Sonomill needs. **Required** means Sonomill doesn't do its main job without it.

| # | Step | Kind | What the code needs | Where it's done today |
|---|---|---|---|---|
| 1 | Link your account and save the scripts' login | Required | Owner (`u1`) linked to a Navidrome account, and `navidrome-login.key` (the scripts' login) | Terminal only: `set-nd-login.py` |
| 2 | Music folder | Required | Sonomill's `library` and Navidrome's music folder are the same folder, with free space | `.env` (Docker) or Settings > Server config (pipx) |
| 3 | First playlist | Required (recommended when the music folder already holds your own songs, 20 Dec, roadmap 65 A1) | A link on any of Owner's playlists (21 Dec) | Right on Get started (21 Dec); Listeners > People |
| 4 | First sync | Required | The scheduler running; one `library-sync` | Terminal: `scheduler.py now library-sync`, then `sonomill run` |
| 5 | Backups | Recommended (owner, 15 Dec) | restic, a backup folder (best on another disk), the password kept somewhere safe, one run | Settings > Storage and backups, terminal `backup.py password` |
| 6 | Phone alerts | Recommended | An ntfy topic, a test message; a check-in address is optional | Settings > Alerts |
| 7 | MusicBrainz contact | Recommended | An e-mail in Services & keys (services ask every app for one) | Settings > Services & keys |
| 8 | Your phone | Recommended | A Subsonic app with "report plays" on | Docs only |
| 9 | Reach it from outside home | Optional | A route in Settings > Connections | Settings > Connections |
| 10 | AI extras | Optional | A preset and a model server (LM Studio or Ollama) | Settings > AI models (suggests Light or Standard from the hardware) |
| 11 | Laptop Worker | Optional | A paired Worker | Settings > Worker > Pair a Worker |
| 12 | Updates | Optional | Channel (Stable is the default) | Settings > Updates |
| 13 | Invite listeners | Optional | Their Navidrome account and source | Listeners > Add someone |
| 14 | Browser listens and the Navidrome plugin | Optional | Web Scrobbler token, `sonomill.ndp` | Docs only |

## Where a new admin gets stuck

What the fresh install showed:

1. **A new admin is told to ask the admin.** Signed in before step 1, the listener page says "Your login isn't set up as a
   Sonomill listener yet. Ask the admin to add you." The admin is the one reading it, and the fix is a terminal command.
2. **Step 1 and step 4 need a terminal.** Everything else has a screen; these two don't.
3. **The first open is a wall of red.** Navidrome "DOWN" (before its database exists the panel shows "SQLite backup failed
   after 3 attempts; refusing an unsafe sidecar copy"), the scheduler "not running", the listen receiver "browser listens
   are being lost". Most of that is normal for an hour-old install, and nothing says so.
4. **The update popup fires on the first open and is wrong.** Every packaged install (Docker and pipx) reports version
   0.0.0, because `updatecheck.installed()` reads `sonomill/__init__.py` and the home folder never gets that folder
   (`sonomill/home.py` skips it). So the first thing a new admin sees is "Sonomill 0.2.0 is out. You have 0.0.0." The
   owner's server is a git checkout and isn't affected.
5. **A state file ships in the repo.** `update-check.json` (the weekly check's answer) is tracked in git and copied into
   every new home, the same kind of problem as `password-resets.json` and `worker-loaded.json`.
6. **Small confusions.** The starter `users.json` has a disabled "Friend" listener; Server health shows a "D: drive" ring
   on Linux; the default backup folder sits beside the home folder, so on the same disk unless the admin moves it.

Items 4 and 5 are bugs, filed as 45 and 46 in Theme G. Item 4 is a one-line fix and makes the very first screen wrong, so
it should go first, on its own PR, even before the guide.

## The proposed guide

### Where it shows

- A new page in the Admin tab, **Get started** (`#/setup`), and a slim card at the top of Overview while setup isn't done:
  "Setup: 3 of 5 done. Next: back up off this disk." One tap opens the page.
- It opens by itself the first time any admin opens the Admin tab **on a new install**, the same way the listener setup
  opens for a new listener. An install is not new when Owner already has a main link, the library has songs, or a backup
  has run (the listener setup's `has_history` rule). The owner's server is not new, so it never opens there by itself.
- The update popup and other first-open popups wait while the guide is open.

### What each step does

The page is a short list. Each step shows a check that runs by itself (green tick, amber "not yet", or grey "skipped"),
one plain sentence on why it matters, and one button that either does the step right there or opens the screen that
already does it. Nothing new is built where a screen exists; the guide links to it and reads its result.

1. **This is me.** Uses the Navidrome account the admin is signed in with: links it to Owner and asks for the password once
   to save the scripts' login (checked against Navidrome first, saved like `set-nd-login.py` does, never put on a command
   line). Done when Owner is linked and the scripts' login answers. An "Advanced: separate service account" link keeps the
   `--service` choice. This also ends snag 1.
2. **Music folder.** Shows the folder, its free space, and whether Navidrome sees it. Done when the folder exists, is
   writable, is above the storage guard's warn level, and (after step 4) Navidrome's song count is above zero. A mismatch
   links Server config (pipx) or names the `.env` line (Docker); the guide never moves files.
3. **Your first playlist.** The same "Change link" box as Listeners > People, inline, with the cookies note for private
   playlists. Done when the link is saved.
   21 Dec 2026 (onboarding testing, owner: "a playlist is a playlist"): the form is on Get started itself, so adding the
   playlist no longer leaves the guide, and any of the owner's playlists completes the step. The first one goes into the
   slot library-sync reads, whichever button added it; later ones are read by sources.py, which now runs for the owner's
   own playlists with multi-user off too. A screen opened from the guide shows "Back to Get started" for an hour.
4. **First sync.** "Start it now" writes a one-job request that the scheduler picks up (the same pattern as
   `update-request.json`), then shows songs arriving. If the scheduler isn't running, the step says so and gives the one
   command for this install type (Docker or pipx). Done when the library has songs and Navidrome counts them.
5. **Backups.** Shows where backups go and warns when that is the same disk as the music; links Settings > Storage and
   backups. "Show the backup password" shows it once with a note to write it down, and "Run a backup now" starts one. Done
   when the folder is set, the admin has ticked "I've kept the password", and one backup finished. restic missing is
   shown with the install line for this computer.
6. **Phone alerts** (recommended). Topic box and "Send a test" from Settings > Alerts, plus a three-line phone guide.
   Done when a test was sent and the admin taps "I got it".
7. **MusicBrainz contact** (recommended). The e-mail box from Services & keys. Done when set.
8. **Your phone** (recommended). The address phones use (from Settings > Connections), the Navidrome login to use, and
   "turn on report plays". Done by itself when a phone app plays a song.

Below them, **Later, when you want**: reach it from outside home, AI extras (with the Light or Standard suggestion for this
computer), the laptop Worker, updates, inviting listeners, browser listens. Each is one line and a link, and never counts
toward "done".

### Red at the start

While setup isn't done, Overview and System > Health say "New install: some checks stay red until the first sync and
the first night" beside the checks that are expected to be red, and name the step that clears each one. A check that is
red for a reason the guide doesn't cover is shown as usual.

### Skip, dismiss, reopen, done

- Each recommended and optional step has "Skip". Required steps can't be skipped one by one.
- The whole guide has "I'll do this later": it closes and the Overview card stays. "Don't show this again" hides the
  card too; the page stays under Settings > Get started.
- **Done** = steps 1 to 4 green (backups are recommended, owner's pick on 15 Dec). Then the page says "You're set" with the later list, the card goes away, and the
  page stays reachable from Settings and the Admin footer.
- State is kept on the server in `admin-setup.json` in the home folder (not in the browser), so it is the same for
  every admin and every device. That file is added to `home.py`'s skip list and `.gitignore` so it is never shipped
  (snag 5). Checks are re-run each time the page opens, so a step that breaks later (backups stop) turns amber again;
  the guide doesn't nag about it, Health does.

### Reused from the listener setup

The listener setup (`sonoweb/onboarding.py`) gives the pattern: open only for someone new, never push an existing user
into it, any error counts as "not new", every step can be left, and "skip" writes nothing else. The admin guide follows
the same rules. It doesn't reuse the listener setup's screens, because those pick music and these check the server.

## Build order (after the owner's yes)

1. **45** (installed version), on its own small PR, tests first.
2. **46** (`update-check.json` out of the repo and out of new homes, keeping the server's copy), its own PR.
3. **44a** the setup state and checks: `admin_setup.py` with one pure check per step, the "new install" rule, and
   the panel `setup` (read only). Tests for every check.
4. **44b** step 1 "This is me" and step 4's scheduler request: the two actions that replace terminal commands.
5. **44c** the Get started page, the Overview card, the auto-open and the "red at the start" notes. Web design skill,
   browser check at 375 px and desktop, light and dark.
6. **44d** the small fixes from snag 6 and INSTALL.md / `sonomill setup`'s next steps pointing at Get started.
7. **[PC]** one real fresh install on a spare folder of the server or a second computer, with Docker, before the guide
   counts as done.

## Tests to add

- Checks: each step's check is false on a fresh home and true once its file or setting is in place (scripts' login file
  plus a stand-in Navidrome ping, Owner's link, library songs, backup log, ntfy topic, contact).
- New-install rule: a home with a main link, songs or a backup is "not new" and the guide never auto-opens; a read error
  counts as not new.
- State: skip, later, don't show again and done survive a restart; done needs steps 1 to 4; a required step can't be
  skipped; the file is never written into a served folder.
- "This is me": only a signed-in Navidrome admin can link Owner; a wrong password saves nothing; the password never
  appears in a log, a command line or an answer; linking an account that is already another listener is refused.
- First sync request: written only by an admin, one at a time, picked up and cleared by the scheduler; refused with a
  plain message when the scheduler isn't running.
- Installed version (45): a packaged home reports the real version, not 0.0.0; no update popup on a fresh install of the
  newest release.
- `update-check.json` (46): not copied into a new home; an existing home keeps its copy after an update.
- The page in a browser at 375 px and desktop, light and dark, and with the keyboard only.

## Open questions for the owner

- **Answered 15 Dec: recommended, with a clear same-disk warning.** Should step 5 (backups) be required, or recommended? It is required here because a home server without a backup is
  the one mistake that can't be undone later.
- **Answered 15 Dec: one shared state.** Should the auto-open happen for every admin who hasn't seen it, or only the first admin? Proposed: one shared state,
  so a second admin sees it only if setup still isn't done.
