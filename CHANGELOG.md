# Changelog

What changed in each Sonomill release, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and versions follow [Semantic Versioning](https://semver.org/). How to cut a release: [docs/RELEASING.md](docs/RELEASING.md).

Since 15 Dec 2026 a PR adds its line as a new file in [changelog.d/](changelog.d/README.md), not here, so open PRs stop
conflicting; the files are folded in when a release is prepared. Write it for installers, not for developers:
"Covers: AI-grown edges no longer show a white border", not "fix cover_ai.py pad bug".

## [Unreleased]

## [0.3.0] - 2026-12-15

Before you update: if you run Sonomill from a git checkout and `git pull` stops on `password-resets.json` or
`update-check.json`, follow "If git stops on `password-resets.json` or `update-check.json`" in
[docs/UPDATING.md](docs/UPDATING.md). `python updater.py` handles it by itself.

### Added

- Look: "Keep my look on my account" keeps a listener's theme, wallpaper and own pictures on the server, so they
  follow the account to another browser or phone. It is off until the listener switches it on. You can also pick a
  different picture for your phone, and the wallpaper's colours now tint the glass edges, the focus ring and the
  cards. Pictures are re-encoded with no location or camera details, and each account gets 4 MB (Admin tab, Listeners > Requests > My music).
- Worker: a small **Sonomill Worker** window in the Start menu of the Worker computer shows whether the server may send
  it jobs, pauses it for an hour or until you resume, and opens Settings > Worker. Re-run the installer with `-Server`
  to get it.
- Settings > Storage and backups: see where music, Sonomill's data and the backups live with the free space left, set
  the free space at which the storage guard warns, holds jobs and lets them run again, and choose what goes into the
  nightly backup and how many daily, weekly and monthly backups are kept. Every change asks first.
- Settings > Worker: "Free its memory" sets how many unused minutes pass before the Worker unloads Sonomill's
  ComfyUI and LM Studio models (15 by default, 0 for only when it pauses), without editing config.json.
- Listener page: "More like this" and "Less like this" on the mixes Sonomill makes for you. Your next mixes lean
  that way for a few weeks, then your listening takes over again. Tap the same button again to take it back.
- Listener page: tap a mix to see its songs, add any of them to your own playlists, or keep a copy of the whole mix
  as a playlist of your own that Sonomill's next run won't replace. Where Navidrome shares the page's address, an
  "Open in Navidrome" button opens the mix there.
- Settings > AI models: a light preset for computers with 8 GB of RAM or few cores. It uses one small model (Qwen3.5
  2B) for genre tagging, the playlist box and the Ask box, and turns cover AI off. The page reads your memory, cores
  and graphics card and suggests a preset; playlist answers are weaker on the light models, and switching back to
  Standard restores what you had. `python model_presets.py` does the same from a terminal.
- Settings > Connections: choose how people reach your server (this computer, home network, Tailscale, Tailscale
  Funnel or your own domain), follow that route's steps, and edit the public address, the Admin tab's reach and
  sign-in limits without editing files. "Check my connection" says whether your internet provider uses CGNAT, and
  "Test public address" checks that your link answers. The fast song path can now be switched off and pointed at your
  own host name and Caddy folder.
- Settings > Alerts: pick which problems reach your phone, one check at a time (warnings and problems, problems
  only, or off), how often a lasting problem is repeated, and a "Send a test" button. The page also walks you
  through setting up the free ntfy app. The "drive nearly full" message follows its own row there.
- Pair a Worker with a code: Settings > Worker shows a one-time code, and `worker/install.ps1 -Server <dashboard
  address>` asks for it, sets up the token, this computer's address and port, the firewall rule for the server only (when
  run as administrator) and ComfyUI when it is in its usual folder. Copying the token file by hand still works.
- Settings > Schedule: switch each timed job on or off and choose how often it runs (every few minutes or hours, daily,
  or on chosen days) and at what time, with its next run and usual time shown. Saves to `schedule.json` after a
  confirm; heavy jobs such as the nightly digest, AI covers and the backup can't be set within 20 minutes of each other.
- "Forgot password?" on the listener sign-in page. The listener asks for a reset, an admin gets an alert and approves
  it with one tap on Listeners > People, and the listener picks a new password on the same browser, within 24 hours.
  Nobody has to pass a password around. If they're signed in somewhere else, that device asks "Did you ask to reset
  your password?", and No cancels the request. Requests expire after 7 days. Admin accounts can't be reset this way.
  The `listener_dashboard.password_reset` setting turns it off.
- Songs found under "On this server" on the Find page (and in genre lists) have an "Add to" button: put the song in
  your liked songs, one of your own playlists, or a new playlist. It uses your own music server login. Lists Sonomill
  makes for you (Daily mixes, Discovery and the like) aren't offered, because their next run would replace them.

- Updates install from the dashboard: Admin > Settings > Updates has Install, and can install updates by themselves in a
  maintenance window you pick (patch updates on Stable, minor ones too if you allow them, test versions on Beta). A
  separate updater does the work every 15 minutes: it backs up first, checks that the dashboard and listener page come
  back, goes back to the old version by itself if they don't, and messages you either way. Set it up once with
  `contrib/windows/Register-UpdaterTask.ps1` (Windows) or a cron line ([docs/UPDATING.md](docs/UPDATING.md)).
- Sonomill now tells you when a newer version is out: once a week it checks GitHub's release list, then shows a row on
  System > Health, a one-time popup in the dashboard and, if you set up ntfy or an alert webhook, one message per
  version. The new Admin > Settings > Updates page shows your version, checks on demand, switches the check off and picks
  the Stable or Beta channel (Beta also lists test versions, for beta testers).
- Slowed, Sped Up and Nightcore songs now also get a measured tier in the Genre field, such as "Slowed (Heavy)",
  from how much they are really slowed or sped up, not from what the uploader wrote. Songs not measured yet keep only
  "Slowed". An Admin checkbox turns it off.
- Many more slowed and sped-up songs get a measured tier: when the original isn't in your library, the weekly job
  measures the song against the original's 30-second preview clip from Deezer or iTunes, then deletes the clip.
- Each slowed, sped-up or nightcore song is now linked to its original when the original is in your library. Daily
  mixes, Radio and recommendations hold one version of a song instead of stacking the original and its slowed
  copies, and starring a slowed version also counts as liking the original. `python songid.py --links` lists
  the links.
- Slowed, sped-up and nightcore copies uploaded by a channel that only posts such versions (a "slowed + reverb"
  channel, say) now link to their original too, when exactly one original in your library has the same title.
- A new "Get started" panel checks the first-run steps an admin needs (link your account, music folder, first playlist, first sync) and the recommended ones (backups on another disk, alerts, contact email, phone). For now it shows on the Workbench; its own page comes next.
- The dashboard can now do the two first-run steps that needed a terminal: link the Navidrome admin who is signed in to Owner and save the login Sonomill's own jobs use (what `set-nd-login.py` does), and start the first library sync right away instead of waiting up to 8 minutes. The Get started page will use both; an admin who links their login no longer has to sign out and back in to become a listener.
- Settings > Get started: the admin's first-run guide. It checks the four needed steps (your account, the music folder, your first playlist, the first sync) and four recommended ones (backups, phone alerts, MusicBrainz contact, your phone), signs your account in and starts the first sync right there, and opens the screen for everything else. It opens by itself on a new install, a card on Home shows what's left until setup is done, and the update popup waits while the guide is open.
- Home and System > Health say which checks are expected to stay red on a new install until the first sync and the first night's backup.
- Support: the repository, README and website now have a GitHub Sponsors link for anyone who wants to thank the author.

### Changed

- Daily mixes: the songs Sonomill rates best for you now keep the same mix of genres you play over time, instead of
  one genre you played a lot lately taking the whole top of the list. Nothing is dropped; a song may just move a little
  further down. `python brain.py --calibration-preview` shows the change on your library without saving anything, and
  `BRAIN_CALIBRATE=0` turns it off.
- For contributors: each pull request now adds its changelog line as its own file in `changelog.d/` instead of editing
  `CHANGELOG.md`, so open pull requests no longer conflict with each other when one merges. `python tools/changelog.py`
  shows the result, and the release step folds the files in.

- Backups, health alerts, the morning check and the run log moved into the sonomill package (`sonomill/ops/`), the
  first step of the package move. Their old names still work in the scheduler, in your own `schedule.json` and with
  `sonomill script backup.py ...`. Running from a copy of the repository, use `python -m sonomill.ops.backup ...`.

### Fixed

- Dashboard panels stay readable with liquid glass turned up. At the top of the slider the panels lost almost all their
  backing and blur, so text sat straight on the wallpaper; the glass still gets clearer as you raise it, but keeps
  enough tint and blur to read.
- Curated playlists are made again when your playlist limit only has room for one or two of them. Before, the nightly
  run needed three and gave up with "only 1 lists qualified"; when too few qualify, the message now says what your limit
  is and where to raise it. "Locked in" and "After dark" are no longer skipped when a song is in the sound index but no
  longer in the library.
- Updates from Settings > Updates no longer stop with "files tracked by git were edited here" after the Worker has
  loaded a model. The file that remembers loaded models (`worker-loaded.json`) is no longer part of the download.
- Windows servers that use scheduled tasks can add the nightly backup with `contrib\windows\Register-BackupTask.ps1`.
- A new Docker or pipx install no longer says it is version 0.0.0, so the dashboard stops telling a brand-new install
  that an update is out.
- `password-resets.json` (forgot-password requests) is no longer tracked by git, so a server with pending requests no longer blocks `git pull` or the updater. The updater keeps the live file through an update and a rollback; for a manual update across this change, see "If git stops on `password-resets.json`" in docs/UPDATING.md.
- `update-check.json` (the weekly update check's answer) is no longer tracked by git either, so the weekly check no longer blocks `git pull` or the updater. The updater keeps the live file through an update and a rollback.
- Windows servers that use scheduled tasks now tag Slowed, Sped Up and Nightcore songs, and your activity tags, each
  night. `run-digest.ps1` never ran these two steps, so the library kept the old AI genre guesses. Nothing is written
  until you write once by hand (`python tempo_tags.py --apply`, then `python activity_tags.py --apply`); until then
  each night only refreshes the preview in Library > Activity tags.
- Windows servers can add the weekly speed measuring that gives slowed songs their tier ("Slowed (Heavy)") with
  `contrib\windows\Register-TempoTiersTask.ps1` (Wednesdays at 4:10 AM).
- A new install's first look is calmer. The starter `users.json` no longer has a switched-off "Friend" listener, Server health's third ring shows the disk your music is on (it said "D: drive" and stayed empty off Windows), and before Navidrome has started, panels say it hasn't made its database yet instead of "SQLite backup failed ... refusing an unsafe sidecar copy". Existing `users.json` files are not touched.
- The dashboard reads what is left of a request body before it answers, so a refused request gets its 403 on Windows instead of "connection aborted" (fixes an occasional failure of the Ask box test on the Windows CI runner).
- On the listener page, a mix's songs and the "Add to" picker now close when you click or tap the dimmed space around them, as well as with Esc or Close.

### Removed

- The dashboard's Git sync card (Commit now, Pull now) and the Project > Git tab are gone. They ran the owner's
  own git scripts and were never part of Sonomill. The Sonomill Worker no longer runs git pulls, so drop
  `-GitPullScript` from any saved install command; `LAPTOP_GIT_AGENT_PORT` is no longer read.
- The dashboard's Photos page and its Immich panel. They watched the original server's own photo app and were never part
  of Sonomill. The dashboard also stops checking port 2283 every minute. To keep watching Immich in System > Health, add
  it to `health_services` in `config.json` (the example in `config.example.json` shows how).
- The classic dashboard page (`/legacy`) is gone; the dashboard at `/` does everything it did. Its links in the
  menus and in Settings are gone too, and a page that fails to load now offers Home instead.
- The Home page's To do tab and the "Your move" list on Today are gone. They showed the owner's own development
  backlog, which no other install has. Old `#/todo` links open Home.
- Project > Map and the owner's own leftovers: the project overview (`project_state.py`), the Immich restart in
  `boot-check.ps1`, the classic page's `POST /api/laptop` and `/api/brain/*` routes (the panels' own buttons do the same),
  and the Project Watch, C to E Sync and Doc Maintenance jobs in System > Jobs and the morning check.
- The MyAnimeList anime and manga imports in the nightly digest, the small taste bonus they gave anime openings and
  endings, the "Anime themes for you" brain list, and the Google Takeout fallback in Discovery. They read the original
  server's own files and were never set up on another install, so fresh installs no longer log a failed anime step
  every night. Listener settings no longer show the Anime and YouTube Takeout switches. Opt-in taste connectors may
  come back later (roadmap item 42).
- The Google Drive for Desktop upload check and the Tavily API key setting are gone. Both served only the original
  server or a finished experiment; built-in backups have their own alerts.

## [0.2.0] - 2026-12-11

Lyrics for songs that have none, Slowed, Sped Up and Nightcore tags, a fast Cover review page, listener passwords,
your own activity tags, and a round of fixes that make a brand-new Docker or Linux install start cleanly.

**Already running Sonomill:** update as usual (`git pull && docker compose up -d --build`, or
`pipx upgrade sonomill && sonomill upgrade`). No setting has to change. The new AI lyrics and lyrics timing stay off
until you switch them on. Slowed, Sped Up and Nightcore tags are written each night from song titles; preview them or
turn them off under Library > Activity tags. An install that already uses the Gym tag keeps it as it was
(see [docs/ACTIVITY-TAGS.md](docs/ACTIVITY-TAGS.md)), and an install that already has a FULL PLAYLIST V2 folder keeps
that name.

### Added
- Listener page: cards show grey placeholder bars while they load, and deleting a box playlist now shows an
  Undo button on the message for six seconds instead of asking you to tap twice.
- Lyrics for songs that have none: switch on Settings > Lyrics and each night Sonomill writes the words from the singing
  itself (Qwen3-ASR, Whisper as fallback). AI lyrics are clearly marked, never replace real lyrics, are swapped out when
  real ones turn up, and can be removed per song. Once you edit one, it counts as yours.
- Lyrics in recommendations: an optional signal that finds songs whose words are about similar things. Ships at a share
  of 0; `python lyrics-eval.py` shows whether it helps on your own listening before you raise it.
- Slowed, sped-up and nightcore uploads get a Slowed, Sped Up or Nightcore tag in the Genre field, so every player can
  show and filter them. The song title decides, every night; the AI genre tagger no longer guesses these, its old
  "Slowed + Reverb" values become "Slowed", and its guesses that the title does not back up are removed. Admins turn it on or off, rename the tags, preview the changes and put the
  old values back under Library > Activity tags. Daily mixes take a server default for these songs (mixed in, fewer,
  or none) that each listener can change on their Home page, and an optional "Daily - Slowed" mix.
- Library > Cover review: go through hundreds of AI covers fast. Each cover shows the original thumbnail next to the AI
  result, with a split slider to compare them up close. See which songs are still waiting to be painted and which
  failed, filter by kind and flag, use or skip many covers at once, and undo any decision (a written cover gets the old
  one back from the backup). Keyboard: J/K to move, A to use, X to skip, F to flag, Z to undo, ? for the rest.
- Listeners can change their own password under You > Password, with their current password. It changes their
  Navidrome login (so their music apps need the new one too) and signs them out of the listener page on other devices.
  Wrong current passwords are limited (5 per 10 minutes by default). Admins can switch it off or change the limits in
  Listeners > Requests > My music.
- "Run checks" on the Cover review page looks for visible seams and new text in AI covers, then asks your vision model
  about the flagged ones. A model's verdict only counts as a problem when the check agrees, otherwise it says "unsure".
- The README opens with a short animation of what Sonomill does, and [docs/FAQ.md](docs/FAQ.md) answers the questions
  people ask most: legality, AI help, hardware, telemetry, other tools, Raspberry Pi.
- Optional lyrics timing (`"extras": {"lyrics_align": true}`, off by default): a nightly step moves each song's synced
  lyrics to where the singing starts in your own file, using stable-ts on the CPU. Originals are kept and `--undo` restores them.
- Library > Activity tags in the Admin tab: make tags like Gym, Study or Run, point each one at a Navidrome playlist or
  about ten songs that fit, and the nightly run finds songs that sound alike and writes the tag into the Genre field.
  Each tag shows how much of the library it covers and stays under a limit (25% by default). Preview shows what would
  change before anything is written.
- `skew-report.py`: shows how much your plays, the brain, each daily mix, Radio and (with `--box`) the playlist box
  lean toward any genre compared with your library.

### Changed
- The optional Windows scheduled-task scripts (`Register-*.ps1`) and their guide moved to `contrib/windows/`, marked as
  legacy. The built-in scheduler is the supported way to run Sonomill. Developer-only scripts in `tools/` are no longer
  copied into installs.
- Your own dashboard panels can live in `local/panels/` next to the app. Git ignores that folder, the dashboard loads it
  like its own panels, and an admin on the listener page never sees them. The owner's old cover experiments, model
  bench and design lab left the public dashboard this way.
- A new install's main playlist is called "Main Playlist" instead of "FULL PLAYLIST V2". Set your own name with
  `config.json` "main_playlist"; an install that already has a FULL PLAYLIST V2 folder keeps that name.
- New YouTube downloads get proper Artist and Title tags: "Kordhell - Murder In My Mind (Official Music Video)" from a
  re-upload channel becomes Artist "Kordhell", Title "Murder In My Mind". The full video title and channel are kept in
  the file. `config.json` "clean_tags": false keeps the old raw tags; `python tagclean.py <files>` cleans older songs.
- Sign-ins on the listener page survive a restart or a container update; you are no longer signed out each time.
- On Linux and macOS the pipx home folder is `~/sonomill-home`, so it no longer collides with a `git clone` of
  Sonomill. Existing `~/sonomill` installs stay where they are, and `sonomill setup` refuses to write into a git clone.
- A fresh install's Health page no longer reports "LM Studio port 1234 closed" while every AI extra is off. It warns
  once an extra is switched on or models are named in "local_models".
- Clearer wording for new users: the Home tab and Sources list say "main playlist sync" instead of naming a Windows
  script, changing a playlist link explains the short-read check in plain words, and the Admin tab's Access page no
  longer says "whole tailnet trusted" when Tailscale isn't set up.
- The website is easier to find: a clearer page title and description, a Questions section (what it is, cost, apps,
  hardware, install, sharing, legality), fuller structured data for search engines, and an llms.txt for AI assistants.
- INSTALL.md and the website now have a hardware table: what CPU, RAM and graphics card each setup needs (core only,
  AI on the CPU, AI covers on a graphics card, a second computer with Sonomill Worker), with speeds measured on real
  machines and about 8 GB of disk per 1,000 songs.
- Daily mixes no longer ship with one person's taste. A new install gets a "Daily - <genre>" mix for each listener's
  own top genres instead of fixed Phonk, Brazilian Funk and Gym mixes, and the Wild Card themes name no genre on
  purpose. Admins can still set a fixed list in `config.json` ("mixes").
- Gym is now one of your own activity tags (`config.json` "activity_tags"), not built in. A tag can get its own daily
  mix and is kept out of the calm mixes. See [docs/ACTIVITY-TAGS.md](docs/ACTIVITY-TAGS.md).
- Daily - Radio keeps each genre close to its share of your last 90 days of listening, so a few days of one genre no
  longer fill the whole list. `RADIO_CALIBRATE=0` turns this off.
- A new install's Health page says "no browser listen yet" and "no song start seen yet" instead of "never ago", and
  `set-nd-login.py` says it saved your Navidrome user id in users.json instead of asking you to do it.
- The playlist box's hidden instructions no longer use a phonk example, which small models copied into unrelated
  requests.

### Fixed
- The admin's "Slowed and sped-up versions" card counts every spelling of a tag. A song still tagged
  "Slowed + Reverb" showed as untagged, so the card read Slowed 0 while hundreds of songs carried an older spelling.
  The card also says the strip is what is tagged now, shows what a preview would leave after writing, and says
  "not written yet" instead of "not run yet" when only a preview has run.
- A brand-new Docker install on Linux starts. Docker Engine created the missing `sonomill-home`, music and backup
  folders as root, so the Sonomill containers restarted in a loop with a message about an "older Sonomill". A new
  one-time step hands new, empty folders to `PUID:PGID` first; folders that already hold files are left alone.
- The scheduler no longer turns "unhealthy" when its clock jumps or the CPU is busy: its once-a-minute heartbeat now
  runs late instead of being skipped, and its status file can no longer be left half-written by two updates at once
  (which made the Scheduled tasks panel say the scheduler was not running).
- On Docker, the Admin tab no longer says "Now Playing poll is not running" while it runs in the scheduler container.
- Synced lyrics now arrive on Docker and Linux installs too. The lyrics step was a Windows-only script that was never
  published, so every new install skipped it.
- Four more scheduled steps that were missing from new installs now run: artist names for new songs (once an admin signs
  off a sample), skip counting from Navidrome's log (only where Navidrome runs in Docker on the same machine), volume
  levelling (ReplayGain, with a re-download of songs whose audio is silent or broken) and, weekly, measuring how much
  slowed and sped-up versions really changed speed.
- Synced lyrics run on time more often: of all LRCLIB results, the one closest to the song's length is used (within
  2 s instead of 5), and covers, remixes and slowed or sped-up versions no longer get the original song's timing.
- Your own `artist-write-tiers.txt` is no longer in the way of updates: the shipped safe default is now
  `artist-write-tiers.default.txt`, and a copy of your own always wins.
- The dashboard no longer waits on the retired v2 laptop agent's port before asking the Sonomill Worker, so the laptop
  power panel and Git sync answer faster.

### Security
- Fixes from GitHub's code scanning: the admin dashboard's Open in Explorer button can no longer be given extra
  Explorer switches by a file name; alert webhooks only use the Discord or Slack format for the real Discord and Slack
  sites; every file path built from a request is checked against its folder in one place; and no response header can
  carry a line break from a request.

## [0.1.0] - 2026-12-08

The first release. Sonomill turns your YouTube playlists (and SoundCloud and Bandcamp links) into a tagged music library
that Navidrome serves to any Subsonic app on your phone. This version collects everything built since the repository went
public on 1 Dec 2026.

**New install:** follow [INSTALL.md](INSTALL.md). Docker is the easy path on Windows, Linux and a NAS; pipx works where
Docker is not wanted. A CPU is enough. **Already running `main`:** nothing to change; update as usual
(`git pull && docker compose up -d --build`, or `pipx upgrade sonomill && sonomill upgrade`). On Linux, a Docker install
made before 4 Dec 2026 needs one `chown` first (see "Upgrading" in INSTALL.md).

### Added
- Install with Docker Compose or pipx. Sonomill's own scheduler runs every job, so no Windows scheduled tasks are
  needed (#1, #2).
- YouTube playlist sync into a tagged library with lyrics and covers. Songs you remove from a playlist leave the
  library (#2).
- SoundCloud and Bandcamp links. New songs wait in a quarantine folder until you promote them, or a nightly run
  promotes confident matches for you (#2).
- Several listeners, each with their own Navidrome account, library, playlists and daily mixes.
- Taste layer: weighs this week's listening against months of it, so a one-day binge gets its own "New in your rotation"
  mix without taking over your Daily Mixes (#2).
- Listener page (port 4541) with Navidrome logins: onboarding, song search, song requests that admins approve, and a
  Home tab with your own stats and mixes (#2, #21). Redesigned as "Front room" (#70).
- Admin tab on the listener page for Navidrome admins, with a "Today" overview of plays, jobs, backups and listeners
  (#2, #70). Public installs have no other dashboard to expose.
- Read-only Ask box in the Admin tab (#55, #58).
- Browser listening: Web Scrobbler can send YouTube and YouTube Music plays to Sonomill, so they count in your history
  and taste (#21).
- Library > Talk fills up each night, keeping podcasts and talk out of music mixes (#3).
- Playlist box (off by default): describe a playlist in words and get one built from your own library, using
  AudioMuse-AI as a separate service (#31).
- Covers: settings for turning video thumbnails into square covers, with smart crop, optional AI-grown edges, a text
  check for lyric cards, and a cover audit page to flag bad ones (#6, #7, #10, #12, #15, #23).
- Admin > Settings > Services & keys: each install uses its own API keys and contact email, and nothing is preset (#5).
- Nightly encrypted backups with restic, phone alerts and an outside check-in when something breaks (#13).
- Sonomill Worker (optional): a second Windows computer can run the AI jobs, with rules, pause, active hours and a
  Settings > Worker screen. Jobs fall back to the server when it is away (#25, #53, #54, #57, #61, #63, #66).
- Website at https://1maginated.github.io/sonomill/, a design system with the orbit-note logo, and community files: code
  of conduct, issue forms, PR template and security policy (#9, #56, #59, #60, #64, #67, #68).

### Changed
- Gym labels are opt-in and set per install (#24).
- Default local AI models updated after a model audit (#52).

### Fixed
- 20 fresh-install and setup problems (#27, #29), config files that two jobs could write at once (#28), and 13 audit
  findings in those changes (#30).
- Docker installs no longer report "Music is down": the health check now looks for Navidrome and the AI server where
  this install runs them (#71).
- A fresh install no longer opens on alerts for services it never set up, such as Immich, Caddy or a Worker. To watch an
  extra service, add it to `health_services` in config.json (#71).
- Listener page: the current tab's label stays readable under the mouse and after a tap on a phone (#71).
- Listener page: an admin who is not a listener no longer waits forever on the You tab (#71).
- Admin tab: Today no longer points to the hidden To do list (#71).
- System > Jobs shows the built-in scheduler's status instead of hanging on "Reading Task Scheduler" (#71).
- Sonomill Worker: "pause for fullscreen apps and games" now works (#71).
- Clearer health messages when Navidrome has no backup yet, and the system disk is named "/" outside Windows (#71).
- Worker setup guide: the example uses the default agent port, 8189 (#71).

### Security
- Fixes ten findings from the 7 Dec security audit, including old backup files that the listener page could serve
  (#35).
