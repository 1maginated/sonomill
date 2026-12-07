# Sonomill Worker: rules in config and fallback routing (W3 + W5) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One `worker` block in config decides when the second machine (the Worker: a laptop or an always-on desktop) may take a heavy job, and where the job goes when it may not: the server, then a cloud model, or wait.

**Architecture:** `worker_settings.py` reads, cleans and saves the `worker` block (same pattern as `cover_settings.py`) and owns pause/resume. `worker_rules.py` is pure: Worker stats in, list of failed rules out, plus `route()` that turns "the Worker is not free" into an ordered list of targets. `laptop_llm.py` keeps its role (switch, agent call, LM Studio start/stop) but takes its limits and checks from those two modules. The prompt box (`dashboard/agentcore.py`) uses `route()` instead of refusing with 409 when the Worker is busy.

**Tech Stack:** Python 3.11 standard library only; `unittest`.

**Spec:** Worker plan W1-W6 (`/mnt/project-files/roadmap/sonomill-worker-plan-2026-12-07.md`, summarised in `docs/ROADMAP.md` items 6 and 7) and the owner's decision of 7 Dec 2026: "easily configurable; when the laptop is busy the server picks the job up, then a cloud model". This PR covers W3 (rules in config) and W5 (routing and fallback). W1 (fold the old v2 agent in), W2 (rename `laptop-helper/` to `worker/`), W4 (Admin > Settings > Worker screen) and W6 (installer profile question) follow as their own PRs.

## Global Constraints

- Standard library only; CPU-only installs must work; nothing new downloads.
- Defaults equal today's hard-coded values, so an install with no `worker` block behaves exactly as before (except routing, below).
- Precedence for every limit: `worker` block in `dashboard/config.json` > `covers-gate.json` `laptop_llm` > built-in default.
- The dashboard laptop switch (`laptop_switch.py`) stays the master off switch. OFF = no connection to the Worker, as today.
- Pause and active hours are checked on the server **before** any connection to the Worker is made.
- Pause and "outside active hours" end a running Worker job at the next guard (same as switch OFF).
- Cloud fallback runs only when a cloud key is set (FreeLLMAPI key in Services & keys); otherwise it is skipped with a note.
- Config backups: `dashboard/config.json.bak-worker-<time>`, never inside a served folder.
- Every routing decision is written to the job's notes in plain words ("the laptop is busy (GPU busy 64%), so the server ran it").

## Settings (the `worker` block)

| key | default (laptop profile) | desktop profile default | meaning |
|---|---|---|---|
| `profile` | `laptop` | `desktop` | picks the defaults below |
| `require_ac` | true | false | battery = never |
| `block_fullscreen` | true | true | game or presentation blocks |
| `cpu_max_pct` | 50 | 70 | start rule |
| `gpu_util_max_pct` | 30 | 50 | start rule |
| `ram_free_min_gb` | 12.0 | 8.0 | start rule |
| `vram_free_min_gb` | 3.0 | 3.0 | start rule |
| `gpu_temp_max_c` | 80 | 83 | start rule |
| `running_ram_free_min_gb` | 1.5 | 1.5 | while running |
| `running_gpu_temp_max_c` | 86 | 88 | while running |
| `blocked_programs` | [] | [] | added to `covers-gate.json` `laptop.blocked_processes` |
| `active_hours` | "" (any time) | "" | e.g. `"22:00-07:00"`; crosses midnight |
| `fallback` | `["server", "cloud"]` | same | order tried when the Worker is not free; `[]` = wait |
| `wait_sec` | 0 | 0 | how long a job waits for the Worker before the fallback (or before giving up when `fallback` is `[]`) |
| `server_task` | `private` | same | prompt-box task used for the server fallback |
| `cloud_task` | `quick` | same | prompt-box task used for the cloud fallback |
| `paused_until` | "" | "" | ISO time, or `"forever"`; set by pause/resume |

## Review Focus

- A broken or hand-edited `worker` block (strings for numbers, unknown keys, `fallback: "cloud"`) must not crash the dashboard: `clean()` replaces bad values with defaults. Test: `test_clean_repairs_bad_values`.
- Active hours that cross midnight (`22:00-07:00`) at 23:30 and 06:59 are inside, 12:00 is outside. Test: `test_active_hours_cross_midnight`.
- A pause whose time has passed no longer blocks. Test: `test_pause_expires`.
- No cloud key: cloud is skipped with a note and the job fails with the reasons rather than hanging. Test: `test_route_skips_cloud_without_key`.
- A Worker job refused because the Worker is busy must not open a connection when paused. Test: `test_check_paused_makes_no_connection`.

---

### Task 1: worker_settings.py

**Files:** Create `worker_settings.py`; Test `tests/test_worker.py`

**Produces:**
- `DEFAULTS: dict`, `PROFILES: {"laptop": dict, "desktop": dict}`
- `clean(blk: dict, legacy: dict | None = None) -> dict` (legacy = `covers-gate.json` `laptop_llm`)
- `load(refresh=False) -> dict`
- `save(changes: dict) -> (dict, list[str])`
- `pause(until: str | None) -> dict` (None = forever), `resume() -> dict`
- `paused(cfg, now: datetime) -> str | None`, `in_active_hours(spec: str, now: datetime) -> bool`

- [ ] Tests: `test_defaults_match_old_hard_coded_values`, `test_desktop_profile_defaults`, `test_explicit_value_beats_profile`, `test_legacy_laptop_llm_values_used`, `test_clean_repairs_bad_values`, `test_active_hours_cross_midnight`, `test_pause_and_resume_round_trip`, `test_pause_expires`, `test_save_writes_backup_outside_static`.
- [ ] Run: `python -m unittest tests.test_worker -v` (fails), implement, run (passes), commit.

### Task 2: worker_rules.py

**Produces:**
- `evaluate(st: dict, rules: dict, phase: str, comfy_jobs: int | None = None) -> list[str]` (no network)
- `schedule_block(rules: dict, now: datetime) -> str | None` (pause, then active hours)
- `HARD_PREFIX: tuple[str, ...]`
- `route(free: bool, reasons: list[str], rules: dict, have_cloud_key: bool) -> (list[str], str)`: targets from `"worker" | "server" | "cloud" | "wait"`, and one plain-words note.

- [ ] Tests: each rule with fake stats (`test_battery_blocks_when_ac_required`, `test_battery_ok_on_desktop_profile`, `test_fullscreen_states`, `test_idle_vs_running_limits`), `test_route_worker_free`, `test_route_owner_setting_server_then_cloud`, `test_route_wait_when_no_fallback`, `test_route_skips_cloud_without_key`.

### Task 3: laptop_llm.py uses them

**Modify:** `laptop_llm.py` (`_cfg`, `evaluate`, `check`, `HARD_PREFIX`).
- [ ] `check()` order: switch OFF -> `schedule_block()` -> cached/new `evaluate()`. Paused or outside hours returns without any network call.
- [ ] `evaluate()` keeps the agent call, ComfyUI queue and link test, and passes the stats to `worker_rules.evaluate`.
- [ ] Tests: `test_check_paused_makes_no_connection`, `test_evaluate_uses_worker_limits`, `test_pause_is_hard`.

### Task 4: prompt box falls back instead of refusing

**Modify:** `dashboard/agentcore.py` job start (the `backend == "laptop"` 409 branch).
- [ ] Extract `pick_fallback(bad, tasks, models, have_key, rules) -> (backend, chain, note) | (None, None, error)`; a laptop job whose Worker is not free starts on the first target with a live model, with the note in the job.
- [ ] Tests: `test_busy_laptop_goes_to_server`, `test_busy_laptop_no_server_model_goes_to_cloud`, `test_wait_setting_keeps_409`.

### Task 5: CLI and docs

- [ ] `python worker_settings.py status | pause [minutes] | resume | set key=value` for use before the Admin screen exists.
- [ ] `docs/WORKER.md` (when to read, settings table, owner's example), link from `docs/LAPTOP_HELPER.md` and the roadmap; `config.example.json` gets a `worker` block with `_note`.
- [ ] Full suite: `python -m unittest discover -s tests`.

## Not in this PR (follow-ups, each its own PR)

- W4 Admin > Settings > Worker screen (status, which rule blocks, Pause/Resume, the form). UI rules + browser checks at 375 px and desktop, light and dark.
- W1 fold the v2 agent's jobs (`/git/pull`, power) into `laptop-helper/laptop-agent.py`; needs the v2 source from the laptop.
- W2 rename to `worker/`, W6 installer profile question.
- Moving a running job to the server when the Worker turns busy mid-job (today it pauses up to `pause_max_sec`, then stops).
- Cover AI on the Worker: it already falls back to a CPU method; it will read `paused`/`active_hours` once its gate is in the repo.

## Addendum (7 Dec, evening): W1 + W2 + W6

- **W1 one agent.** The old v2 agent's source (server copy, `C:\navidrome\laptop-helper\laptop-agent-v2.py`) was read. Its jobs the repo agent lacked: `POST /git/pull` and fuller `/stats`. Added to `worker/worker-agent.py`: `/git/pull` runs only the absolute `.ps1` named in `agent.json` `git_pull_script` (installer `-GitPullScript`), with `-Force`, one at a time, 120 s; `/stats` adds nvidia-smi watts, clocks, fan, P-state, memory use, power limit and throttle reasons. Not ported: LibreHardwareMonitor and battery watts (owner-specific), `power-sync.ps1` (personal app list), `git-autopull.ps1` (hard-codes the owner's addresses). Dashboard **Pull now** asks the Worker port first, then the old port. Tests: `tests/test_worker_agent.py`.
- **W2 rename.** `laptop-helper/` -> `worker/` (`worker-agent.py`, task "Sonomill Worker", `%LOCALAPPDATA%\SonomillWorker`, token `worker/worker.token`). Aliases: the server still reads `laptop-helper/laptop-agent.token`; the installer replaces the old task (only when it points at the old folder) and reuses its `services.json`; `uninstall.ps1 -Legacy`; `laptop-helper/README.md` and `docs/LAPTOP_HELPER.md` point to the new place. Tests: `tests/test_worker_rename.py`.
- **W6 installer.** `-WorkerProfile laptop|desktop`, else it asks (battery present suggests laptop); written to `agent.json` and the installer says to pick the same profile in Settings > Worker on the server.
