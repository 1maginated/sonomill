# Setup, settings and updates (14 Dec 2026)

The owner asked on 14 Dec for most things to be configurable (storage paths, limits, backups, which notifications
arrive, the phone's ntfy setup, the laptop Worker), five direct questions about that, and an auto-updater with a
beta option. This note answers the five questions from what `main` does today, with an honest view on each, and sets out
the update channels. The roadmap items are in [../ROADMAP.md](../ROADMAP.md), Phase 5, themes B, C, F and G.

A rule that runs through all of it: a setting earns a screen when a normal user would change it. Settings that only a
developer would touch stay in files, because every extra switch is one more thing to explain and test.

## The five questions

### 1. How does a new user set up the laptop Worker and get it started?

Today: five hand steps in [../WORKER-SETUP.md](../WORKER-SETUP.md). Run `create-token.py` on the server, copy the
token to the laptop, run `install.ps1` with the bind address, add a firewall rule, then set `laptop_ip` and the laptop
block of `covers-gate.json` on the server. ComfyUI also needs its start command written into `services.json` by hand.

Honest view: that is fine for the owner and too much for anyone else. Copying a secret between machines is also where
people make mistakes. **Item 37:** the server shows a short pairing code, the installer asks for it, adds the firewall
rule itself, and the server finds the Worker on the home network; ComfyUI is found in its usual install folders or
left off with a clear note. The token still exists, it just never has to be copied by hand.

### 2. Should the laptop Worker have a small interface for more control?

Partly. A small window or tray icon on the laptop that shows what it is doing, pauses or resumes, and opens Settings is
useful, because the laptop owner is the one who notices it is slow (item 41e, Could). The controls themselves
(profiles, active hours, resource limits, idle unload) should stay in Settings > Worker on the server: one place to
change them, one place to test, and they already exist there. A second full settings screen on the laptop would drift
out of step with the server.

### 3. Do users have enough control over how Sonomill is reached from the internet?

The control exists, but only in files. [../EXPOSURE.md](../EXPOSURE.md) covers home network only, Tailscale and a
domain with a reverse proxy, set through the bind address, ports, base path and trusted proxies in the environment and
config. Nothing in the app shows which of these is in effect.

Honest view: Sonomill should not open router ports or set up a domain by itself. Getting that wrong exposes a music
server and its accounts to the whole internet, and the safe choice depends on the user's router and network. **Item
41d:** a read-only page that says how the server is reachable right now, warns when it looks open to the internet
without HTTPS, and links the guide for each way of changing it.

### 4. Can nightly job times be changed to daily or any time?

Yes, but only by editing `schedule.json`: every job can be switched off, and its trigger can be daily, weekly, every
few hours or a cron line. The scheduler already reads it. What is missing is a screen. **Item 41a:** Settings >
Schedule lists every job with its time, how often it runs, an on/off switch and the next run, and refuses times that
would stack heavy jobs on top of each other.

### 5. Do we offer smaller models for lower-spec PCs?

Partly. The core (sync, tags, lyrics, recommendations) runs on CPU with no AI model at all. The quick model is a 4 B
model (`qwen/qwen3.5-4b`), the big model is empty by default, and every role can be changed in config. There is no
preset for weaker machines and no suggestion at setup. **Item 38:** a "light" preset (a 1 to 2 B chat model for the
playlist box, the tagger on CPU, AI covers off) and a suggestion at setup based on the machine's memory and graphics
card, using the numbers in `INSTALL.md#hardware`. Smaller models give weaker playlist answers; the setup screen should
say that plainly.

## Notifications (item 39)

Alerts now say "Fixed" when a check clears and stop repeating when only a number in the text changes (item 34, PR
#144). The next step is a choice per check: on or off, and from which level, in Settings, plus a "send a test" button
for the ntfy topic and a short phone guide (install ntfy, subscribe to the topic). The separate check of the owner's
week of ntfy alerts on the server feeds which checks are off by default.

## Updates with Stable and Beta channels (items 29 and 30)

Approved on 13 Dec: tagged releases, a backup first, a health check and automatic rollback, done by a separate updater,
never the web app. The owner added on 14 Dec a popup when an update is ready and a beta option for people who want every
change.

- **Stable** follows tagged releases, patch updates only unless the admin allows minor ones. This is the default.
- **Beta** follows pre-releases. Every merge to `main` that passes CI gets a pre-release tag and image, so a beta tester
  gets each change within a day. It is not a live sync of `main`: a tagged build is something the updater can check,
  back up before and roll back to.
- Both channels take a backup first, install in a maintenance window the admin picks, run the health check, roll back
  by themselves if it fails, and send an ntfy message either way. Beta keeps all of these.
- The dashboard shows a popup (and a row in Admin) when an update is ready, with the release notes and "Install now" or
  "Wait for the window". Item 29 builds the check and the popup; item 30 builds the installs.
- The owner's server moves from `main` to a channel once item 30 ships; until then it is updated with
  [../UPDATING.md](../UPDATING.md).

Risk: a beta build can be broken in a way the health check misses (a page that loads but does the wrong thing). That is
why Beta is off by default, the setting says so, and switching back to Stable installs the last stable release.

### As built (14 Dec 2026)

- `updatecheck.py` (item 29) asks GitHub weekly and keeps the channel's newest releases; `allowed()` holds the rules:
  never a new major version from the dashboard, Beta versions only on Beta, minor updates by themselves only with
  "Also minor updates" on Stable.
- `updater.py` (item 30) is the separate updater. The dashboard only writes `update-request.json`; the updater's
  scheduled `tick` (every 15 minutes) installs it, or the newest allowed release inside the window when "Install
  updates by themselves" is on. Health is "whatever answered before answers again within 3 minutes", so a server
  without the listener page isn't failed for it.
- A version that rolled back is not tried again by itself. Install now still offers it.
- Not built yet: automatic pre-releases from `main` for Beta (needs a workflow change and the owner's yes), and
  switching Beta back to Stable by itself (a downgrade can meet a Navidrome database that has moved on).

