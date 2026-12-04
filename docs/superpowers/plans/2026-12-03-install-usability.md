# Sonomill Install Usability Plan

> **For agentic workers:** Implementation steps are tracked here. Repository instructions prohibit tests unless requested; use static checks and isolated setup verification instead.

**Goal:** Remove the eight verified setup and configuration issues from the fresh-install audit.

**Architecture:** Keep the existing Python CLI, dashboard panel/action framework, and JSON configuration format. Add a guarded Admin editor for the server config, allow the existing listener source editor to update the owner’s primary playlist, and make the documented install path explain the sequence from Navidrome account creation through first sync.

**Tech Stack:** Python standard library, dashboard ES modules, PowerShell, Markdown.

**Spec:** The eight fresh-install usability findings collected during the 2026-12-03 audit.

## Global Constraints

- Preserve existing PR #26 changes; this branch is based on `codex/fix-reviewed-bugs`.
- Never touch the user's live Navidrome database, music files, or tags.
- Do not run the test suite; use static checks and a temporary home directory.
- Back up `dashboard/config.json` before dashboard writes, then write atomically.

## Review Focus

- Owner main/Gym playlist URLs remain editable through the existing confirmation flow.
- The config editor rejects invalid/non-object JSON and keeps the previous file intact.
- Config writes require the local dashboard or an authenticated Navidrome admin session.
- Fresh setup output stays quiet when `--quiet` is selected.
- Windows instructions work in built-in Windows PowerShell.

---

### Task 1: Fix seed config and setup CLI behavior

**Files:** `config.example.json`, `sonomill/cli.py`

- [x] Use an empty `stream_start_users` default.
- [x] Pass the `quiet`-aware logger into payload installation and first-run file creation.
- [x] Print actionable first-run instructions after a non-quiet initial setup.

### Task 2: Expose owner primary playlist and server configuration

**Files:** `dashboard/panels/listeners.py`, `dashboard/static/app/js/pages/listeners.js`, `dashboard/panels/server_config.py`, `dashboard/static/app/js/pages/serverconfig.js`, `dashboard/static/app/js/pages.js`, `dashboard/static/app/js/pages/settings.js`

- [x] Allow the existing confirmed `link` action to update owner main/Gym sources; render the edit control for those rows.
- [x] Add an Admin config editor with JSON object validation, a timestamped backup, and atomic replacement.
- [x] Document that config paths and options are editable there; keep credentials in the existing secret stores.

### Task 3: Make fresh-install instructions usable on Windows and pipx

**Files:** `INSTALL.md`, `docs/LAPTOP_HELPER.md`

- [x] Give Windows PowerShell and POSIX shell commands separately for cloning and copying `.env`.
- [x] Explain that Navidrome must scan the same library folder Sonomill writes to.
- [x] Guide users to set the owner login, start Sonomill, add the primary playlist in Admin, and run the first sync.
- [x] Consolidate laptop-helper file edits into one ordered checklist with exact files and firewall/token requirements.

### Task 4: Verify the resulting changes

**Files:** changed files above.

- [x] Run Python compilation and JavaScript syntax checks for changed files.
- [x] Run a fresh setup into a temporary home and check quiet/non-quiet output and generated defaults.
- [x] Run `git diff --check`; inspect status and diff.
- [x] Do not run tests or touch live services/data.
