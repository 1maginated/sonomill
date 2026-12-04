# Sonomill Audit Regression Fixes Implementation Plan

> **For agentic workers:** Execute this plan natively in this session, task by task, with targeted regression tests before implementation.

**Goal:** Prevent the four reported audit issues: stale whole-file configuration overwrites, cover flags orphaned by case-only renames, misleading laptop connection status, and loss of unsaved configuration edits on reload.

**Architecture:** Use one cross-process and in-process lock for every writer of `dashboard/config.json`; have the server config editor compare a revision captured at load time while holding that lock. Migrate a legacy cover flag by a case-folded relative path only when the match is unique. Give the two user-facing status/editor flows their missing error handling.

**Tech Stack:** Python standard library, existing `unittest` suite, dashboard ES modules.

**Spec:** The four approved audit findings in this Codex task.

## Global Constraints

- Keep configuration writes atomic and preserve the existing timestamped backups.
- Never silently replace config changed since the editor loaded it.
- Only use case-insensitive flag migration when a single current path matches.
- Do not access the live Navidrome library or database during tests.

## Review Focus

- Two config writers in separate processes must serialize on the same config file.
- A stale editor request must fail without modifying config or making a backup.
- Case-folded matching must not merge flags when paths collide on a case-sensitive filesystem.
- A missing laptop agent response must not be rendered as an HTTP status.
- Reloading dirty JSON must require an explicit discard confirmation.

---

### Task 1: Protect config edits from concurrent and stale writes

**Files:** Create `config_lock.py`; modify `dashboard/panels/server_config.py`, `dashboard/panels/keys.py`, `dashboard/panels/playlistbox.py`, `cover_settings.py`, and `sonoweb/settings.py`; add `tests/test_config_lock.py` and server config regression coverage.

- [x] Add a process-level serialization test for the shared config lock.
- [x] Add server config tests for stale revision rejection and successful save with a current revision.
- [x] Implement the shared lock and wrap all config read/modify/replace sequences.
- [x] Verify the stale-save test leaves current config intact and preserves backups only for successful writes.

### Task 2: Preserve cover flags through case-only path changes

**Files:** Modify `dashboard/cover_audit.py`; add `tests/test_cover_audit.py`.

- [x] Cover exact path migration, unique case-folded fallback, and ambiguous case-folded matches.
- [x] Use the fallback only for a unique match; retain existing behavior for ambiguous paths.
- [x] Run the targeted cover-audit tests.

### Task 3: Correct laptop connection status and protect unsaved editor changes

**Files:** Modify `dashboard/panels/laptop_power.py` and `dashboard/static/app/js/pages/serverconfig.js`.

- [x] Test that a `None` HTTP code produces an unreachable-agent message.
- [x] Require confirmation before Reload replaces dirty editor text; keep clean reload behavior unchanged.
- [x] Run targeted Python tests and inspect the dashboard module diff for the reload flow.

### Task 4: Verify the branch and prepare the PR

- [x] Run the targeted tests and the full Python suite requested by the user.
- [x] Run syntax/static checks and inspect the final diff and worktree status.
- [x] Push the `codex/sonomill-audit-fixes` branch and open a PR to `main` describing changes and verification.
