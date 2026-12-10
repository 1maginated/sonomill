# Tempo tags Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Write Slowed / Sped Up / Nightcore into the Genre field from song titles, and let admins and listeners choose how many edits land in daily mixes.

**Architecture:** A title-driven nightly writer (`tempo_tags.py`) modelled on `activity_tags.py`; pure mix rules in `mixplan.py`, used by `daily-mixes.py`; settings edited in the Admin dashboard and the listener page.

**Tech Stack:** Python 3 stdlib + mutagen; dashboard vanilla JS pages.

**Spec:** `docs/superpowers/specs/2026-12-09-tempo-tags-design.md`

## Global Constraints

- Names: "Slowed", "Sped Up", "Nightcore". Legacy value "Slowed + Reverb" becomes "Slowed".
- Default: `"tempo_tags": {"enabled": true, "names": {...}, "mixes": "mixed", "fewer_share": 0.25, "own_mix": false}`.
- Dry run unless `--apply`; every change logged with its "before" Genre list; `--undo` restores.
- Only tempo values are touched; every other Genre value keeps its place.
- Raw colours only in token files; UI checked at 375 px and desktop, light and dark.

## Review Focus

- A title like "Slow Dancing in the Dark" must NOT be tagged (slow outside brackets is a real word).
- A hand-typed lower-case "slowed + reverb" value is still recognised and renamed.
- A song with two tempo words ("nightcore x slowed") gets one value (songid's order: nightcore, sped, slowed).
- Switch off: no file changes at all, and mixes behave as "mixed".
- A listener's pref "none" with a genre mix made only of slowed songs: the mix is skipped (under MIN_POOL), not filled with edits.

---

### Task 1: tempo_tags.py core (detect, plan, write, undo)
**Files:** Create `tempo_tags.py`, `tests/test_tempo_tags.py`.
**Produces:** `settings(cfg)->dict`, `family(title, artist)->str|None`, `target_genres(genres, fam_title, st)->list`, `run(apply, undo, as_json, log)`.
- [ ] Tests: detection cases (Review Focus 1-3, "slow + reverb" in brackets, "- Slower" suffix, math-bold letters), target_genres keeps order, legacy rename, title beats AI value, AI value kept when title silent, apply writes + logs, undo restores, disabled writes nothing.
- [ ] Implement; run `python -m unittest tests.test_tempo_tags`.
- [ ] Commit.

### Task 2: mix rules
**Files:** Modify `mixplan.py`, `daily-mixes.py`, `tests/test_mixplan.py`.
**Produces:** `tempo_mode(st, pref)->"mixed"|"fewer"|"none"`, `thin_pool(pool, tagged, mode, share, seed)->list`, plan() keys `tempo_mode`, `tempo_values`.
- [ ] Tests: none drops tagged, fewer keeps ≈share, mixed unchanged, deterministic by seed, Tempo Warp uses names, own mix added only when own_mix and mode != none.
- [ ] Wire into daily-mixes (genre, mood, wild card except tempo themes, radio); commit.

### Task 3: genre-tagger hand-over + schedule
**Files:** Modify `genre-tagger.py`, `schedule.default.json`, tests.
- [ ] tag_values drops tempo values when tempo tags are on; the file's own tempo value is kept on write. Nightly step `tempo-tags`; weekly `songid.py --tiers --new-only`.

### Task 4: Admin card + listener preference
**Files:** Modify `dashboard/panels/activity.py`, `dashboard/static/app/js/pages/activitytags.js`, `sonoweb/mydash.py`, `sonoweb/static/home.js`, tests.
- [ ] Actions `tempo_get`, `tempo_save`, `tempo_preview`; listener pref `tempo_in_mixes` ("default"|"mixed"|"fewer"|"none").
- [ ] Browser check 375 px + desktop, light + dark.

### Task 5: Docs + CHANGELOG + preview on the owner's server (read-only) + PR.
