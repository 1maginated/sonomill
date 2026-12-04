# Dashboard development reference

> This file preserves the accumulated implementation guide. It is a lookup reference, not a required full read. Several date-stamped build notes describe earlier phases and may be stale. The current product overview is in README.md; code and current configuration decide behavior.

## Quick links

- Panel interface and block contracts: Panel contract and Adding or changing a panel below.
- Actions and writes: Actions and widgets in the new app.
- Frontend rules and accessibility: Panel contract in the new app.
- Offline preview and UI checks: Offline preview.
- Settings, wallpaper, palette matching, glass and refraction: final sections.
- Server routes, permissions and hot reload: Prompt box, Git sync buttons, and the relevant handlers in server.py.

The main app is now served at / and lives primarily in static/app. /next remains an alias for existing links. The older classic page remains under static and is available at /legacy. Date-stamped sections below retain useful implementation details; verify them against the current files before applying them.

---
## Fixed pages (redesign, 21 Nov 2026; current)

**Listeners (`#/listeners`, added 21 Nov 2026, multi-user):** an eighth page in the System group, tabs People, Add someone, Access. Data and actions: `panels\listeners.py` (named so it never shadows `C:\navidrome\users.py` on `sys.path`); page: `js\pages\listeners.js`; styles: the `lx-` block at the end of `css\redesign.css`. Actions (`switch`, `devices`, `update`, `add` (also runs `listener_library.py setup <uid> --apply`, since 21 Nov evening), `add_source`, `remove_source`, `link` (per playlist with `sid`), `check`, `preview`, `token`, `forget_token_file`, `remove`) all answer 409 with a sentence first; the page shows it and resends with `confirmed: true`. Writes go through `users-admin.py`'s `_save` (timestamped backup, atomic replace) or run `users-admin.py` / `sources.py` as a child process. Guards: the multi-user switch refuses to turn on without an owner device list and the pool rule; the device list refuses a list that leaves out the tailnet device you are saving from; the owner's own record is read-only except its name; owner-only features cannot be given to others. The panel never returns playlist links, Navidrome ids or tokens, except the explicit `token` action. A form you are editing is not redrawn by the 30 s refresh.

The owner asked for a finalized design without panels, built from the 10 review recommendations of the same day. Owner decisions: 7 fixed pages; one Lab tab for experiments; To do is read-only with copy buttons; same glass look but calmer. **This section supersedes "Permanent pages and the Workbench", the assembled-page parts of "Panel contract in the new app" (PAGE/TAB/SLOT placement), and "Add module".**

- **Pages** (`js/pages.js`): `overview` (titled Today), `todo`, `listening`, `library` (tabs tagging, covers, navidrome), `photos`, `system` (health, jobs, machines, backups, logs, camera), `project` (prompt, git, lab, map), `settings` (config, access, modules = "Data sources"). Sidebar groups: Today, Music, System. `ALIASES` + `resolve()` rewrite old addresses (#/events, #/tasks, #/server/..., #/navidrome, #/covers, #/immich, #/workbench/..., #/project/next) so panel alert links keep working.
- **Panels are data sources.** Pages read `/api/feed` and `/api/panel/<id>`. Where a panel returns `data`, pages use it (next, listening, listening_now, pipeline, covers, review). Otherwise a page picks a specific block with `pick(res, type, title)` from `js/ui/sections.js` and draws it inside its own section. A panel's PAGE/TAB no longer places anything, except that PAGE `"workbench"` (or no known page) puts it in **Project › Lab**, the only place raw cards are drawn (`mountCard`). Promote = give it a designed section on a page; retire = move it to `panels\_retired\`.
- **Sections** (`js/ui/sections.js`): `section()` is a plain card (title, one-line summary, body; no menu, collapse or footer). A section with `panel:` carries `data-panel`, so action buttons inside it reach that panel's `act()` via the global handler. After an action the section listens for `refresh-card` and re-fetches. `watchPanel()` re-asks after 4 s when the server answered from a stale cache. `waiting()` + `tickWaits()` show a counting "Loading, 6 s..." instead of a silent skeleton.
- **Alert tiers** (`feedlib.py`): every alert gets `tier` = data (hardware stability, backups, low disk), down (services, containers, data feeds), attention (default) or tooling (`panel-error:*`, `feed:deps`, `feed:error`, and alerts from Lab panels). Panels may set `tier` themselves. Tooling is excluded from `health.bad/warn`, the sentence, the `events` badge and the page dots; `health.tiers` and `health.tooling` carry the counts. Panel errors with the same error text are merged into one row.
- **Speed**: `server.py run_panel` honours each panel's TTL (5 s to 5 min; it used to be capped at 10 s) and is stale-while-revalidate: a result past its TTL comes back at once with `stale_s` and refreshes in a background thread; `?fresh=1` waits. An action clears only that panel's cache. `feedlib` calls all `feed()` functions in parallel, answers `/api/feed` from cache with `refreshing: true` while it recomputes, prewarms at server start, and refreshes every 10 min while nobody watches (`DASH_FEED_IDLE_PERIOD`). The client re-polls after 3 s when `refreshing` is set.
- **Safety data**: `serverhealth.feed()` publishes `safety_checks` (every `feedhealth.check()` row, passing ones too, plus a Hardware stability row) and `disk_low_gb`. Today › Safety and System › Backups render them with `checkRow()`.
- **Today** (`pages/overview.js`): verdict line, then Needs you (tiered alerts, then the top 3 "waiting for you" backlog items), Safety, Music (listening KPIs, 14-day plays, library-work progress), Server (compact, with a 24 h chart), Running now (jobs with "started N ago"; stuck Lab jobs are only linked). Section toggles in Settings use the keys needs, safety, music, server, running.
- **To do** (`pages/todo.js`): `next` panel `data.items` (code split from the title, priority, owner group, a one-line `short` that prefers the "You:" part of the action, the full action on expand). Copy prompt and open BACKLOG.md only.
- **Styles**: `css/redesign.css` (tokens only). No inverted (dark) cards on the new pages; status colour only on dots and alert edges.
- **Checked 21 Nov 2026**: `node dashboard\_dev\ui_check.mjs http://127.0.0.1:4545/next dashboard\_dev\out\redesign` against the offline preview found 20 routes, 0 failures in 120 route/size pairs, 0 JavaScript errors and no text under 12 px. Remaining flags were already there: the 13 px checkboxes in Settings, and colour literals in glass.css and prefs.js. The slow-link first-content time was 3008 ms (limit 3000). The live pages were also checked in the browser at 1440 px and 375 px.

---
## Clicking around (interactive)

- Every panel has folder chips (edit `folders.json`: panel id -> list of `{label, path}`; `_global` = chips at the top). A panel can also put `"path"` on a stats item, bars item, text block, kv item (third element) or list item (`{text, path}`), or `"paths": [...]` (one per row) on a table block; clicking it opens the browser at that path.
- The folder browser works from any device: sort, filter, thumbnails, image viewer with Prev/Next (arrow keys), log/text viewer showing the last 200 KB, "Live" auto-refresh every 8 s, Copy path, and "Open on this PC" (server PC only).
- Click a panel title to collapse it (remembered per browser), "Collapse all" at the top, and click an item in "Needs attention" to jump to its panel.
- Events history loads the newest 500 matches first; use "Load more events" to page through older entries. Settings > Configuration includes per-browser theme, density, text size, start page and Overview-section choices.
- Safety: browsing is limited to `C:\navidrome` and `D:\Music` (`ROOTS` in server.py). Images and `.log`/`.jsonl` files can be read there; `.json/.csv/.txt/.md` only under `D:\Music\covers` and `C:\navidrome\digest`. Scripts (.py/.ps1), configs and anything with secret/token/password/key in the name are never served.
- Autostart: Task Scheduler task **Navidrome Dashboard** (`Register-DashboardTask.ps1`, at logon). Restart by hand:
  stop only the dashboard (not other pythonw processes such as Embed Songs):
  `Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | ? { $_.CommandLine -match 'server\.py' -and $_.CommandLine -notmatch 'navidrome-ai' } | % { Stop-Process -Id $_.ProcessId -Force }`, then `Start-ScheduledTask -TaskName 'Navidrome Dashboard'`.
- Phones and other PCs need one admin command on this PC (Windows Firewall blocks the port otherwise):
  `New-NetFirewallRule -DisplayName 'Navidrome Dashboard 4540 (Tailscale only)' -Direction Inbound -Protocol TCP -LocalPort 4540 -InterfaceAlias 'Tailscale' -Action Allow`

## Adding or changing a panel (no restart, no HTML)

Drop a file in `panels/` (names starting with `_` are ignored). Panels are reloaded whenever the file changes.

```python
import common as c
ID = "mything"          # unique
TITLE = "My thing"
ORDER = 50              # lower = earlier on the page
TTL = 30                # seconds between refreshes in the browser

def get():
    return {
        "status": "ok",                 # ok | warn | bad | info  (colours the dot)
        "summary": "one line under the title",
        "alerts": [{"level": "warn", "text": "shown in the Needs attention box"}],
        "blocks": [ ... ],
    }
```

Block types (the page renders them; a block may carry `"title"`):

| type | fields |
|---|---|
| `stats` | `items: [{label, value, sub?, tone?}]` (tone: ok/warn/bad) |
| `bars` | `items: [{label, value, max, text?}]` |
| `table` | `cols: [...]`, `rows: [[cell, ...]]` (a cell is text or `{v, tone}`) |
| `kv` | `items: [[key, value], ...]` |
| `text` | `text`, `tone?` |
| `list` | `items: [text, ...]` |
| `spark` | `labels: [...]`, `values: [...]` (column chart) |

Helpers in `common.py`: `read_json`, `read_jsonl` (cached by mtime), `read_lines`, `count_files`, `ps` (PowerShell), `port_open`, `ago`, `file_age`, `stat`.
A panel that raises an error shows its traceback in its own card and in Needs attention; the other panels keep working.

## Panel contract in the new app (rewritten 7 Nov 2026, Phase 9)

A panel file in `panels\` can now have four parts; only `get()` is required (names starting with `_` are ignored, files reload when they change).

- **Placement.** `PAGE, TAB, SLOT, ICON = "server", "machines", "hero", "laptop"` says where the new app draws the card; optional `SEGMENT` and `WIDE = True`. `/api/panels` reports `page`, `tab`, `slot`, `segment`, `icon`, `wide`, `has_feed` and `has_act` for every panel. The classic page ignores all of this.
- **`get()`** returns `{status, summary, alerts, blocks}` as before; `status` is `ok | warn | bad | info`.
- **`feed()`** (optional, cheap, no slow calls) returns what the header, the Overview, Tasks and Events need: `alerts`, `metrics` (name to value; the server wraps each as `{value, source}`), `quick` (header Quick actions: `{id, label, icon?, confirm?}`; the server adds the panel id), and the `services` or `tasks` lists some panels contribute.
- **`act(action, body, ctx)`** (optional) handles `POST /api/action/<panel>/<action>` and returns `(http_code, dict)` with a `message`. `ctx.need_confirm(body, "sentence")` makes the server answer 409 unless the call carries `confirmed: true`; `ctx.client` is the caller and `ctx.log(...)` writes to the dashboard log.

**Block types** the new app draws, besides the table above: `tiles`, `timeline`, `ring`, `line`, `services`, `tasks`, `events`, `actions` (buttons that call `act`), `brainlists`, and the widget blocks `camera`, `covreview` and `agent`, which mount once and run their own timers. A block that only the classic page can draw carries `"legacy": true`; the new app skips it and the classic page ignores block types it does not know. The classic page cannot draw most of these, so a panel that serves both keeps the old block flagged `legacy` beside the new one.

**Rules for anything new in the new app** (found by the Phase 9 checks): colours only from `tokens.css`; text never below 12 px; every button, tab, chip and clickable value at least 44 px high on a phone or touch screen (`max-width: 767px` or `pointer: coarse`); `hidden` must really hide (widgets that set `display` on an element also give it `[hidden] { display: none !important; }`); a rule that must beat an earlier one has to live in a stylesheet that loads later (`widgets.css` loads last, then `blocks.css`, `components.css`, `shell.css`), because equal specificity is decided by load order; and every control needs an accessible name and a visible focus ring.

**Checking a change.** `python dashboard\_dev\offline_preview.py` serves the new app with sample data (see below), and `node dashboard\_dev\ui_check.mjs` then crawls every route at six sizes in a headless Edge with true device emulation and checks overflow, tap targets, text size, the phone menu, keyboard focus, names, landmarks, 200 percent text, reduced motion, dark cards, a slow link, hex colours and gradients (`ONLY=rs2` is the fast phone-only version; reports and screenshots go to `_dev\out\phase9`). Do not trust phone screenshots from `_dev\preview_shots.py`: it uses `--window-size=390`, and headless browsers refuse windows that narrow, so those images are a wider desktop layout cropped to a phone.

## Permanent pages and the Workbench (UI-01, 20 Nov 2026)

The design brief is docs/UI-01_DESIGN_BRIEF.md, approved by the owner on 20 Nov 2026.
- **Where a new panel goes.** Every new or trial panel starts on the Workbench: `PAGE, TAB = "workbench", "<topic>"` (built-in tabs: `covers`, `models`, `design`; any other TAB becomes a tab of its own). **Promote** = the owner agrees, and the panel's `PAGE`/`TAB` are changed to a permanent page. **Retire** = the file moves to `panels\_retired\`. `server.py` loads only `panels\*.py` and skips subfolders, so nothing is deleted.
- **Workbench today:** `covers_rect`, `covers_redo`, `covers_v7`, `inset_rest` (Covers), `model_bench` (Models) and `design_lab` (Design, shelved 16 Nov). `review` and `covers` live on the Covers page (below). Their alert and task links point at `#/workbench/...`.
- **Listening (`#/listening`)** is a hand-built page (`js/pages/listening.js`, styles in `css/pages.css`). It reads `panels\listening_now.py`, whose `get()` returns the usual blocks plus a `data` object: `now`, `today`, `days`, `skipped_lot`, `recent` and `capture`. That panel takes its starts from `skipdata.read_starts()` and judges them with `skipdata.classify()`, the same rules the mixes use; it copies the database at most every 120 s. The Brain card shows `brain_slate`'s own first three stats. The page computes no figure itself.
- A panel naming a hand-built page counts as placed only if `isPlaced` in `js/pages.js` says so; today that is `tasks`, `listening`, `library` and `covers` (the `HOSTS` set).
- **Offline preview:** `_dev\offline_preview.py` serves invented listening data for `listening_now` (`listening_sample()`), so the page can be seen without a server.
- **Checked 20 Nov 2026:** `node dashboard\_dev\ui_check.mjs` against the offline preview: 28 routes x 6 sizes, 0 failures, 0 JavaScript errors, no text under 12 px. Its "dark cards (max 3)" line counts every normal card when the crawl runs in the dark theme, so it flags Overview (4) and Listening (5) alike. In the light theme Listening has one dark card, the Now playing hero.
- **Covers (`#/covers`, UI-01 phase 2, 20 Nov 2026)** is the second hand-built page (`js/pages/covers.js`), under Applications. The old Navidrome → Covers tab is gone, and links that pointed at it now point at `#/covers`.
  - At the top, a five-step flow: to outpaint → outpainted → to review → approved, not applied → applied to MP3s.
  - Every figure comes from the owning panel's new `data` object: `covers` gives `made`, `to_outpaint`, `square` and `leave_as_is`; `review` gives `approved`, `skipped`, `undecided`, `total`, `pending_apply`, `applied` and `applying`.
  - Below the flow, the real `review` and `covers` cards are mounted unchanged with `mountCard`, so approve, skip, apply and undo work exactly as before.
- **Workbench age marks:** `server.py` now sends each panel file's `mtime` (`PANEL_META`). On the Workbench, `assembled.js` puts "changed N d ago" under each card title, and "untouched 14+ days: promote or retire?" once a file is 14 days old. **`server.py` is not hot-reloaded: restart the Navidrome Dashboard task** for this to appear.
- After this deploy, reload any open dashboard tab: a tab that was already open keeps the old page modules in memory.
- **Library (`#/library`, UI-01 phase 3, 20 Nov 2026)** is the third hand-built page (`js/pages/library.js`), under Applications between Navidrome and Covers. The Navidrome → Library & tagging tab is gone; the Events link for `pipeline` points at `#/library`.
  - It has summary tiles (library size, current genre verdicts, verified artists, ReplayGain coverage, bad audio), the top genres, and the artist evidence tiers as one stacked bar.
  - Every figure is the `pipeline` panel's new `data` object; the full Tagging pipeline card is mounted below, unchanged.

## What's next and Project at a glance (added 26 Oct 2026)
- Two panels at the top: `panels\next.py` (the backlog in `C:\navidrome\project-todo.json`, judged against live facts by `C:\navidrome\project_state.py`, so items close themselves; plus watcher suggestions and a prompt to paste into a new chat) and `panels\overview.py` (ten live area tiles, a 21-day activity chart, a timeline of the latest report updates). Both are read-only and reload without a restart; `project_state.py` is reloaded when it changes.
- New block types in `static\index.html` (backups `index.html.bak-tiles`, `index.html.bak-wide`): `tiles` (`items: [{label, value, sub?, pct?, tone?, path?}]`), `timeline` (`items: [{when, text, tone?, path?}]`). A panel can return `"wide": True` to span two columns.
- `C:\navidrome\project-watch.py` (run by hand; no scheduled task is registered) keeps `digest\PROJECT_AUTO.md`, `project-notes.json`, `project-state.json` and `project-suggestions.json` up to date; the panels read them. Settings: `C:\navidrome\project-watch.json`.

## Panels now
- Covers redo (changed 25 Oct, 11:30 PM): leads with "Best version per cover" (v5 / v4 only / not generated), then Step 3 (v5 sharp-prompt regen, `run-status-v5.json`, `out-v5`), Step 2 (v4 first pass, stopped at 65 of 121) and Step 1 (prompts, finished). Shows a note when `D:\Music\covers\STOP` exists and a warning when a status file is not final but more than 5 minutes old. Backup of the old panel: `panels\covers_redo.py.bak-v5`.

| file | shows | sources |
|---|---|---|
| `serverhealth.py` | CPU, RAM, uptime, container count and every server alert (the old system.py panel was split into this and the next two on 1 Nov 2026) | `serverdata.gather()` (15 s cache) |
| `server_storage.py` | services table (Navidrome, Immich, ComfyUI...), Docker containers, disks C:, D:, E: | `serverdata.gather()` |
| `laptop.py` | laptop link, its ComfyUI, status-agent and LM Studio ports | port checks, laptop agent |
| `listening_now.py` | data for the Listening page: now playing, today, 14 days, skipped a lot, recent starts | `skipdata.read_starts()` + `classify()`, database copy every 120 s |
| `covers.py` | outpainting run, gate, library coverage, runner events | `D:\Music\covers\run-status.json`, `run-log.jsonl`, `covers-manifest.jsonl`, `out\` |
| `tasks.py` | scheduled tasks (edit `NAMES` to add) | Task Scheduler |
| `pipeline.py` | genre verdicts, artist tiers and search budget, ReplayGain | `genre-results.jsonl`, `artist-evidence.jsonl`, `artist-web*.json*`, replaygain files |
| `listening.py` | plays, skips, genres, artists, latest starts | `digest\digest.json`, `digest\nowplaying.jsonl` |
| `design_lab.py` | design lab runs: state, heartbeat (marked stopped after 15 minutes without an update), stages, candidates and scores, links to the run folder | `_dev\design-lab\status.json`, `latest.txt`, `<run>\` |

- Model bench (29 Oct 2026): `panels\model_bench.py` shows each machine's state, the model being tested, calls left, pace and an estimated finish, plus the leaderboard from `C:\navidrome\model-bench\leaderboard.json` (rankings refresh when a run ends). `panels\server_power.py` shows CPU package watts from LibreHardwareMonitor (`http://127.0.0.1:8085/data.json`, needs the `Navidrome HW Monitor` task; CPU power only, not wall power).
- Laptop power and clocks (29 Oct 2026): `panels\laptop_power.py` prefers `/stats` from the legacy laptop agent on `LAPTOP_GIT_AGENT_PORT` (8189 by default), then falls back to `LAPTOP_AGENT_PORT`. The new helper exposes basic GPU utilization, memory and temperature, CPU load, RAM, battery and idle time. LibreHardwareMonitor adds CPU package watts, temperatures and fan sensors. On the laptop, LibreHardwareMonitor is started on AC and stopped on battery by `power-sync.ps1` through the elevated task `Laptop HW Monitor`, created once with `laptop-helper\register-lhm-task.ps1` (Administrator PowerShell). Its Remote Web Server must be on, port 8085, and settings are saved only on File > Exit.
Ideas not built: anime/MAL panel (`digest\anime`), Immich life-context panel (`digest\immich.json`), a "decisions waiting for you" list, history charts.

**Laptop switch (26 Oct 2026):** the Server panel has an ON/OFF button for everything on this PC that talks to the laptop (`laptop_switch.py`, state in `C:\navidrome\laptop-switch.json`). `POST /api/laptop` accepts it from this PC or the tailnet only. `server.py` is not hot-reloaded; restart the task `Navidrome Dashboard` after editing it.


## Prompt box (26 Oct 2026)
Panel `panels\agent.py` shows a widget (drawn by `static\index.html`) that sends a prompt to FreeLLMAPI (default `auto`) or LM Studio. Engine: `agentcore.py`; routes `/api/agent/*` in `server.py`. Needs the token in `agent.token` (header `X-Agent-Token`) plus this PC or the tailnet plus `X-Dash: 1`.
- The model gets list_dir, read_file, search (read-only; text files under C:\navidrome and D:\Music, never keys/tokens/.db/.git) and write_file / edit_file, which are only proposals. Each proposal is a diff with Approve / Reject; Approve backs the old file up to `C:\navidrome\agent-backups\`, refuses stale or unparseable files, and logs to `agent-log.jsonl`.
- No shell, no program is ever run. It cannot write `server.py`, `agentcore.py`, keys, tokens, databases, `.git` or `.gitignore`.
- `server.py` and `agentcore.py` are not hot-reloaded: restart the task `Navidrome Dashboard` after editing them. Tests without model calls: `python _dev\test_agent.py` and `python _dev\test_stepcap.py` (step limit: a job always ends with an answer, forced if needed).
- Task presets (26 Oct 2026): `agent-presets.json` lists tasks (quick, code, plan, docs, fast, private) with a model chain, an evidence tag and a reason; edit it and reload the page. A job falls back along the chain on errors. The box shows a per-model scorecard from `C:\navidrome\agent-log.jsonl`.

**Laptop backend of the prompt box (26 Oct 2026):** `laptop_llm.py` (in `C:\navidrome`) lets a prompt-box job use the laptop's LM Studio only while the laptop is free: dashboard switch ON, AC power, no input for 180 s, no game or fullscreen app, no ComfyUI job, enough RAM and VRAM, a fast link (limits in `covers-gate.json`, key `laptop_llm`; the net limits are the cover gate's). It starts and stops LM Studio through `laptop_ctl.py` and the v2 agent, checks again before every model call, and stops at once when the switch goes OFF or the laptop goes on battery. Tests without the laptop: `python _dev\test_laptop_llm.py`. State: `C:\navidrome\laptop-llm-state.json`.

**Security camera (26 Oct 2026):** `camwatch.py` (thread in the dashboard server), `panels\camera.py`, widget in `static\index.html`, routes `/api/camera/*` (status, snapshot, events, clip, thumb, arm, test). The camera needs only the `X-Dash` header from this PC or the tailnet (no token, changed 26 Oct, 11:20 PM). The prompt box still needs its token; the Phone link button (shown on the server PC's own page) gives a one-tap link `/#agtok=...` that saves it on a phone. The camera is on only while armed ("I am not present") or while the preview is open. State `C:\navidrome\camera-state.json`, settings `C:\navidrome\camera-config.json` (thresholds, ntfy topic), clips `D:\CameraClips` (7 days, 5 GB cap). Tests: `python _dev\test_camwatch.py`. `DASH_NO_CAMERA=1` stops test servers from opening the camera. Restart as above after editing `camwatch.py`.

## Design lab and prompt-box streaming (28 Oct 2026)
- **Design lab:** `_dev\design_lab.py` (v1) and `_dev\design_lab2.py` with `lab2_*.py` (v2) turn the pins in `C:\navidrome\Image ref` into a palette, taste signals, an art direction and screenshotted, scored candidate pages under `_dev\design-lab\<run>\`; panel `panels\design_lab.py` shows the run. Nothing here edits `static\index.html`. Start from `_dev`: `python design_lab2.py --run <id> --candidates 3 --lanes` (the lanes use `C:\navidrome\lmgate.py` and `_dev\lab2_lanes.py`). Preview: `python _dev\preview_server.py <index.html> 4550`. Tests: `_dev\lab2_selftest.py`, `_dev\check_panel.py`. Details and run history: ../docs/PROJECT_REFERENCE.md (dashboard subsection).
- **Prompt-box streaming (`agentcore._llm`):** the limit is silence (900 s to the first token, 300 s between tokens, 1 hour cap), a stall is reported and not re-sent, the panel shows tokens and tokens/s. Test: `_dev\test_llm_stream.py`. `agentcore.py` is not hot-reloaded.
- **Not done:** the prompt box still calls LM Studio models by name, so a laptop model that is also loaded on the server is answered by the server; see report section 7, item 15.

## Model lists and bench notes (30 Oct)
The prompt box lists only the models on each machine (`lms ls` DEVICE column via `lmgate.ls_map`, cached 60 s, fail-open). `model_notes.py` adds bench labels and picks from `model-bench\leaderboard-adjusted.json`; tests in `_dev\test_model_notes.py`.

## Cover review page (30 Oct 2026)
`/review` (file `static\cover-review.html`, logic `cover_review.py`, routes `/api/review/list|img|set` in `server.py`) shows the 200 new outpaints listed in `D:\Music\covers\sheets\new-ids.txt`: picture now in the mp3 beside the new cover, Approve or Skip per cover, large view with keys (arrows, A, S, C, Esc). Open it on this PC at `http://127.0.0.1:4540/review` or from a tailnet device at `http://100.x.y.z:4540/review`. Decisions are saved at once to `D:\Music\covers\review-decisions.json`; approved ids go to `review-approved-ids.txt` and `review-approved-only.txt` (comma list for `covers-apply.py "--only=..."`). It writes nothing to music files, tags or the database. Thumbnails are cached in `D:\Music\covers\review-cache`. To review a different set, rebuild `new-ids.txt` with `covers-sheets-new.py`. `server.py` is not hot-reloaded; `static\cover-review.html` is read on every request.

**Cover review panel (30 Oct 2026):** `panels\review.py` (id `review`, order 1, wide) returns one `covreview` block; `static\index.html` mounts the interactive review (`mountCovReview`, CSS `.cvr`, `.cvg`, `.cvc`, `#cvlb`). It uses the `/api/review/*` routes of `cover_review.py`, the same as `/review`. Backup `static\index.html.bak-dashreview`.

**Cover algorithm audit (local maintainer tool):** `/cover-audit` inventories the active library (`common.LIB`) and reports each audio file's embedded or folder artwork state. It supports search and explicit issue flags, saving flags to `cover-audit-flags.json` under the configured Navidrome data folder; every update creates a timestamped sibling backup when that file already exists. It never writes to audio files, tags or the database. Open it on the server at `http://127.0.0.1:4540/cover-audit`; loopback-only checks deny trusted remote hosts, listener proxies and non-local clients. Exported flags contain relative paths and notes for your Claude or local vision-model review workflow; nothing is submitted automatically. Mutagen and Pillow are required for tag inspection and previews. `server.py` is not hot-reloaded. This is separate from `/review` and its Apply/Undo workflow.

## Git sync buttons (added 31 Oct 2026)
- Panel `panels\git_sync.py` ("Git sync (server and laptop)"), logic in `gitsync.py`, routes `POST /api/git/commit` and `POST /api/git/pull` in `server.py` (this PC or the tailnet only, `X-Dash: 1`, like the laptop switch). Backups: `server.py.bak-gitbuttons`, `index.html.bak-gitbuttons`. New block type `gitbtns` in `static\index.html`.
- **Commit now** runs `C:\navidrome\git-autosync.ps1` (the same script as the 30-minute task) and reports what happened.
- **Pull now** calls the laptop agent's `POST /git/pull` (agent v2.2, token auth), which runs `git-autopull.ps1 -Force` in `%USERPROFILE%\navidrome-clone`. It needs the laptop switch ON and the laptop agent running (the agent only runs on AC power). An older agent answers "not found" and the button says so.
- One-time laptop step to get agent v2.2: after the clone has the new `laptop-helper\laptop-agent-v2.py` (the 15-minute pull brings it), make sure the agent runs that file (if its helper folder is not the clone, copy the file over), stop the agent (`Stop-Process` on whatever listens on port 8189), then `Start-ScheduledTask -TaskName 'Cover Helper Power Sync'`.
- The pull gate in `laptop-helper\git-autopull.ps1` now only checks: agent answers, on AC power, no fullscreen game or presentation.
- **No windows from the laptop's tasks (8 Nov 2026):** `Git Auto Pull` and `Cover Helper Power Sync` start through `wscript.exe //B //Nologo "D:\New folder (2)\laptop-helper\run-hidden.vbs" "<script.ps1>"`, because `powershell.exe -WindowStyle Hidden` still flashed a console window every 15 minutes and on every plug in, unplug and wake. The launcher runs the script with window style 0, waits for it and passes the exit code on, so nothing is shown: to see a script's messages (`-DryRun`, `-Force`), run it by hand in a console. `install.ps1` and `register-pull-task.ps1` (the repo's `laptop-helper` and the live `D:` copy, synced 8 Nov) both register the launcher form, so re-running them is safe. The agent starts ComfyUI with `CREATE_NO_WINDOW` and no longer `DETACHED_PROCESS`, which made Windows open a console; that applies after the agent restarts.
- **Hold on laptop pulls (8 Nov 2026):** while the file `.git\laptop-hold` exists in the clone, `git-autopull.ps1` does nothing at all, so neither the scheduled task nor the dashboard's Pull now (which runs it with `-Force`) can touch the clone. It exists to protect laptop work that is not on the server yet; the file is inside `.git`, so it is never committed or pushed. Delete it after the work is committed and pushed to the server. A snapshot of that work is in the git ref `refs/snapshots/laptop-work-2026-11-08` and in `D:\laptop-work-snapshots\`.


## Actions and widgets in the new app (UI redesign Phases 7 and 8, written 3 Nov 2026)

The classic page at `/legacy` still works exactly as before; this section is about the new app at `/next`.

**A panel can offer actions.** Add `act(action, body, ctx)` to the panel file. It returns `(http_code, dict)` and the dict should carry `message` for the toast. The generic route is `POST /api/action/<panel>/<action>` with the same gate as the old buttons (this PC or the tailnet, plus `X-Dash: 1`); an unknown action returns 404. Inside `act`: `ctx.need_confirm(body, "sentence")` asks the user first (the server answers 409 `{"needs_confirm": ...}` unless the body has `confirmed: true`), `ctx.client` is the caller's address and `ctx.log("...")` writes to the dashboard log. The panel cache is cleared after every action.

**Showing the buttons.** Return a block `{"type": "actions", "items": [{"id", "label", "icon"?, "confirm"?, "danger"?, "toggle"?, "state"?}]}`. `confirm` is the sentence asked before the call, `toggle` and `state` set `aria-pressed`. Header Quick actions come from `feed()`: return `{"quick": [{"id", "label", "icon"?, "confirm"?}]}` (the server adds the panel id).

**Blocks for the old page.** A block the classic page needs but the new app should not draw (for example `switch` or `gitbtns`) carries `"legacy": true`; the new app skips it, and the classic page ignores block types it does not know, such as `actions`.

**Interactive widgets.** The block types `camera`, `covreview` and `agent` (the prompt box) are drawn as an empty `<div data-widget="...">`; `js/blocks/hydrate.js` loads `js/widgets/<name>.js` on demand and mounts it once. A widget owns its DOM and its timers, builds its own overlay if it needs one, and removes itself and releases blob URLs when its element is no longer on the page. To add one: a file in `js/widgets/` that exports `mountXxx(el)`, a line in the `WIDGETS` map in `hydrate.js`, a line in `widget()` in `js/blocks/later.js`, and its styles appended to `css/widgets.css`.

**What exists:** folder browser (`widgets/folderbrowser.js`, `openBrowser(path)`; any element with `data-path`, the card menu and the header folder icon open it), cover review (`widgets/covreview.js`, replaces the `/review` page inside Navidrome, Covers; Apply and Undo ask with the count and write into the music files), security camera (`widgets/camera.js`; preview off by default, one-tap confirmation before disarming; the camera API needs no token, only this PC or the tailnet plus `X-Dash`). Actions exist for the laptop switch, git Commit now and Pull now, the playlist brain (Keep, Unkeep, Drop, Undrop, Rename, Freeze, Rebuild) and camera arm and test.

**Prompt box (`widgets/agent.js`, with the preview window in `widgets/agentpreview.js`).** Every call sends both `X-Dash: 1` and `X-Agent-Token` (the camera, by contrast, needs only `X-Dash`); `api.js` sends neither, so the widget has its own fetch helper. The token lives in localStorage under `navdash.agtok`, shared with the classic page, and is never shown, logged or put in a URL. A phone link `#agtok=...` is captured in `app.js` at boot, before the router sees the hash. Approve, Reject, Revert and Delete chat always ask first. The preview frame's sandbox is empty, or `allow-scripts` only when the user ticks the box; never add `allow-same-origin`.

**House rules for new widgets and blocks.** Do not use `data-path` on anything that is not a folder (any element with it opens the folder browser) and do not reuse `data-act` or `data-act-id` (the app shell and the action buttons listen for them). Stacking order: menus 80, widget overlays 105, confirmation dialogs 120, toasts 130; a widget overlay must stay at 105 so confirmations and toasts always show above it. Colours only from `tokens.css`; green, amber and red only for alert dots and edges, so diffs and states use weight, shading and edge markers instead.

**Historical note:** the 3 Nov statement that the new app was not deployed is superseded. The current app is served at /; /next remains an alias. Check the live code and project report for current status.

## Offline preview (no server needed)

`python dashboard\_dev\offline_preview.py [port]` serves the new app at `http://127.0.0.1:4545/next` with sample data: panels from `_dev\ui-fixtures\baseline-2026-11-01`, a feed in the real shape (metrics are `{value, source}` objects), and invented placeholders for the camera, cover review, prompt box (any token works) and folder browser. It reads the panel files only to learn each panel's page, tab and slot, never imports them, and every button changes only the script's memory, so nothing real is touched. Use it to look at layout and to click through widgets while the server is down; it cannot show real data. If a new page calls an `/api/` route it does not know, the page shows its error state and the route is named in the 404 message, so add it to `get()` or `post()` in the script.

**Prompt box on phones.** Under 768 px the chat drop-down is replaced by a Chats button that opens the shared bottom sheet, and the composer is sticky at the bottom with the safe-area inset. The Phone link button appears only when `info.viewer` is "this PC"; it asks `/api/pair` (which the server answers only on the server PC), points the link at the app you are using now, and clears it from the screen after 60 seconds because it carries the token.

**Wallpaper upload (15 Nov 2026).** Settings > Configuration > Upload wallpaper accepts images and looping, muted MP4/WebM videos. Images are resized to JPEG (3 MB max); videos are limited to 24 MB and checked for MP4/WebM container signatures. `POST /api/backdrop` is restricted to this PC or the tailnet and requires `X-Dash`; uploaded files are saved under `static\app\user-backdrop.*` (git-ignored). The wallpaper path and optional Match wallpaper colours setting stay per browser. Video playback pauses when reduced motion is enabled. Wallpaper colors are sampled locally using dominant and secondary hue groups (including the red hue wraparound) and tint glass, backdrop, accents and charts; text colors stay selected by the light/dark theme.

**Liquid glass and hover feedback (14 Nov 2026).** Settings > Configuration > Liquid glass is a 0 to 100 slider (default 70, stored per browser as `navdash.ui.glass`). `prefs.js` sets `data-glass` and `--lg` (0 to 1) on `<html>`; `static\app\css\glass.css` (loaded last) reads `--lg`. The shell remains clear while cards and the sidebar get blur, translucent surfaces and a soft static sheen; dark mode uses smoke-tinted glass. Hover motion is deliberately subtle and disabled for touch pointers and reduced-motion preferences. At 0 the attribute is removed and the old frosted look is exactly as before. It is also off when the browser asks for reduced transparency.

**Edge refraction (14 Nov 2026).** `static\app\js\refract.js` builds one SVG displacement filter per `.card` and `.side` (a map drawn on a canvas to the panel's size and corner radius, redrawn when it is resized) and sets it as `--lg-refract`, which `glass.css` puts first in `backdrop-filter`. It runs only in Chromium browsers (Chrome, Edge, Android Chrome); Safari and every iPhone browser ignore url() filters in `backdrop-filter`, so they keep the plain glass. Settings > Configuration > Edge refraction turns it off (`navdash.ui.refract`), worth doing if a weak device is slow.
