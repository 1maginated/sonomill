# Sonomill roadmap

Approved by the owner on 7 Dec 2026. Triage was checked against `main` at `2885980` (PR #29) and updated after PR #30 and #31 merged (`efa4023`). Items keep their TODO-01..15 ids so threads and PRs can refer to them.

Format: Now / Next / Later by phase, MoSCoW priority (Must / Should / Could). Statuses at triage time: **Already Done**, **Partly Done**, **Merged Into Active Audit**, **Net-New**.

## Background

Codex PRs #21 to #26 (3 Dec) were built from an earlier copy of this same list (branch `codex/sonomill-todo-order`). So TODO-05, 06, 07, 08 and part of 13 and 14 already have code on `main`. The audit of those PRs found BUG-01..13; all 13 were fixed in PR #30 (merged and live on the server 7 Dec).

## Triage table

| ID | Status | Findings on main | Phase | Priority |
|---|---|---|---|---|
| TODO-01 Lyric transcription + similarity scoring | Partly Done / Net-New | Multi-signal scoring **exists**: `brain.py` scores every song nightly from CLAP+MERT sound vectors, short/long taste, genre, time of day, skips, stars, freshness (`freshness.py` uses it in Daily mixes); `similar.py` (sounds-like), `taste.py` + `taste_layer/` (per-user clusters), `recommend.py` (report), AudioMuse-AI CLAP for the playlist box. **Missing:** lyrics as a signal and any transcription (no Whisper code). | 4 | Could |
| TODO-02 Slowed tier system | Partly Done | Logic is real: `songid.py` `TIER_BANDS` (light 0.86-0.97, heavy 0.76-0.86, extreme <0.76), `tempo_tier`, `same_tempo`, documented in `docs/SONG_IDENTITY.md`. **Gaps:** `songid.py --tiers` is not in `schedule.default.json` (manual only), the audio measurer `speed-tiers.py` is not in the repo, and the tier is only used for matching and a report label, not shown as a tag or used in mixes. | 1 (verify) then 4 | Should |
| TODO-03 Synced lyrics one line late | Net-New (diagnose) | Synced lyrics come from LRCLIB via `lyrics-sync.ps1`, which is **scheduled in `schedule.default.json` but missing from the repo** (fresh installs will fail that step). `lyrics-second.py` only writes plain .txt. Likely causes to test: YouTube rips with a shorter intro than the album version, LRC fetched for a slowed version, or player-side delay (compare AmpSonic vs Feishin on the same song). | 1 (missing file) + 4 (fix) | Must (file) / Should (lag) |
| TODO-04 Phonk/funk over-recommendation | Net-New (diagnose) | Three likely causes in code: (a) the playlist-box system prompt's examples leaned on funk and phonk, which a 4B model copies (BUG-12 in PR #30 made the interpretation example genre-neutral; the `sound_descriptions` example is still "aggressive phonk with distorted 808 bass and cowbell"); (b) `daily-mixes.py` hardcodes Phonk, Brazilian Funk, Drift Phonk, "Brazil Meets Phonk" mixes; (c) `brain.py` weights by the listener's own play history, so a phonk-heavy history feeds itself. Needs a measured check (genre share of 20 test prompts) before changing weights. | 4 (with 05) | Should |
| TODO-05 Generalize Gym tag | Partly Done + Merged Into Active Audit | PR #24 made Gym opt-in in `genre-tagger.py` (needs 8 seeds or a 50-song playlist). BUG-02 (seed tags dropped) was fixed in PR #30. **Still personal:** Gym is hardcoded in ~20 files (`daily-mixes.py` "Daily - Gym", "Anime Gym", `sync.ps1` gym role, `sonoweb/mydash.py`, dashboard pages). Net-new part: a generic "activity tags" model (user-defined context labels, Gym just one of them) and config-driven mix definitions. | 4 | Should |
| TODO-06 Generalize playlist prompt examples | Already Done | PR #21: placeholders are now "high-energy music for a 30-minute run..." and "rainy night drive...", with "Be as specific as you like..." hint (`sonoweb/static/box.js`, `dashboard/.../playlistbox.js`). Blue Lock only remains in tests. Leftover: the hidden LLM prompt examples (see TODO-04). | done | - |
| TODO-07 Cover audit + flagging page | Done (AI covers) | PR #23: `/cover-audit` on the local dashboard (`dashboard/cover_audit.py`, `static/cover-audit.html`): every cover, filter, flag with issue type (crop, text/logo, wrong subject, low quality), export. **Gaps:** shows only embedded/folder/missing state, not processing/outpainting state or the original; no vision-model review of flags. BUG-10 (PR #30) bounded its flag backups. **9 Dec:** the AI-cover gaps are closed by cover review v2 (item 14); `/cover-audit` stays the read-only whole-library inventory. | 4 | Should |
| TODO-08 Helper in repo + installer flow | Mostly done 7 Dec (W1/W2/W6: `worker/` agent gains the v2 jobs (Pull now, GPU stats), rename, installer asks laptop or desktop; v2 retires once the laptop reinstalls) | PR #25: `laptop-helper/` (agent, install.ps1, create-token.py, uninstall) + `docs/LAPTOP_HELPER.md`. **But** the owner's live helper is the older `laptop-agent-v2` on port 8189, which is not in the repo, nor are `power-sync.ps1` and `register-lhm-task.ps1` that `dashboard/DEVELOPMENT.md` names. Two agents now exist side by side. | 2 | Must |
| TODO-09 Rename + scheduling controls | Done 7 Dec (rules in config, pause, active hours and server/cloud fallback in `worker_settings.py`, `docs/WORKER.md`; Settings > Worker screen; rename and installer profile in PR #57) | Gate rules exist but are laptop-shaped and hardcoded in `laptop_llm.py` (AC only, no game, CPU <50%, GPU <30%, 12 GB RAM, 3 GB VRAM free). No active hours, no pause/resume, no "always-on desktop" profile. New name: **Sonomill Worker** (approved with this roadmap). | 2 | Should |
| TODO-10 Hardware requirements | Done 9 Dec (INSTALL.md#hardware + site #hardware, numbers from the 8 Dec model audit) | `INSTALL.md` says 2 cores / 4 GB for core features; nothing for AI tiers, GPU/VRAM, storage per 1,000 songs, or worker specs. Needs a tiered table, fed by the Workstream C model audit. | 2 | Must |
| TODO-11 GitHub Community Standards | Partly Done | GitHub community profile is **71%**. Present: README, LICENSE (MIT), CONTRIBUTING, SECURITY, description, homepage, 9 topics. Missing: CODE_OF_CONDUCT, issue templates, PR template (also no SUPPORT.md, discussions off). | 1 | Must (quick win) |
| TODO-12 Model upgrades via Hugging Face | Done 7 Dec (model picks updated from the 5-7 Dec audit, PR #52) | Workstream C in "Audit the design system and promo videos". Keep the memory rule: artist lookup stays on the 27B. | 2 | - |
| TODO-13 Palette, Liquid Glass, logo | Merged Into Active Audit | Workstream A. Note: PR #22 already replaced the record-disc logo with a waveform "S" mark and moved to "Seal red" `#ff2b4b` with Night Port/Salt/Clay/Kiln, but it is still a bright red, so the "too close to YouTube" concern stands. BUG-13 (PR #30) put app surfaces back to neutral greys with Seal as brand-only. The owner rejected the first 5 new brand directions as too similar; 10 directions are now being compared and the pick is pending. Pinterest run (89% mono/muted, minimal, few red accents) is an input. Liquid Glass spec located (below). | 3 | - |
| TODO-14 Website overhaul | Done 8 to 10 Dec (Oto Press Glass site, PR #67, then the listener design and real covers) | PR #22 added 4 cover examples and feature sections to `site/index.html`. Still missing: before/after slider, tag enrichment, lyrics, daily mixes, dashboards. Rebuild after TODO-13 lands. | 3 | Should |
| TODO-15 Promo video | Merged Into Active Audit | Workstream A covers the Codex promo videos; watching the reference video with the video skill and the saas-animation plan happen there. Blender on the laptop is available if needed. | 3 | Could |

## Direct answers

- **TODO-02 slowed tiers:** implemented in `songid.py` and documented, but only half wired: not scheduled, the audio measurer is not in the repo, and only 62 versions had a speed on 20 Nov. It affects song matching, not tags or mixes.
- **TODO-08 helper:** a new helper is committed (`laptop-helper/`), with a manual 5-step install (token, copy, install.ps1, firewall rule, `laptop_ip`). The owner's running v2 agent and its power scripts are not committed.
- **The owner's notes doc getting cluttered** (owner's notes, 21 Dec: "a way to remove items from this doc that you
  already read"): Claude can read the doc but its Drive connector may refuse to edit a file it didn't make, so the
  simplest way that keeps the doc the owner's: one line near the bottom, `PLACED (on the roadmap)`, and the owner moves
  an entry below it (or deletes it) once a reply says where it went. Claude reads only what is above that line, and
  keeps its own list of every entry and the roadmap item it became in the project's files
  (`sonomill-notes-placed.md`), so nothing is placed twice or missed. If the owner would rather Claude do the moving, a
  new doc made by Claude's connector (shared with them) can be edited by Claude; the owner would then write there.
- **TODO-01 similarity:** found. `brain.py` is the multi-signal scorer; lyrics are the one missing signal.
- **Liquid Glass doc:** found. The spec is `dashboard/DEVELOPMENT.md` ("Liquid glass and hover feedback" and "Edge refraction", 14 Nov), `dashboard/DESIGN.md` (glass tokens table), `dashboard/static/app/css/glass.css` header, and the "Glass" section of `design-system/docs/BRAND.md`. No separate skill or prompt file was found in the repo, project files, project memory, or a name search of the laptop user folder (the server was not searched).

## Integrated master queue

**Phase 1: PR bug fixes (Now)**
1. ~~BUG-01..13 from the Codex audit, including BUG-02 Gym seeds~~ Done: PR #30, merged and live on the server 7 Dec.
2. ~~Playlist box big model pointed at the laptop's current model~~ Done: PR #31.
3. ~~Commit missing scheduled scripts~~ Done 9 Dec: four scheduled steps were missing, not one. `lyrics-sync.ps1` became
   `lyrics-sync.py` (runs on Linux and Docker); `artist-new.py` (+ `artist-evidence.py`), `nowplaying-capture.py`,
   `replaygain-scan.py` (+ `repair-bad-audio.py`) and `speed-tiers.py` (+ `speed-match.py`) committed with folders from
   config; new weekly `tempo-tiers` job runs `speed-tiers.py` and `songid.py --tiers`. A test now fails if any scheduled
   step is missing or Windows-only. (Must)
4. ~~Community standards quick win: CODE_OF_CONDUCT, issue + PR templates, SUPPORT.md (TODO-11).~~ Done: PR #64, community profile 100%.
4a. ~~`CLAUDE.md` + `docs/HOW-WE-BUILD.md` so every thread applies the vault practices (VAULT-01).~~ Done: PR #34.
4b. ~~Repo hooks (VAULT-02).~~ Done: PR #51 (`.claude/hooks/guard.py`).

**Phase 2: Model upgrades and offload worker (Next)**
5. ~~Model audit results (TODO-12, Workstream C).~~ Done 7 Dec: the server's 5-7 Dec audit updated the local model picks
   (PR #52); its speed and memory numbers feed the hardware table.
6. ~~Commit or retire `laptop-agent-v2`; one helper only (TODO-08).~~ Done: retired 8 Dec (the Worker does its jobs); 9 Dec the dashboard stopped asking its port unless `LAPTOP_GIT_AGENT_PORT` is set, and the docs were updated. (Must)
7. ~~Rename to Sonomill Worker + configurable rules: profiles (laptop / always-on desktop), AC and battery, CPU/GPU/VRAM thresholds, active hours, pause/resume in Admin > Settings (TODO-09).~~ Done 7 Dec: PR #57
   (one agent, rename, installer profile) and `docs/WORKER.md` (rules, pause, active hours, Settings > Worker); shipped in v0.1.0. (Should)
8. ~~Hardware requirements table: core, AI on CPU, AI on GPU, worker (TODO-10).~~ Done 9 Dec: `INSTALL.md#hardware` and the
   site's hardware section. (Must)

**Phase 3: Design system, website and promo (Next)**
9. Brand pick: **Oto Press** picked by the owner (7 Dec; worked on in its own thread). Then palette, logo and Liquid Glass formalised in `design-system/` (TODO-13, Workstream A).
10. ~~Website showcase rebuild (TODO-14).~~ Done 8 to 10 Dec: Oto Press Glass redesign (PR #67) and the new listener design
    with freely licensed covers; the site uses the `design-system/` tokens. It shows how it works, features, mixes, lyrics,
    screens, install, switches and hardware. Not built: a draggable before/after slider (How it works shows the change
    instead). (Should)
11. Promo video (TODO-15, Workstream A). (Could)
11a. ~~Brand-neutral UI quality pass on the dashboard, listener page and Admin tab (VAULT-03).~~ Done: PR #51.
11b. ~~Copy pass on README, INSTALL, docs and site text (VAULT-04).~~ Done: PR #51.

11c. ~~Dashboard, listener page and Admin tab brought into the Oto Press design language (owner, 8 Dec).~~ Done:
     PR #70 (listener "Front room", admin "Today refined").

**Pre-release gate (between Phase 3 and Phase 4)**

Added 8 Dec 2026 at the owner's request. Starts when item 11c, the model upgrades (item 5) and the mascot are done.
Phase 4 waits for it.

G1. ~~Audit every PR merged since the last audit (PR #31 onwards).~~ Done 8 Dec, together with G2.
G2. ~~"Find 20 bugs and fix them" pass over the whole app.~~ Done 8 Dec: PRE-01..14 fixed in PR #71.
G3. ~~Cut the first release, **v0.1.0**.~~ Done 8 Dec (PR #72, #73).
G3a. ~~Launch prep.~~ Done 9 Dec: GIF, FAQ, post drafts and the 48 hour plan (PR #88), and the
     fresh install on a clean machine passed (laptop Ubuntu 24.04 VM, Docker + pipx): 4 fixes in PR #90, its 8 rough
     edges smoothed in PR #91.
     - README opens with a short GIF or screenshot of the result (a tagged library in a Subsonic app); it has none today.
     - One fresh install on a clean machine from INSTALL.md, start to finish, with no hand fixes.
     - Draft posts for r/selfhosted, r/navidrome, Lemmy and Show HN, written with `social-media-skills:reddit-marketing`
       and `campaign-and-launch-planning`, then checked with `humanizer`. The owner edits and posts them personally.
     - A reply plan for the first 48 hours after each post (`social-media-skills:community-management`): common
       questions (legal framing, AI help, hardware) answered in the docs first so replies can link to them.
G3b. ~~Website findability pass.~~ Done 9 Dec in PR #86 (search titles and descriptions, FAQ with FAQPage data, JSON-LD,
     llms.txt, contrast fixes).
     - `searchfit-seo:technical-seo` and `seo-audit` on `site/`: titles, descriptions, headings, broken links, load speed.
     - `SoftwareApplication` structured data (`searchfit-seo:schema-markup`) and an AI-search check
       (`searchfit-seo:ai-visibility`) so assistants describe Sonomill correctly.
     - Finish the vault's pre-launch checklist (playbook 2.7): already there are 404, sitemap, robots, favicon, social
       card and HTTPS. Still to check: a short privacy note (the site sets no cookies and has no analytics; say so),
       alt text, contrast, one call to action.
G4. Launch: post in the places and order in the launch plan (kept outside this repository since 23 Dec), with the promo
    video (item 11). (Should)
G5. *Proposed (9 Dec):* first two weeks after launch. (Should)
     - Once a week, triage new issues and comments into this roadmap (bug, feature, docs) and answer each one.
     - Ship a 0.1.x fix release for anything a stranger hits on install, using [RELEASING.md](RELEASING.md).
     - Record stars, visitors and strangers' issues weekly; no tracking inside the app.

**Phase 4: New features (Later)**
12. Diagnose and fix phonk/funk skew + generic activity tags and config-driven mixes (TODO-04 + TODO-05). (Should)
13. Synced-lyrics lag fix after diagnosis (TODO-03). (Should) *Built 9 Dec, shipped in 0.2.0:* `lyrics-align.py` (off by
    default, `extras.lyrics_align`) moves each song's .lrc by one measured offset, since the cause is a YouTube upload's
    intro being longer or shorter than the copy LRCLIB timed against.
14. Cover review UI v2: processing/outpaint state, original vs result, vision review of flags (TODO-07). (Should)
    *Built 9 Dec:* Library > Cover review (`#/library/review`): every AI cover by state (ready, waiting with its queue
    place, failed, written, skipped), original next to the result, a split-slider compare view, filters by kind, flag and
    check result, batch use / skip / flag, undo, keys (J/K, A, X, F, Z, Space, ?), and "Run checks" (`cover_vision.py`: a
    CPU seam and new-text check on every cover, then the vision model on flagged ones, verified by the check).
15. ~~Slowed tier as a visible tag and mix input (TODO-02).~~ Done 9 Dec: `tempo_tags.py` writes Slowed / Sped Up /
    Nightcore from the title (owner: tiers stay out of the Genre field), mixes take an admin default and a listener
    choice (mixed / fewer / none), docs/TEMPO-TAGS.md. (Could) 11 Dec: owner moved the measured tier into Genre next to
    the family value ("Slowed (Heavy)"). Measuring against preview clips added the same
    day (`speed-tiers.py --previews`). Versions linked to their originals the same day (`songid.version_links`):
    one version of a song per daily mix, Radio list and recommendation lane, and a liked version also likes its original.
16. Lyrics transcription and lyrics as a similarity signal (TODO-01). (Could) **Built 10 Dec, merged (PR #101, fix #108):** Qwen3-ASR with
    Whisper fallback, marked AI files that real lyrics replace, lyrics vectors blended into recommendations at share 0
    until `lyrics-eval.py` shows a gain, Settings > Lyrics. See `docs/LYRICS.md`. ~~Still open: run `lyrics-eval.py` on the
    server's real plays for the measured gain (the done-when test below) before the share goes above 0.~~ **Done 21 Dec:**
    `lyrics-eval.py` on the server's real plays: share 0.3 lifted the hit rate from 4.5% to 6.3% over 56 days, a 28-day
    run agreed, and the mean rank stayed flat. The owner left the call to Claude ("whatever you think is the best
    value"): 0.3 on the owner's server (Settings > Lyrics), and the shipped default stays 0, since the evidence is from
    one library.

**Phase 5: open work sorted by theme (Now)**

Added 13 Dec 2026 from the owner's 7 bugs, 5 features and Lemmy feedback, the read-only diagnosis and the 12-13 Dec
security and dependency audits ([designs/review-2026-12.md](designs/review-2026-12.md)). **Re-sorted by theme on 14 Dec**
at the owner's request, so things that touch the same part of Sonomill are built and tested together; new items from
14 Dec are 33 to 41 ([designs/setup-and-updates-2026-12.md](designs/setup-and-updates-2026-12.md) has the five
configurability answers and the update channels). Item numbers stay the same so threads and PRs can refer to them.

Rules for this phase (owner, 13-14 Dec): one item at a time, each on its own PR with tests, no go needed per item; the
owner merges every PR. A bug that is very easy and hurts a listener's experience badly is fixed straight away on its own
PR instead of waiting for its theme. Work is done in the cloud; only items marked **[PC]** need Claude Code on the
owner's PC, because that uses the owner's weekly limit.
Marks: **[PC]** = needs the owner's PC or server; **[owner]** = needs the owner's decision or hands; **Built** = merged,
with any check still to run on the server named.

**Theme A. Server back to fully working [PC]** (Must, first whenever the PC is free)

17. Bring the server up to `main` **[PC] [owner]**. The 14 Dec server check found the live `C:\navidrome` folder far
    behind `main` (121 files differ, 119 missing, some on purpose), so this is now a careful update with a backup first,
    not a copy. Closes bugs 3b and 6 and SEC-12, runs the Docker test of the merged Navidrome 0.65 / Ollama 0.40 /
    ffmpeg 9.1 updates and cleanup stage 4 (draft PR #116), and produces the list of server-only scripts to commit or
    retire. (Must)
    *Done 14 Dec:* the live folder is now a checkout of `main` (PR #157) and Navidrome runs 0.65.0. Old files were moved
    aside, nothing was deleted; the steps are in [UPDATING.md](UPDATING.md). The first playlist sync on the new code
    passed every step. Cleanup stage 4 is merged (PR #116). *24 Dec:* the server's tasks run Sonomill's own modules, and the
    scripts only it had are sorted: still used ones in its `local/scripts` folder, the rest moved aside. Still open: the
    Docker test of Ollama 0.40 and ffmpeg 9.1. *2 Jan:* ffmpeg 9.1 is tested: `.github/workflows/install.yml` runs the image's
    own tests and a night's jobs with it on an Intel and an ARM computer. Ollama 0.40 is still to try (it needs a graphics card).
36. Server repairs found on 14 Dec **[PC]**, done in the same session as item 17 (owner, 14 Dec: "bring the server back to
    fully functional and working"):
    36a. A nightly Sonomill backup task (2:30 AM, to the backup drive). None exists; the last backup was 9 Dec. (Must)
         *Done 14 Dec:* `contrib/windows/Register-BackupTask.ps1`; the first run worked.
    36b. Pillow 12.3.0 is installed, `requirements.txt` pins 13.0.0; install the pinned version. (Must)
         *Done 14 Dec:* the cover tests pass and 128 test covers came out pixel-identical. The optional lyrics
         transcription package (`qwen-asr`, through gradio) asks for Pillow below 13: test it before switching it on.
    36c. Curated playlists failed on 12 and 13 Dec with "only 1 lists qualified". Find out in the cloud first whether the
         threshold or the data is wrong, then check on the server. (Should)
         *Cause found 14 Dec:* neither the data nor the songs. The playlist limit (`playlist_cap`, 30) left room for one
         brain list, and `curator.py` refuses fewer than three for the owner, so it failed every night from 30 Nov. The
         server's limit is now 33 and a dry run gives 4 lists. Still to fix in the code (tests first): the minimum must
         be `min(3, limit)` and the message must name the limit; `gen_session` and `gen_late` stop with a KeyError for
         songs that are in the sound index but not in the curator's song list, so those two lists are never made.
         *Code fix built 14 Dec* (`curator.min_lists`, `curator.bpm`, tests in `tests/test_curator_floor.py`): the
         floor is `min(3, slate limit)`, the failure names the limit and where to raise it, and unknown songs count as
         songs with no BPM. Check the next nightly run's log on the server **[PC]**.
    36d. Docker stalled from 04:01 to 05:23 on 13 and 14 Dec, the nightly window. Read the logs for that window and
         check whether a nightly job starves it. (Should)
         *Cause found 14 Dec:* a full Microsoft Defender scan on 13 Dec (03:57 to 06:06) kept the processor at 100%
         during the cloud backup. Navidrome kept answering; only the watchdog's Docker check timed out. The log shows
         no stall on 14 Dec. Nothing to fix.
    36e. The server checks left over from built items: item 19's A/B on covers the owner flags, item 20's storage guard,
         item 21's mix counts, item 24's Ask box with the real `lms`, item 16's `lyrics-eval.py` run and item 12's runs.

**Theme B. Laptop Worker and local AI**

33. **Built:** the Worker unloads models when it pauses (owner, 14 Dec: ComfyUI models stayed loaded and slowed the
    laptop). Every pause (a game or app, low resources, outside active hours, manual pause) unloads the models Sonomill
    loaded (ComfyUI, LM Studio, LM Link), also after 15 idle minutes; the next job loads them again. PR #143. Needs one
    check on the laptop **[PC]** after it updates. (Must)
24. **Built:** Ask box starts LM Studio and loads the model itself (PR #133). Server check in 36e.
37. Worker setup without hand steps: a pairing code instead of copying a token, the firewall rule added by the
    installer, the server finding the Worker, and ComfyUI found or set up without editing `services.json`. See answer 1
    in the design note. (Should) *Built 14 Dec:* Settings > Worker > Pair a Worker gives a one-time code;
    `install.ps1 -Server <dashboard address>` asks for it, picks its own address, gets the token, adds the firewall rule
    (as administrator) and finds ComfyUI; the server stores the address and port (`worker_pairing.py`,
    POST `/api/worker/pair`). Needs a run on a real Windows Worker **[PC]**.
    37b. The Worker reports which Sonomill version it runs (owner's question, 15 Dec: "the worker is synced shows up where
         necessary in the dash right?"). Today the dashboard shows only whether the Worker answers (Home, System >
         Machines, and since 15 Dec Get started), not whether its code matches the server's. Plan: `worker-agent.py`
         sends its version with each `/api/worker/self` check-in and on its status reply, the server keeps the last
         version and time seen, and Settings > Worker and Machines say "Up to date" or "Older than the server: update
         the Worker", with a health warning after a day out of step. Updating the Worker itself stays a hand step until
         item 30's updater runs there too. (Should)
         **Built** 15 Dec: the agent's /status says `{"agent": {"code", "version"}}` (a fingerprint of its files, and the
         version install.ps1 wrote), `worker_version.py` compares it with the server's own worker/ folder, and Settings >
         Worker and Machines show Up to date or Update recommended (an older Worker that can't say reads as the latter).
         The health warning after a day out of step was left out: an out-of-date Worker still works.
38. Smaller models for lower-spec PCs: a "light" preset (a 1 to 2 B chat model, the tagger on CPU, cover AI off) and a
    suggestion based on the machine's memory and GPU at setup. See answer 5. (Should) *Built 14 Dec:* `model_presets.py` and
    Settings > AI models: Standard or Light (Qwen3.5 2B for tagging, the playlist box and the Ask box; no large model;
    cover AI off), switching back restores the earlier choices, and a suggestion from RAM, cores and an NVIDIA card
    (setup's next steps point to it). Load the 2B in LM Studio and time a tagging run on a small PC **[PC]**.
58. Cover AI without a graphics card: a "cloud" choice for where cover AI runs (added 18 Dec, from the owner's notes
    doc). Today cover AI needs ComfyUI on this PC or the Worker laptop, and the Light preset (38) turns it off. The owner
    pastes their own key for a hosted image service; nothing is bundled or shared. Two services first: Cloudflare Workers
    AI (free daily allowance of 10,000 Neurons, reset at 00:00 UTC; FLUX.2 klein 4B edits an input image, roughly 125
    Neurons per 1024 px cover by its tile prices, so about 80 covers a day free; the input-image field names still need
    a test call) and fal.ai FLUX.2 outpaint (paid, about $0.03 a cover, best quality). A ComfyUI address on a rented GPU
    already works through "remote" and gets a line in the docs instead of new code. Rules: off by default and never
    picked by a preset; the Worker or local ComfyUI stays first when it is up, the cloud is the fallback the owner
    chooses; the per-night limit stays and a monthly spend limit is added for paid services; the key is kept like other
    secrets and never shown back; a run that hits a limit or a refused call stops for the night with one alert; only the
    cover image and the prompt are sent (covers are already public thumbnails), and Settings says which service gets
    them. Not planned: routers over many free tiers such as FreeLLMAPI (their own readme says personal experiments, not
    production, and each tier's terms still apply), and notebooks such as Colab or Kaggle (they stop when idle and their
    terms rule out background services). Free tiers change without notice (Hugging Face dropped free monthly credits in
    2026), so the free path is a bonus and the docs say so. Done when a cover is outpainted on a PC with no graphics card
    and the nightly limit holds. (Could, after the 48 jobs)
    **Step 1 built** (18 Dec): Cloudflare Workers AI (FLUX.2 klein 4B) as "Cloud service" under Settings > Covers > Where
    it runs, or as the fallback on a night ComfyUI doesn't answer (`sonomill/covers/cloud.py`). A per-day number (70 by
    default, under the free allowance), and a refused token or a used-up allowance stops the night. The kept original
    goes back in the middle. Next: fal.ai with a monthly spend limit, the one alert on a stop, and a first real cover
    with the owner's key **[owner]**.

62. AI covers the laptop painted don't show on Library > Cover review (bug, owner's notes, 20 Dec: "my laptop was in
    fact generating covers but none of them reached the cover review page"). On 19 Dec the server's own count
    (`python -m sonomill.covers.ai status`) said 602 covers ready for review, so the covers exist and the page, or what
    it reads, is the suspect: the covers folder the dashboard reads (`sonopaths.COVERS`) against the one the night job
    writes, the page's list call, the preview pictures (`<covers>\ai-out\<id>.png`), and covers written straight into
    songs when "Hold AI covers for review" is off (they show under Written, not Ready). Step 1: a read-only check on
    the server (a Codex prompt the owner runs, since the weekly limit is used) that answers each of those. Step 2: the
    fix on its own PR, with a test that a cover painted on the Worker shows as Ready. A bug that hurts the owner's use
    badly, so it goes first in the cloud queue once step 1 is back. (Must)
    *Built 20 Dec:* Library > Cover review shows the covers the Worker painted into the out folder (PR #302). Still
    **[PC]**: check covers reach Ready after a night. The old cover runner (covers-run.py) stays on until item 77 works
    on the server, because it is the only one that paints on two computers at once.
77. AI covers painted by several computers at once (owner, 23 Dec 2026; after 0.4.0). `ai_where` picks one place. The run on
    the server and the laptop together lives only in the server's own covers-run.py. Wanted: this computer, another
    computer and the cloud work on one queue together, each with its own switch, hours and busy check; a song is claimed
    by one lane, so none is painted twice; a slow lane never holds up the others; time left is worked out per lane. Done
    when that works on the server for a few nights and covers-run.py can go. (Should)
    *Built 24 Dec 2026:* `sonomill/covers/lanes.py` runs one lane per place over one queue. A song is claimed in
    `<covers>\ai-lanes.json` first, also between two runs; Settings > Covers has "Paint here too, at the same time", hours
    per place and "Wait while this computer is busy", and shows what each place does and its time per cover. A place that
    isn't free is looked at again every 5 minutes while it has hours left. Also fixed: a computer that went away during the
    night used up a try of every song still waiting, and three such nights gave them up. Next **[PC]**: a few nights on the
    server with the laptop, then remove covers-run.py and the old "Outpaint run" card (`dashboard/panels/covers.py`).
63. AI services in the order you choose (owner's notes, 20 Dec: "Hosted api key has nothing to test against
    apparently, so is it even being used?"). Today the Hosted AI key is only used when Settings > AI models swaps every
    job over to one hosted service (ai_backend "openai" and ai_url), which is why its Test had nothing to call, and
    the FreeLLMAPI gateway is only a fallback for playlist names. Plan, the way LiteLLM's router and Open WebUI's
    connections do it: (1) a list of AI services in Settings > AI models, each with its address, key and a Test: this
    PC's LM Studio or Ollama, the Worker through LM Link, a hosted service with an OpenAI-style address (Google AI
    Studio for Gemini, OpenRouter, OpenAI, ...), and a FreeLLMAPI gateway on this PC; (2) one default order (first,
    then fallbacks) and an optional order per job: genre tagging, artist lookup, playlist box, playlist names, the Ask
    box, cover checks (vision) and lyrics checks, so a frontier model can go first where it helps most and a local
    one first where privacy or cost matters; (3) each job lists what it sends (song titles, artists, a cover picture),
    and a hosted service gets a daily limit and a "stop for today" on a refused or used-up key, with one alert, like
    the cloud covers (58); (4) the Test on Services & keys (61) calls the hosted service whenever it is in any order.
    Also (owner's notes, 21 Dec: "Hosted api key still says nothing to test against"): the key is entered in Services &
    keys and its address in Settings > AI models, so a key with no address has nothing to call. Next: the key, the
    address and the model of a hosted service go in one place (its row in the AI services list), and Services & keys'
    row says "Add its address in Settings > AI models" with a link while the address is missing
    (`sonomill/settings/keytest.py:162`).
    Pushback: a hosted model is not a drop-in for everything. The genre tagger's prompts and the artist lookup's
    checks were tuned on the local models, so each job keeps its "check verifies" step, and a job moves to a hosted
    model only after model-compare (`sonomill.models.compare`) shows it does at least as well on the same test set.
    FreeLLMAPI stays "a gateway you run yourself" (its own readme calls it personal use), never a default. Free tiers
    change without notice, so the docs say so. Done when the owner's Gemini key runs genre tagging first with the
    local model as the fallback, and a refused key falls back without failing the night. (Should)
    *Built 21 Dec:* step 1, the list, the order and a Test in Settings > AI models (PR #315); step 2, genre tagging
    follows the order and falls back on a refused key (PR #321, merged). Step 3 built 21 Dec, one PR each: the
    playlist box (#328), playlist names (#329, still only the owner's own mixes leave this PC), the Ask box (#330) and
    cover checks (#331, the CPU check still verifies a hosted verdict). Each follows the order only when a cloud service
    is in its row, so nothing changes until the owner puts one there. Next: the compare before Gemini goes first
    (`python -m sonomill.models.compare --url <hosted address> --models <model>`, server), then real runs **[PC]**.
    *Built 22 Dec:* a hosted service's address, model and key go in one row in Settings > AI models, and Services & keys
    links there while a key has no address (PR #357).
    *Built 22 Dec, after the first runs on Gemini (beta.45):* the playlist box, the Ask box and the cover checks work on it
    (`sonomill/models/chatcall.py` leaves out only what a service refuses and keeps "don't think"), a busy service hands
    one request to the next, and Test asks the model itself. **[PC]**: Test, one playlist box request, one Ask box question
    and one cover check on Gemini.

**Theme C. Alerts and health**

34. **Built:** alerts say "Fixed" when a check clears and stop repeating when only a number in the text changes (the
    Google Drive uploads alert never sent "OK again"; warnings with a count or an age in them were sent every 10
    minutes, which likely explains much of the week of ntfy alerts). PR #144. (Must)
39. Choose which alerts reach the phone: per-check on/off and level in Settings, a test button for the ntfy topic, and
    a short guide to setting up ntfy on a phone. Uses what the separate server check of the ntfy alerts finds. (Should)
    *Built 14 Dec: Settings > Alerts (panels/alert_settings.py, config.json "alerts.checks"). Every check is on by
    default until the server check reports which ones are noisy; then those get "off" or "problems only" by default.*
87. Phone alerts on a server run by Windows tasks (found 24 Dec 2026 on the owner's server: alerts were set up and no task sent
    them). **Built** 24 Dec: `contrib/windows/Register-HealthAlertsTask.ps1`, and Health says when the job doesn't run. (Must)

74. A warning for an old copy of a Sonomill script (22 Dec 2026). The owner's sync task ran its own copies of
    daily-mixes.py and task-wrapper.ps1 from the music folder, 11 days behind the app, and nothing said so: mixes missed
    eight updates and the taste sources were never read. Check: a script in the music folder, or one a scheduled task
    runs, with the name of a Sonomill script but other contents, gets a row in the health checks that names the file
    and says what to do. The copies that hold the owner's own playlist addresses (sync.ps1, playlist.ps1) are left out.
    Done when an old copy shows up there within a day. After the health checks have moved (31b). (Should)
    **Built** (22 Dec): the health check "old script copies" (`sonomill/ops/old_copies.py`) compares by text, also for scripts
    a Windows task runs from another folder, and docs/UPDATING.md says what to do. A comment "sonomill: keep this copy"
    silences one that was changed on purpose. What it finds on the owner's server **[PC]**.
88. A warning when a job needs a file that is gone (24 Dec 2026: the owner's artist lookup stopped for days after an update
    removed an old script it started). **Built** 24 Dec (PR #451): the health check "missing job files"
    (`sonomill/ops/lost_files.py`), and an update that would remove a file your own jobs use waits for you. (Must)
89. Covers that go into the songs by themselves, and one list of every change (owner, 24 Dec 2026: "the admin should still have
    a place to see all the generated covers or tweaked covers, but they auto apply to songs"). **Built** 24 Dec:
    `sonomill/covers/changes.py` records every write, Library > Cover review > In songs lists them with Undo and Use it again,
    and "Hold AI covers for review" off no longer stops AI covers for new songs. Covers already waiting are looked at again
    for lines before "Use the good ones" takes them. Still open: the count of held-back covers on the owner's server **[PC]**. (Must)

**Theme D. Personal features out of the repo** (owner, 14 Dec: high priority)

35. Remove what was only for the owner's own setup, each removal listed with why, on its own cleanup PR. **Built** 14 Dec:
    the Photos page and Immich (PR #146), git sync (PR #147), the classic `/legacy` page and the To do tab (PR #148), the
    Immich heal, the classic page's routes, Project > Map and the owner's own jobs (PR #149), and the MyAnimeList anime
    and manga imports with their taste bonus and the Google Takeout fallback in Discovery (PR #150). Server copies of
    these (scheduled tasks, `C:\navidrome` files) are retired during the PC work (item 36). (Must)
32. Cleanup sweep, continued. **Built** 13 Dec: the security camera (PR #131) and three dead leftovers (PR #138). The
    classic page and the To do tab went with item 35.
42. Taste connectors, opt-in (owner, 14 Dec: "we may bring back taste impacting connectors like MAL or others in the
    future"). The removed MyAnimeList bonus and Takeout fallback were wired to the owner's own files. If they come back,
    they come back as connectors any listener can turn on for themselves: their own account or export, their own
    consent, a clear note in the listener's settings of what it reads and how much it moves their lists, and off by
    default. Candidates: MyAnimeList, Google Takeout watch history, Last.fm history import. Not before item 30. (Could,
    later)
    Plan for approval, 15 Dec: [designs/taste-connectors-42.md](designs/taste-connectors-42.md) (public data or a file
    only, no stored tokens, per-listener delete, capped at 10% or 20% of a song's score). Approved 15 Dec (order
    Last.fm, Takeout, MAL; "A little" 10%, "More" 20%; Discovery up to a quarter of the weekly trial songs).
    42a Last.fm **built** 15 Dec (PR #204; taste_sources.py, You > Taste sources). 42b YouTube history from a Takeout
    export **built** 15 Dec (the browser picks out the music lines; only those reach the server). 42c MyAnimeList **built**
    15 Dec (openings and endings of watched or 8+ shows, via AnimeThemes; needs a MyAnimeList Client ID in Services and keys).
    42d. ListenBrainz both ways (added 17 Dec): send a listener's plays to ListenBrainz if they connect it, and bring its
         recommendations and weekly playlists back in as mixes. Done when a connected listener sees ListenBrainz picks
         under Mixes. (Could)
         *Step 1 built 19 Dec:* ListenBrainz is a taste source (You > Taste sources), connected by public user name like
         Last.fm: loved songs, 90 days of listens and the newest Weekly Jams, Weekly Exploration and Daily Jams shape
         that listener's mixes and Discovery. Sending plays is left to Navidrome's own ListenBrainz scrobbling (the
         listener adds their token in Navidrome), so Sonomill keeps no token. *Step 2 built 19 Dec:* a "Daily -
         ListenBrainz" list under Mixes with the songs of those playlists that are in the library (Daily Jams first,
         `sonomill/listening/lb_list.py`, written by daily-mixes.py); it goes away on disconnect, Off, or fewer than 5
         songs here. **Done.**
    42e. Spotify listening history import (added 17 Dec): read the history file from Spotify's own data download, the
         same way 42b reads a Takeout export. Off by default. Done when an imported history shapes that listener's
         mixes. (Could)
         **Built** (18 Dec): You > Taste sources > Spotify history takes either Spotify download (Account data or
         Extended streaming history); the browser sends only artist, title, play count and last play for songs of the
         last year, and it shapes mixes and Discovery like YouTube history. "Off by default" means off until the
         listener uploads, like every taste source; the admin can switch it off for everyone.
    42f. Taste sources say when they were last read (found on the owner's server, 22 Dec 2026: Last.fm, MyAnimeList and
         ListenBrainz showed as connected for 3 to 7 days, "in the next few minutes", and had never been read, because the
         server's own copy of the sync lacked that step). (Should)
         **Built** (22 Dec): each source on You > Taste sources shows its last read, and an hour after a read was due the
         card says the server isn't doing it. The first real read then failed for all three, with only an exception's
         name to go by, and waited a week: a failed read is now tried again after 10 minutes, then 30, 2 hours, 6 hours
         and daily, the old data stays, and the card says what the service answered and when the next try is. One real
         read of each on the server **[PC]**. The
         admin hears of it too since 22 Dec: the health check "taste sources" warns when a read is over an hour late.

**Theme E. Listener accounts and the listener page**

27. Forgot password: approved self-reset on the listener's own device (request, one-tap approval by an admin, new
    password on the same device; survives a closed tab; 7-day expiry, 24-hour reminder, 24 hours to finish after
    approval). The listener's other signed-in device only answers "Was it you?": No denies the request, Yes is shown to
    the admin, and it never approves on its own, because a stolen phone could then take the account over (spec
    docs/designs/forgot-password-27.md, A1). Sonoweb never holds Navidrome admin rights. (Should; built 14 Dec, PR #151)
40. Find page: an "Add to" button on "On this server" results (owner, 14 Dec, with a screenshot): add the song to one of
    the listener's playlists, a new playlist, or their liked songs. Uses the listener's own Navidrome rights, like the
    playlist box. Needs a browser check at phone and desktop size, light and dark. (Should; built 14 Dec, PR #152:
    Sonomill's own made lists are left out of the picker, since their next run would overwrite a hand-added song)
40b. Request any album or artist in Find (added 17 Dec): Find also searches MusicBrainz for music that isn't on the
     server. A listener asks for an album, an admin approves, and it arrives through the sources in 52 to 54. Done when
     an approved request shows up in the library. (Could)
     **Built** (22 Dec, PR #348): Find has an Albums chip; an admin's OK sends the whole album through the request
     queue. Browser check and one real album **[PC]**.
     **Added** (29 Dec, owner's first real album): an album opens to its songs before it is asked for, a listener can ask
     for only some of them, On the way shows how far each song is, and the admin sees which songs were asked for.
43. Browser songs show under Now playing as soon as they start (bug, owner 14 Dec): Web Scrobbler's "playing now" ping is
    ignored today, so a browser song appears only after the listen is sent, about halfway through. Also check on the
    server that the listen receiver runs and Web Scrobbler's token still matches after the 14 Dec folder switch **[PC]**.
    (Should) **Built** (15 Dec, from the cloud queue): the receiver keeps each listener's latest "playing now" ping, and
    Now playing and Recently listened show it while the song plays. The [PC] receiver check is still the owner's.
28. Mixes made useful on the listener page: tracklist, keep a copy, more or less like this, refresh, play in Navidrome.
    Shares the playlist picker with item 40. (Should; 28a built 14 Dec, PR #172: tap a mix to see its songs, "Add to"
    per song, "Keep a copy" as a playlist of your own, "Open in Navidrome" where Navidrome shares the page's host name.
    28b built 14 Dec, PR #173: "More like this" / "Less like this" on Sonomill's own mixes, as fading taste-layer events.
    28c "Refresh now" built 15 Dec (cloud queue): on a Daily mix (genre, mood, Wild Card; not Radio or Discovery) the
    listener asks for a new draw; the request goes in their own mix-refresh.json, daily-mixes.py redraws that mix on
    its next run (every 8 minutes) with today's songs held back, 3 refreshes per listener per day (mixrefresh.py). Also
    fixed: "Daily - ..." lists now count as Daily mixes on the listener page, so More/Less and Refresh show on them.
    15 Dec bug, fixed: the songs sheet and "Add to" now close when you click or tap the dimmed space around them, not only with Esc)
26. Wallpapers per account, opt-in, with a separate mobile picture and the wallpaper colours used as tokens (bug 2).
    Owner said yes 14 Dec. (Could; built 14 Dec, PR #179: "Keep my look on my account" under Look, off by default;
    the server re-encodes every picture with no location or camera details, 4 MB per account; spec
    docs/designs/wallpapers-26.md, PRIVACY.md updated. Browser check at phone and desktop, light and dark **[PC]**)
21, 22. **Built:** source song counts (PR #139) and labelled play counts (PR #140). Mix counts checked in 36e.

59. Listener page look (owner's notes, 19 Dec): in light mode the wallpaper gets a white wash and the text a pale glow
    (the light scrim runs from 30% to 58% white, and the on-wallpaper text shadow is the light shell colour), so
    pictures look washed out; and the built-in wallpapers (dusk, fern, city ...) are plain photos. Make the light-mode
    scrim and text shadow lighter where contrast allows, and draw a set of built-in wallpapers in Sonomill's own style
    in a few colourways, so the wallpaper-colour tokens (26) have something designed to take from. The app's own
    colours stay as they are (owner, 16 Dec). Done when light mode keeps a picture's colours and the new set ships.
    Also (owner's notes, 20 Dec): the "Remove your picture" and "Remove the phone picture" buttons under the wallpaper
    choices don't line up with the boxes around them.
    Browser check at phone and desktop, light and dark. (Should)
    *Built 20 Dec, part 1:* the light-mode wash now follows the picture (`look.js` reads the picture's darker parts
    and sets only as much white as keeps the page's text at 4.5:1 there, from 0.08 for a bright picture up to the old
    0.58; 0.30 when the picture can't be read), the on-wallpaper text has a tight halo instead of a wide pale glow, and
    the two Remove buttons sit under their boxes, flush right. Owner checked light mode on beta.37 (21 Dec): "it looks
    fine". *Built 21 Dec, part 2:* four drawn wallpapers, Orbit (ink, paper) and Groove (kiln, rose), drawn by
    `tools/wallpapers.py` (PR #316). *22 Dec, part 3 (owner: the old ones are "tacky"):* Dusk, Fern and Night city redrawn
    in the same style and their own colours, under the same names so saved choices carry over. Words on a dark
    wallpaper in light mode are white, with no wash over the picture (PR #411). Still to do: a look at the
    drawn set in light and dark **[PC]**. The website's pictures show the new Dusk since 25 Dec.

67. Admins see every song on the server (owner's notes, 20 Dec: "an admin should be able to see all of whats on the
    server irregardless of whether its theirs or not"). Library > Talk shows only the titles of songs the owner holds
    and counts the rest ("+ 2 more in listeners' libraries (titles hidden)", design 7B from multi-user). Plex,
    Jellyfin and Navidrome all let the server's admin see every library, and the admin can open the files anyway, so
    the hiding adds work without real privacy. Show every title on admin pages, with whose library it is in, and say
    so once to listeners (Listeners > Access and the listener page's privacy note), so nobody is surprised. Keep the
    count-only view as a switch for a shared server where listeners expect privacy (off by default). Done when the
    Talk tab lists every listener's songs by name and the listener note says admins can see titles. (Should)
    *Built 20 Dec:* admins see every song on the server on Library > Talk (PR #300).
68. Discovery on the listener page does something (owner's notes, 20 Dec: "too close to playlist panel and doesn't
    really serve a purpose"). Today the Discovery card on Mixes lists this week's picks with no way to act, and sits
    tight under Your mixes. Plan: more room between the two, and each pick gets Play, **Keep** (it stays in the
    listener's library for good, the same as playing it enough) and **Not for me** (it leaves now, and Discovery takes
    it as a "less like this", the way Spotify's Discover Weekly hide works), with the days left on its trial and an
    undo toast. Done when a listener can keep or drop a pick from the card, and the next week's picks take it into
    account. Browser check at phone and desktop. (Should)
    *Built 20 Dec:* Play, Keep and Not for me on each Discovery pick (PR #301). Tried on the owner's server 22 Dec: the
    choice is saved for the right song, and Undo works. Two finds, *built 22 Dec*: a choice closed the opened "Show all"
    list and moved the page, and after the few seconds of Undo there was no way back. The lists and the page now stay as
    they are, and "Not for me" on the card lists the dropped songs with Take back, until the weekly check it names.
    Browser check **[PC]**.
69. The listener page opens slowly (owner's notes, 21 Dec: "User dash takes like 10s+ to load when loading on first
    open or even on refresh"). What a load does, from the code: the page asks for `/api/me`, then Home asks for
    `/api/home`, which builds every card one after another in one request (`sonoweb/mydash.overview`): the play counts
    open a Navidrome database snapshot (`ndread.connect`), the stats parse the listener's `digest.json`, the sources
    check every song in their source playlists on disk (`listenstats.source_counts`, one file check per song, store and
    listener), and three Navidrome calls follow (playlists, playing now, recent albums). Likely causes, to confirm with
    a timing: (a) when the shared snapshot is more than 5 minutes old, the request itself copies navidrome.db, and on
    Windows, if another reader holds the old snapshot open, `ndread.snapshot_path` retries the swap for 10.5 seconds
    (0.5 + 1 + ... + 3) before using a private copy, so the shared one never gets fresh and every load pays again;
    that alone matches "10s+ even on refresh"; (b) the file checks on a large source list; (c) a slow Navidrome call.
    Measure first: `home-load-timing.py` (project files, sonomill-diagnosis-2026-12) prints the snapshot's age and how
    long `snapshot_path()` and each card take, cold and on refresh; DevTools > Network gives `/api/me`, `/api/home`
    and `/api/route`. Plan, the usual way dashboards stay fast (stale-while-revalidate): (1) a request never copies the
    database or waits on a locked file: it reads the snapshot it has, and a background refresh makes the next one; (2)
    Home answers from a per-listener copy built at most a minute ago and refreshes it after answering, with the
    source counts cached by the membership files' times; (3) the page shows the hero and mixes first and fills the
    other cards as they come; (4) a `Server-Timing` header on `/api/home` so a slow card shows in the browser. Done when
    Home opens in under a second on a refresh and under 2 seconds cold on the owner's server. **[PC]** timing. (Must:
    it is the first thing every listener sees)
    *21 Dec:* the first fix, Home never waiting on a database copy, plus the Server-Timing header and a log line for a
    slow load, is PR #318 (merged 21 Dec).
    *22 Dec:* measured in the cloud with a made-up library of 2,700 songs. Counting the downloaded songs asked the disk about
    each song on its own, twice: 9.6 s of Home, first open and refresh alike, on a disk that takes 1 ms per look. A Navidrome
    that takes 1.5 s per answer held the whole page for 3.1 s. Now each folder is listed once, the first answer waits at most
    0.4 s and the late cards follow one by one, from the last good copy where there is one; both cases open in under half a
    second. On the Tailscale address, a direct path that doesn't answer costs its 2 s once in ten minutes, not on every load.
    Still **[PC]**: the real timing on the owner's server, and a browser look at the late cards.

70. Artist recognition (owner's notes, 21 Dec, on beta.41: "the artist recognition isn't so good, it got Drake though").
    The owner's screenshot shows Library > Following not finding Kendrick Lamar. (Should)
    **Built** (22 Dec, PR #351): MusicBrainz limits how often it can be asked, and a failed look-up was shown as "no such
    artist". It now says MusicBrainz didn't answer and offers Try again, an empty answer is asked again after ten
    minutes, and other names and close spellings are searched too. Browser check **[PC]**.
71. An easy way to install what Sonomill can't ship (owner's notes, 21 Dec: "an easy way to install or point you
    somewhere if we can't distribute it"). The owner's screenshot is fpcalc on Library > Recognise. The pattern: where
    a feature needs a program Sonomill can't bundle (restic, ffmpeg, Lidarr, a model), its screen says what is missing, gives the
    one install command for this computer (winget, Homebrew or apt) with a Copy button and the program's own download
    page, and checks again after. (Should)
    **Built for fpcalc** (22 Dec, PR #352): a Get it button downloads the Chromaprint project's own release, checked
    against a pinned SHA-256. One real download on Windows **[PC]**. The other programs follow when one is missed.
    **Built for restic** (25 Dec): the same button on Get started, System > Backups and Settings > Storage and backups
    (`sonomill/ops/resticget.py`). A restic that is already there is used and never replaced. One real press on a
    Windows computer without restic **[PC]**.
72. Slowed and sped-up tags are not activity tags (owner's notes, 21 Dec: "more of a permanent tag by Sonomill than a
    custom tag you can seed"). The card sits on Library > Activity tags, whose other tags are seeded by hand. Move it to
    where Sonomill's automatic tags live (Library > Tagging), as a read-only line with the counts and a switch, and say
    on Activity tags that speed tags are automatic. Part of the dashboard audit (66). (Could)
    **Built** (22 Dec, PR #355). Browser check **[PC]**.
73. One kind of playlist in code (owner, 21 Dec: "a playlist is a playlist ... code wise there shouldn't actually be a
    difference"). The page no longer shows a "main" playlist (#342), but the code still has one: library-sync reads one
    playlist and names its list after the main playlist (Main Playlist, or FULL PLAYLIST V2 on the original server);
    prune's "fewer than 50 songs" guard and Discovery's "promote to main playlist" use it; and the original server's
    sync.ps1 reads its own link. Plan: library-sync reads every playlist of the owner, each becomes its own list named
    after it, prune guards each one, and Discovery promotes into a playlist the owner picks (the first one by default).
    The songs keep one folder. sync.ps1 is retired first (Theme A). (Should)
    **Built** (22 Dec, PR #358): the sync reads every playlist, each has its own list and
    its own read guard, and prune goes by all of them. Discovery needs no choice of playlist: "promoting" a song only
    moves its file into the one shared folder. The original server's sync.ps1 keeps the old split until it is retired
    (Theme A). A real install with two playlists **[PC]**.

**Theme F. Setup and settings** (owner, 14 Dec: "most things should be configurable")

41. Settings screens for what today needs a file edit, one PR each, in this order (answers 2 to 4 in the design note):
    41a. Settings > Schedule: every nightly job's time, how often (daily, weekly, every few hours, off), with the next
         run shown. The scheduler already reads `schedule.json`; only the screen is missing. (Should)
         *Built 14 Dec:* Settings > Schedule (`#/settings/schedule`, `schedule_settings.py`, `panels/schedule.py`): each
         timed job's switch, every / daily / chosen days and time, next run and its usual time, with a confirm before
         saving to `schedule.json`. Heavy jobs are refused within 20 minutes of each other. When the Sonomill scheduler
         isn't running (a Windows install still on scheduled tasks), the page says so; those tasks keep their own times.
    41b. Settings > Worker: the idle-unload minutes from item 33 and the pairing from item 37. (Should)
         *Built 14 Dec:* pairing was already there (item 37); "Free its memory" now sets the idle-unload minutes
         (0 = unload only on a pause), PR #174. Browser check **[PC]**.
    41c. Settings > Storage and backups: music, backup and cache folders, the storage guard limits (item 20) and the
         backup time and how many to keep. Folder moves are checked and never move files by themselves. (Should)
         Built 14 Dec 2026: folders shown read only with free space (moving the music folder stays in Server config
         and the guide, since Navidrome's mount changes with it); guard levels, backup contents, how many to keep and
         the weekly check day are editable; the backup time links to Settings > Schedule.
    41d. "How people reach Sonomill": a read-only page that shows how the server is reachable now (home network only,
         Tailscale, a reverse proxy) and links the guide for changing it. Sonomill does not open router ports itself.
         (Could)
         Covered 14 Dec 2026 by Settings > Connections (10 Dec): it shows the route in use and the address listeners
         use, checks the outside address and whether a link answers, gives each route's steps and links
         docs/EXPOSURE.md. Sonomill still never opens router ports. No separate page.
    41e. A small Worker window on the laptop: status, pause or resume, open Settings. Control stays in Settings on the
         server. (Could)
         Built 14 Dec 2026: worker/worker-window.pyw (tkinter, Start menu shortcut from install.ps1) asks the server at
         POST /api/worker/self with the Worker token (worker_self.py; private addresses only, rate limited). [PC] check
         the window on Windows.
    41f. Build-your-own automations (added 17 Dec): simple when-this-then-that rules, for example "when a new album
         arrives, tag it and add it to a playlist" or "when a followed playlist changes, sync it", built on the
         scheduler behind Settings > Schedule. Done when an admin makes a rule without editing a file. (Could)
         **Step 1 built** (22 Dec): Settings > Schedule > Automations. When new songs arrive (by artist, title, album, genre
         or whole albums only) or a job fails or finishes, add the songs to a Navidrome playlist, send a phone alert, or start
         the sync or a backup (`sonomill/ops/automations.py`). The dashboard checks every 5 minutes, so it works the same with
         the built-in scheduler and with Windows tasks. Followed playlists already sync by themselves.
         **Step 2 built** (22 Dec): "Give them an activity tag" as an action, through the activity tags' own writer, with
         "Take the tag off" for what a rule tagged last. Genre rules now look at a new song again for 3 days, because a
         YouTube song arrives with the genre "Music" and gets its real genres that night. **Done** once an admin has made
         a rule on the real server and the card was looked at in a browser **[PC]**.
44. Admin first-run setup guide (owner, 15 Dec: "very simple onboarding for admins ... when the admin opens the admin
    dashboard for the first time"). Plan in [designs/admin-onboarding.md](designs/admin-onboarding.md), found by running a
    fresh install: a Get started page and Overview card that open by themselves only on a new install, with four required
    steps checked automatically (this is me, music folder, first playlist, first sync), four recommended (backups on
    another disk, phone alerts, MusicBrainz contact, your phone) and a "later" list that links the existing Settings
    screens. Replaces the two terminal steps (`set-nd-login.py`, the first sync) with buttons. **Approved 15 Dec** with
    two picks: backups are recommended with a clear same-disk warning, not required; one shared setup state for all
    admins. **Built** 15 Dec: 44a checks and state (PR #187), 44b "This is me" and the first sync request (PR #188),
    44d small first-run fixes (PR #189), 44c Settings > Get started, the Home card and the auto-open (PR #191). Still
    to do **[PC]**: look at Get started on a phone and a PC in light and dark (`node dashboard\_dev\ui_check.mjs`; the
    cloud had no browser). The real fresh installs passed on 23 and 24 Dec, in Windows Sandbox and in Docker; a song
    downloading in Docker is still unseen, because YouTube blocked it **[PC]**. (Should)
20, 23, 18, 19. **Built:** storage guard (PR #135), Admin footer link to Navidrome (PR #141), admins are owners
    (PR #131, cookie path PR #136), cover seam setting (PR #137).

60. Settings pages with less empty space (owner's notes, 19 Dec: "lots of dead space on the admin dashboard
    settings"): a layout pass over Settings so short sections share a row on a wide screen and long ones take the
    full width, the way System already does. Done when no Settings page shows a mostly empty column at 1440 px.
    Browser check. (Could)
    Also (owner's notes, 21 Dec): the times on Settings > Schedule clip (likely `.sc-short`, 8em, in redesign.css). The
    owner's PC testing session has this pass.
    **Built** (22 Dec, PR #389): short cards and form groups share a row from 1024 px, controls
    sit on the right of their words, and the Schedule times show in full. It also covers onboarding finding 21 and the
    Connections part of 20; the others are under 65.
61. Services & keys says whether each key works (owner's notes, 19 Dec: "it should only be green if Sonomill can ping
    the service"): a **Test** for each row that makes one small call to that service with what was entered (Last.fm,
    MusicBrainz contact, MyAnimeList, hosted AI, AcoustID, Lidarr, Cloudflare, backup repository, ntfy) and shows
    "Works", or the service's own reason it refused, with the time it was checked. "Saved" stays grey until a test
    passes, and a value in the wrong shape (a MyAnimeList Client ID is 32 letters and digits) is caught before saving.
    Keys still never leave the server except to their own service. Done when a wrong key shows as not working. (Should)
    *Built 19 Dec:* `sonomill/settings/keytest.py`, a Test on each row (run right after Save, except the alerts, which
    send a real test alert, and the backup, which runs restic, only on a press), results kept per value in the
    private store, shape checks for Last.fm, MyAnimeList, Cloudflare and Lidarr keys and the alert addresses. Browser
    check and a run against the real services on the server still to do **[PC]**.

64. Restart Sonomill, and start with the PC (owner's notes, 20 Dec: "a simple restart sonomill option" and "how is
    sonomill meant to be started?"). Today a pipx install runs `sonomill run`, and `sonomill service install` makes it
    start at logon on Windows or as a systemd user service on Linux; Docker restarts it by its restart policy; the
    owner's own server still runs on Windows scheduled tasks from before the packaging. Other server apps: Plex and
    Jellyfin on Windows have a tray icon with "Start at login" and Restart; Navidrome's Windows installer sets up a
    service; on Linux all of them use systemd. Plan: (1) a **Restart Sonomill** button in Admin > System (asks first,
    lets a running job finish or stop at a safe point, then restarts the dashboard, the listener page and the
    scheduler through whatever started them: the service, Docker's restart policy, or itself); (2) "Start Sonomill
    when this PC starts" as a switch in Settings > System and a step in Get started (44), wrapping `sonomill service
    install` and showing whether it is set; (3) INSTALL.md opens with the one way to start it on each system. Done when
    the button brings everything back within a minute on Windows, Linux and Docker, and a fresh install starts after a
    reboot with the switch on. Real checks **[PC]**. (Should)
    *Built 20 Dec:* step 2, Settings > Startup (`sonomill/ops/startup.py`, `dashboard/panels/startup.py`): says how
    Sonomill starts here, and for a pipx install switches the start on or off after asking (the same steps as
    `sonomill service install|remove`); Docker and the original server's own scheduled tasks are only described. A
    "Start with this PC" step in Get started links it, and INSTALL.md opens with how Sonomill starts on each system.
    *Built 20 Dec:* step 1, **Restart Sonomill** in System > Machines, after asking (PR #303). Press it once on the
    server **[PC]**.
    *24 Dec, tested for 0.4.0:* on Windows the switch, the desktop icon, Stop and a restart of the PC all work, the switch
    works on an account that isn't an administrator, and Docker comes back after a restart. Linux is still to try **[PC]**.
    *2 Jan, Linux:* `install.yml` installs it with pipx on Ubuntu and starts the systemd service for real: the service comes back
    after a restart and after it is killed, `sonomill stop` stops it, and `service remove` takes it away. It doesn't restart the
    computer itself: that the service is switched on for a start without signing in is as far as it goes.
65. Onboarding review (owner's notes, 20 Dec: "evaluate the new current feature set and direction against the current
    user and admin onboarding"). Many switches arrived after the admin's Get started page (44) and the listener's
    first-login steps were written: existing libraries and the write-into-files switch (48c), Tidy names (48g), File
    check (48f), video mixes (48i), ListenBrainz (42d), following artists (53), Lidarr (54), cloud covers (58) and the
    keys tests (61). Go through both flows as a new admin and a new listener on a fresh install, then keep a step only
    when it needs a real choice or a key, move the rest to "later, in Settings", and drop steps for features that
    moved or were removed. Done when every first-run step matches a feature that exists and a fresh install finishes
    setup without a dead end. Fresh install **[PC]**. (Should, with 66)
    *Built 21 Dec:* the review (PR #307, docs/designs/onboarding-review-65.md); first login's optional "Bring your
    listening history" step (L1, PR #308); an admin with their own music library can finish Get started (A1, PR
    #312); the AI extras line is up to date (A3, with 63 in PR #315). The Lidarr step (A2) is built too,
    under Later.
    *21 Dec, the fresh-install run:* the owner's PC testing session went through both flows on a second, empty copy
    (findings in the project files, sonomill-testing-2026-12-21). Built from it: a false two-step code prompt (#340),
    the playlist added right on Get started and any playlist counting (#342), the first sync without Firefox (#343),
    listener libraries without Docker (#344), Add someone without Tailscale and its wording (#345), and the welcome
    steps' polish (#346). The layout findings are built too: 21 and half of 20 with 60 (#389), then 19, 22, 23 and the
    rest of 20 (22 Dec, `tests/test_onboarding_leftovers.py`; browser check at 375 px **[PC]**). Home on a new
    install no longer lists Docker as a problem (finding 16, #394). The real fresh installs passed on 23 and 24 Dec, in Windows
    Sandbox and in Docker.
    **65b. Preview the onboarding** (owner, 21 Dec: a way to see the onboarding without a fresh install; the owner has
    never seen the listener's): a "Preview" button on Get started and on Listeners > People that opens the welcome
    steps and the admin's guide in a look-only mode. Every step draws with sample data, nothing is saved, no request or
    mix is made, and a banner says it is a preview with a Close. Listeners get the same from You > Redo my starting
    picks, which already works for real. Done when the owner can walk both flows from the live server without changing
    anything. Browser check **[PC]**. (Should)
    **Built** (22 Dec, PR #360): "Preview as a new admin" on Get started, and a listener's
    first sign-in at the listener page's `?preview=welcome`, linked there and on Listeners > People. Both run the real
    pages with made-up data. Browser check **[PC]**.
66. Dashboard audit (owner's notes, 20 Dec: settings that "no longer or don't make sense together", things that are
    hard to find or in the wrong place, and making sure another admin can't break something). Method: list every
    setting and button with its page, what it changes and who can change it (owner or any Navidrome admin); sort them
    by the task an admin has in mind (tree test, as in card sorting); flag pairs that contradict each other, settings
    in the wrong place and owner-only changes another admin can reach. Output a short report with one fix per finding,
    each on its own PR, done together with 60 (layout) and 65 (onboarding). Done when the report's fixes are merged
    (owner, 21 Dec: "Admins keep full access", so there is no owner-only level; the owner hears about security changes
    instead, A1 to A4). (Should)
    *Built 21 Dec:* the audit (PR #309, docs/designs/dashboard-audit-66.md); changing the alert topic tells the old
    topic (A2, PR #310); Settings > Connections alerts the owner like Server config (A1, PR #311); backups or the
    storage guard going off, and the write-into-files switch going on, alert the owner (A3 and A4, PR #313); All
    settings lists December's switches (A6, PR #314); one screen called Access (A5, PR #320); hosted AI is
    set in one place (A7, PR #357).
    Part B, an owner-only level, is closed: the owner answered on 21 Dec that admins keep full access.
78. One settings menu, with Navidrome's useful settings in it (owner, 23 Dec 2026: "a user can theoretically never have to
    access the main" Navidrome dashboard, grouped by "what a user would reach for first", with iOS and Android settings
    as the model for structure and the look kept Sonomill's; after 0.4.0). Plan, every setting old place to new, and what
    of Navidrome comes over: docs/designs/settings-menu-78.md. One PR each, in this order:
    - 78a. Search finds single settings, by the words people use for them. (Must) **Built** (24 Dec): the list is
      `sonomill/settings/catalogue.py`, about 250 settings with their values; `tests/test_settings_catalogue.py` fails when a
      stored setting has no entry. A look in a real browser at 375 px and desktop **[PC]**.
    - 78b. The new menu as a preview; the owner saw it on 24 Dec and said yes. (Must) **Built** (24 Dec, PR #459). The
      eight-things check is still open.
    - 78c. The switch: 15 rows in five groups replace the 18 tabs, and old addresses keep working. (Must) **Built** (24 Dec):
      `sonomill/settings/menu.py` and `pages/settingsmenu.js`. The screens behind it are the same ones; 78d to 78f gather
      their settings. A look in a real browser at 375 px and desktop **[PC]**.
    - 78d. People, and Sign-in and security: limits, access and two-step in one place each. (Should) **Built** (24 Dec):
      `pages/peoplesettings.js` and `pages/securitysettings.js`; Listeners > Requests is only the list, and Listeners > Access is gone.
      A look in a browser, phone and PC **[PC]**.
    - 78e. Music sources: settings that only `config.json` has get a screen. (Should) **Built** (24 Dec): Settings > Music
      sources (`pages/sourcesettings.js`, `sonomill/settings/sources.py`), with the YouTube, SoundCloud and Bandcamp sign-ins.
      Two folders and the bandcampsync program stay in the file on purpose. A look in a real browser **[PC]**.
    - 78f. Mixes and Discovery, and the last `config.json`-only settings. (Should) **Built** (24 Dec), in two parts. Settings > Mixes
      and Discovery (`pages/mixsettings.js`, `sonomill/settings/mixes.py`): the Daily mixes, taste as one choice from Familiar
      to Adventurous, where Discovery looks, and how plays are noticed. Three AmpSonic switches stay in the file. Then two song
      request settings on People, the Ask box and the models of single jobs on AI models (`sonomill/settings/helpers.py`), the
      ComfyUI address on Covers, and the other services to watch on Alerts (`sonomill/settings/watch.py`). What is left in the
      file: folders, the bandcampsync program and tuning values. A look in a real browser **[PC]**.
    - 78g. The Navidrome page: its address, links that open the right page, its server settings as a list, and a warning
      when one breaks Sonomill. (Should) **Built** (24 Dec): `sonomill/settings/ndserver.py` and `pages/navidromesettings.js`,
      with the plugin on the same page. Checked on a real Navidrome 0.65.0 (24 Dec): the list is at `/api/config/`, and
      without the slash the answer is 404; its shape is the one we read. Still to check **[PC]**: that every link opens its
      page in Docker and on a sub-path.
    - 78h. Library: Navidrome's libraries, scan now, missing files. (Should) **Built** (24 Dec): Settings > Library starts a scan,
      renames libraries, sets what new accounts get and adds a folder; Library > File check lists missing files
      (`sonomill/settings/ndlibrary.py`). Moving a library stays in Navidrome, because a wrong folder makes every song in it
      look gone. Still to check against a real Navidrome **[PC]**.
    - 78i. People: name, email, admin, and each person's apps with their bitrate. (Should) **Built** (24 Dec): on each person's
      card on Listeners > People, and on a card for accounts that aren't set up in Sonomill (`sonomill/accounts/people.py`,
      `pages/personaccount.js`). Taking the admin right away also closes other people's libraries, which Navidrome leaves open.
      Checked on a real Navidrome 0.65.0 (25 Dec, made-up accounts): names, email, admin on and off, and an app's settings.
    - 78j. Listener page: my apps and their keys, Jellyfin code, sending plays to Last.fm or ListenBrainz. (Could) **Built**
      (25 Dec): You > Your music apps (`sonoweb/appsweb.py`, [designs/listener-apps-78j.md](designs/listener-apps-78j.md)).
      Checked on a real Navidrome 0.65.0 (25 Dec, made-up accounts). Still to try **[PC]**: Last.fm and ListenBrainz with a real
      account, and which music apps take an app password.
    - 78k. Radio stations, and share links while sharing is on. (Could) **Built** (25 Dec): Settings > Music sources > Radio
      stations finds one on radio-browser.info (a free public list) or takes an address, and listens to the stream before it saves it
      (`sonomill/settings/ndradio.py`, `pages/radiostations.js`). Settings > People > Share links lists what people shared, with its
      last day, note, download switch and Remove (`sonomill/settings/ndshare.py`, `pages/sharelinks.js`); sharing stays off by default
      and nothing here switches it on. Checked on a real Navidrome 0.65.0 with made-up stations (25 Dec). Still to try **[PC]**: a
      search on the real radio-browser.info, and one station in a music app.
    - 78l. Navidrome's other plugins: on or off, who for, errors. (Could) **Built** (25 Dec): Settings > Navidrome > Other plugins
      (`sonomill/settings/ndplugins.py`, `pages/otherplugins.js`). Switching one on says first what it may do; its own form stays in
      Navidrome, and what is saved in it is never read out. Checked on a real Navidrome 0.65.0 with two made-up plugins, one of them
      broken. Still to try **[PC]**: a plugin somebody really uses.
    - 78m. Change 15 of Navidrome's server settings from Sonomill, with a restart and an automatic way back. (Could) **Built**
      (25 Dec): Settings > Navidrome > Change Navidrome's settings (`sonomill/settings/ndchange.py`, `ndfile.py`,
      `pages/navidromechange.js`). One save is one restart. A value Navidrome can't start with, one it doesn't take, a Docker that
      refuses and a change that is cut off all end with the old file back and Navidrome answering, tried on a real 0.65.0 and, on
      GitHub, on its own Docker image. It works where Sonomill runs beside Navidrome's container; everywhere else (Sonomill in
      Docker, a Navidrome that is a Windows or Linux service) the same form gives the lines to paste. Still to try **[PC]**: one
      change on the owner's server.
    - 78n. Get started, docs, screenshots and the website follow the new menu. (Should) **Built** (24 Dec) for Get started,
      the docs, the website's guides and the messages; `tests/test_menu_names.py` fails when one of them names a row or tab
      that isn't there. *25 Dec:* new pictures on the website and the README, and its settings map is the 15 rows
      (`tests/test_website_pictures.py`). Still open: the check with two or three people finding eight things **[owner]**.
    Done when an admin can run the server for a month without opening Navidrome's settings, transcoding aside.

**Theme G. Updates and releases**

29. Update notifications (weekly GitHub Releases check, dashboard row and popup, ntfy) and versioned images on GHCR.
    (Should) **Notifications built** (14 Dec, `updatecheck.py`, Settings > Updates with the Stable or Beta channel).
    **Images built** (16 Dec, `.github/workflows/images.yml`): each release has its image at ghcr.io/1maginated/sonomill, in public.
30. Auto-update in the admin dashboard (approved by the owner 13 Dec), now with **two channels** (owner, 14 Dec): Stable
    follows tagged releases (patch only by default); Beta follows pre-releases cut from `main` for people who want every
    change early. Both take a backup first, run in a maintenance window, check health afterwards and roll back by
    themselves, with an ntfy message either way. A separate updater does the work, never the web app. Moves the owner's
    server from `main` to a channel. Needs 29 and one patch release first. (Should, raised from Could)
    **Built** (14 Dec, `updater.py`, `contrib/windows/Register-UpdaterTask.ps1`, Settings > Updates). Going
    back from Beta to Stable is a downgrade and stays a manual step for now.
    15 Dec: switching to Stable keeps the Beta until the matching release comes out, and Settings > Updates now names that
    release; no automatic downgrade, since an older version may not read what a newer one changed.
    **Done 15 Dec:** v0.3.0 released (PR #195); Beta pre-releases cut from every green merge to `main` and installed by
    the updater in its window (PR #196, owner's yes); the owner's server runs v0.3.0 on Beta with auto-install.

45. Packaged installs report version 0.0.0 (bug, found 15 Dec by the item 44 fresh install): `updatecheck.installed()`
    reads `sonomill/__init__.py`, which `sonomill/home.py` never copies into the home folder, so every Docker and pipx
    install shows "Sonomill 0.2.0 is out. You have 0.0.0." on its first open. The owner's git checkout is not affected.
    Very easy and it makes a stranger's first screen wrong, so it goes first, on its own PR, tests first. (Must)
    **Built** (PR #185).
47. Install now shows its progress (owner's first Install now, 15 Dec): the button only queued a request for the
    updater's next 15-minute run, so after a reload the page still showed the old version and nothing said an install
    was waiting. Now it starts the updater task at once on Windows, and Settings > Updates shows "queued, starts by" and
    then "Installing" until the run ends; the popup stays away meanwhile. (Should) **Built** (15 Dec, cloud queue).
    47b. The backup before an update shows that it is working (seen on the owner's server, 22 Dec 2026: on a busy PC the
         backup step took minutes instead of seconds, and Settings > Updates showed nothing in that time, so it looked
         stuck). Show the step it is on, since when, and the backup's own progress, and say when a step takes much longer
         than last time and that this is fine. (Could)
         **Built** (22 Dec): Settings > Updates names the step it is on, since when and how long it took last time; the
         backup shows what it does and its percent; a step far over its usual time says so. One real update on the server
         **[PC]** (the update after the one that brings this, since the installed updater runs the install).
46. `update-check.json` is tracked in git and copied into every new home (found 15 Dec, same kind as
    `password-resets.json`): untrack it, add it to `home.py`'s skip list, keep the server's own copy. (Should)
    **Built** (PR #186).

**Theme H. Security and dependencies**

25. 25a **Built** (PR #142); Actions pinned to commit SHAs with their versions as comments (DEP-10) on 14 Dec 2026.
    25b. **[PC]**: pin the MERT model revision (SEC-14), pin the AudioMuse image (SEC-15 = DEP-04), Debian 13 base image
         test (DEP-02), Python 3.13 and yt-dlp updates on Windows (DEP-03, DEP-05), image and plugin bumps with the next
         Docker test (DEP-07, DEP-08). (Should)
         *2 Jan 2027:* MERT and CLAP stay the version the computer has (`sonomill/audio/kept.py`), without anybody having to look it up.
         SEC-14 is closed once `python -m sonomill.audio.kept` names both on the server **[PC]**.
    25c. **[owner]**: turn on Dependabot alerts (DEP-01, repo settings); decide on the six old Navidrome database copies
         (SEC-11; deleting can't be undone). (Should)
56. Two-step sign-in (added 17 Dec): an optional second step at sign-in for admin and listener accounts. Done when an
    admin can turn it on for their own account. (Could)
    **Built** (21 Dec, PR #335): any account turns it on for itself on the You page (an authenticator app code after
    the password, ten one-time recovery codes; QR code drawn in the browser). It covers the listener page and the Admin
    tab; the music apps keep the password alone, since Navidrome has no second step. A lost phone: `python -m
    sonoweb.twostep off USERNAME` on the server. Design: docs/designs/two-step-56.md (later: who has it on, under
    Listeners > Access; a switch to require it for admins; passkeys). Browser check with a real app **[PC]**.
    **Built** (22 Dec, PR #350): Listeners > Access shows who has it on, turns it off for a lost phone, and can require
    it for admins (off by default). Passkeys stay an idea (2 Jan: not worth it
    now, a sign-in already lasts and the code is only asked on a new browser and network). Browser check **[PC]**.
    **Built** (26 Dec): a code only when both the browser and the network are new for the account, with the number of days in
    Settings > Sign-in and security (0 = every time). Check on the real server that Funnel names the visitor **[PC]**.

**Theme I. Brand and launch**

31. Brand review and repo-root cleanup **[owner]**: lead with the result, keep one "built on yt-dlp" line, AI-help note
    near the top of the README, scripts out of the root. Before the relaunch post (G4). (Should)
    31b. Repo root cleanup, raised to next in the cloud queue (owner's notes, 19 Dec: "ruining our first impression").
         115 Python files still sit in the root. They move into `sonomill/` one area per PR, the way audio, tags,
         covers, lyrics and ops already did: each keeps a few-line stand-in at its old path, because the server's
         tasks, run-digest.ps1 and habits run them by path. The stand-ins go together after the next stable release
         (owner's yes, Dec). Order: listening and taste, mixes and radio, discovery, AI and models, Worker, users and
         accounts, then the rest. Done when the root holds only the entry points, config examples and docs. (Must)
         *Area 1 built 19 Dec:* listening and taste (10 scripts) in `sonomill/listening/`. The `taste_layer` folder
         and the mixes area wait: mixes needs a clean nightly with PR #253 installed first.
         *Area 2 built 19 Dec:* discovery and recommendations (6 scripts) in `sonomill/discovery/`; discovery.py is
         `sonomill.discovery.engine`. Code that started them by file now runs the module.
         *Area 3 built 19 Dec:* AI and models (7 scripts) in `sonomill/models/`: localmodels.py is `local`,
         model_presets.py `presets`, models.py `extras`, model-compare.py `compare`, plus lmgate, lmroom and lmwake.
         *Area 4 built 20 Dec:* the Worker, server side (9 scripts) in `sonomill/worker/`: laptop_switch.py is
         `switch`, laptop_ctl.py `client`, laptop_llm.py `llm`, worker_self.py `window`, and worker_settings, _rules,
         _free, _pairing and _version drop their prefix. The Worker computer's own files stay in `worker/`. Check that
         pairing and the Worker window still work on the server right after it installs **[PC]**.
         *Area 5 built 22 Dec:* listeners' accounts and libraries (6 scripts) in `sonomill/accounts/`: users-admin.py is
         `admin`, set-nd-login.py `set_login`, ndlogin.py `login`, nd_admin.py `navidrome`, listener_library.py `library`
         and shared_collections.py `shared`. users.py, the registry every part reads, moves with the last area.
         *Area 6 built 22 Dec:* mixes, Radio and the brain (10 scripts) in `sonomill/mixes/`: daily-mixes.py is `daily`,
         mixplan.py `plan`, mixrefresh.py `refresh`, mixlist.py `video_mixes`, brainreg.py `brain_lists`, nsp-pool.py
         `owner_pool`, and freshness, brain, radio and brain_radio keep their names; songid.py is `sonomill.tags.songid`.
         The original server runs its own copy of daily-mixes.py from its music folder, which imports these by their old
         names, so these stand-ins (and shared_collections.py) also work when imported. That copy misses every later
         change to the mixes. *Done 22 Dec, with the owner's yes:* the stand-in took its place, and two real runs worked
         for the owner and both listeners, so the mixes follow the app from now on. Its sync.ps1, playlist.ps1,
         prune-removed.py and task-wrapper.ps1 are still copies of their own, so the old names keep working.
         *Area 7, the rest, in small steps from 22 Dec.* Step 1: the song vectors (embed-songs, embed-opening and embed-compare)
         in `sonomill/audio/`, and calibrate, flow, playlistbox and skew-report in `sonomill/mixes/`. From here on every
         stand-in also works when it is imported by its old name. Step 2: seven upkeep scripts (feedhealth, diskguard,
         publicpath and the like) in `sonomill/ops/`, and lint-userid in `tools/`. Step 3: sync, sources, extsources and
         prune-removed in the new `sonomill/fetch/`. Step 4: digest in `sonomill/listening/`, activity_tags in
         `sonomill/tags/`, admin_setup in `sonomill/settings/`, and audiomuse_client (now `audiomuse`) and audiomuse_setup
         in `sonomill/mixes/`. Step 5: the scheduler in `sonomill/ops/`; Docker and `sonomill run` still start it by its
         old name. Step 6, the parts every script reads, goes to the new `sonomill/core/`: durable, config_lock, dbsnap,
         safepath, songkey and sonokeys (#390), then users and ndread. That was the last one: the root holds only entry
         points, stand-ins, config examples and docs. *22 Dec, the owner's word:* the 45 stand-ins nothing starts any more go
         now; the 65 that a Windows script, a schedule, an older script copy, a guide or a server's own script uses by path
         go after the next stable release (tests/test_root_files.py names each caller). *24 Dec, after 0.4.0:* Sonomill's own
         Windows scripts start the modules, and the owner's own tasks and scripts were moved to them the same
         day. **Built** (24 Dec): 44 of the 65 are gone. 21 stay, because something an update can't reach, or the app's own
         start command, uses them by name (tests/test_root_files.py says which for each).
         sonopaths.py and setup.py stay in the root, and so do updater.py and updatecheck.py on purpose: the updater must be
         able to start and roll back whatever state the package is in.
    31c. Website review (owner's notes, 19 Dec): the hero line reads as a wall of text, so cut it to one short line
         with the rest below; replace the screenshots the owner pointed at with designed, lightly animated cards.
         Same site design and tokens, no new colours. (Should)
         *README part built 19 Dec:* the owner picked the README's three screenshots; they are now one designed
         banner (`docs/media/sonomill-banner.webp`, drawn by `design-system/scripts/readme-banner/banner.py`).
         *Hero line built 22 Dec* (PR #354): "The Navidrome companion." on two lines. The owner's pictures (22 Dec)
         show that the screenshots pointed at were the README's three, so with the banner above 31c is built. Browser
         check of the hero **[PC]**.
11. Promo video, set aside by the owner on 23 Dec, to do later as a project of its own (PR #127). G4 launch waits for 31
    and 11.
48. Existing music libraries (owner, 16 Dec: "a section for users who already have music"). Today Mixes, genres and
    the tag jobs read MP3s only, cover and tag jobs touch only songs Sonomill added, and listeners can't share one
    library. Plan for approval, 17 Dec: [designs/existing-libraries-48.md](designs/existing-libraries-48.md) (one song
    key for every file, all formats, an opt-in switch for writing tags into the owner's own files, a shared
    collection). 48b, per-format tag fields, is built first because it changes nothing by itself. (Should)
    Owner's answers, 17 Dec: key songs by path (yes); the switch for writing tags into the owner's own files is off by
    default and offered in Get started; shared collections are highly configurable (the admin picks people one by one
    and chooses whether a collection reaches their mixes). **Built:** 48b tag formats (PR #243); 48a step 1, one song key
    (PR #245) and every format in Daily Mixes, the tag jobs, ReplayGain and the sound data (PRs #250, #255, #256, #257); 48d
    shared collections, with a mix choice per person and an optional playlist (PRs #246, #248, #249); and 48c, the switch
    for writing into the owner's own files (PRs #252, #258).
    48e. Recognise songs by their sound (added 17 Dec): identify a song from its audio with AcoustID, as beets and
         Picard do, then fill its tags from MusicBrainz. Helps most with brought-in libraries whose tags are wrong or
         missing. Done when a song with no tags gets the right artist, title and album. (Should)
         **Step 1 built** (18 Dec): `python -m sonomill.tags.soundid scan` lists suggested tags for songs whose title
         or artist is missing or a placeholder (needs fpcalc and a free AcoustID key in Services & keys); it writes no
         song. **Step 2 built** (19 Dec): Library > Recognise lists the matches next to what each file says, writes
         the title, artist and album you tick (after asking; only where the 48c switch allows, and only into files
         unchanged since the scan), with Undo and Dismiss. Browser check and a run on real files **[PC]**.
         *22 Dec:* "505" was offered as "Red Right Hand" as if it were sure. AcoustID's score only says that the sound
         fits a fingerprint someone sent in, not that its title is right. A match that the file's own title or artist
         speaks against, or that AcoustID also knows under another title, is now marked "Listen first" and left out of
         Tick all. **[PC]**: the marks on that song, on a phone and a desktop.
    48f. Duplicates and library health report (added 17 Dec): one page listing the same song twice, missing covers,
         broken files and songs with no genre, each with a fix or ignore. Uses 48a's path keys. Done when every
         duplicate and broken file shows once, with a fix. (Should)
         **Built:** step 1 (18 Dec), the read-only report `sonomill/ops/library_health.py`
         (docs/designs/library-health-48f.md). Step 2 (18 Dec): the Library > Health page, with Scan now, Ignore and
         Show again; nothing on it changes a song. Step 3a (18 Dec): Keep this one on copies of the same audio moves
         the other copies out of the library to a duplicates quarantine after asking, with Undo. Step 3b part 1
         (19 Dec): Try the genre again on a No genre song, after asking, puts it back on the nightly genre pass. Step 3b
         part 2 (20 Dec): Download again on a broken YouTube song, after asking, has the repair pass fetch a fresh copy
         at once and swap it in only once it plays. Step 3b part 3 (20 Dec): Find a cover on a No cover song looks
         it up on MusicBrainz and the Cover Art Archive and shows the picture; Use this cover writes it into the file
         after asking, with Undo. Browser check and a look-up against the real services **[PC]**.
    48g. Rename and sort files, opt-in (added 17 Dec): tidy folder and file names from the tags. Off by default, with a
         preview first and an undo, offered in Get started next to the 48c switch. Done when the preview matches the
         result and undo puts every name back. (Could)
         **Built:** step 1 (18 Dec), the read-only preview `sonomill/ops/rename_plan.py`
         (docs/designs/rename-48g.md). Step 2 (18 Dec): renamed songs keep their key (`songkey` pins). Step 3 (18 Dec):
         Library > Tidy names, with a layout, the preview, Rename (asks first, needs the 48c switch) and Undo last
         rename. Step 4 (19 Dec): Get started offers it right after the 48c switch, as a recommended step that only
         asks for a look while the switch is on. **Done** (browser check **[PC]**).
    48h. Covers for songs Sonomill didn't add (Could, later). Called 48e in the 17 Dec plan; renamed when 48e above was
         added.
         **Built** (22 Dec), on Library > File check's No cover list, where Find a cover already did one song at a time:
         "Find covers" looks up the whole list in the background (songs of one album share its cover), the pictures show in
         the rows, and "Use the covers found" writes them after asking, with one Undo for all. Songs Sonomill didn't add
         need 48c's switch, as before. Browser check and a real brought-along library **[PC]**.
    48i. Video mixes as their own kind of song (owner's notes doc, 18 Dec). A compilation video (one file, many songs)
         gets a Mix label and a "YouTube mixes" list of its own, and each listener chooses whether mixes reach their
         Daily mixes (never, in the mixes list only, or mixed in), the same kind of choice as 48d's.
         Today: `mix_detect.py` only writes a read-only report from title words, length and silence gaps (PL-02), and
         browser listens already count each chapter of a mix as its own song (`ytlistens.py`). `sync.ps1` downloads with
         yt-dlp's `--embed-metadata`, which by yt-dlp's own help also embeds a video's chapters; whether the MP3s on the
         server really carry chapter frames is a server check after 21 Dec.
         How others do it: Plex, Jellyfin and Emby read CUE sheets and chapters to show one file as several tracks;
         Navidrome and most Subsonic apps show one file as one song; yt-dlp can also split a video by chapter
         (`--split-chapters`), which cuts the transitions a DJ mix is made of.
         Plan: (1) read a file's chapters (ID3 CHAP frames, or yt-dlp's chapter list at download) and make "has chapters"
         the strongest mix signal, ahead of words, length and gaps; (2) apply the label and the list, with the owner's
         yes before any tag is written (48c's switch for songs Sonomill didn't add); (3) match each chapter's title to a
         song, as browser listens do, so a mix counts toward the songs in it for taste and recommendations, and offer a
         chapter's song to Discovery as a single; (4) with 48e, fingerprint each chapter, or each part between silence
         gaps when a mix has no chapters, to name songs whose chapter titles are vague. Keep the file whole by default.
         Done when a chaptered mix is labelled without anyone's help, shows in the mixes list, and each listener's
         choice decides whether it reaches their Daily mixes. (Should, after 48c and with 48e)
         **Built:** step 1 (18 Dec): `formats.chapters()` reads ID3 CHAP frames, Vorbis CHAPTERnnn comments and MP4
         chapters, and mix-detect classes any file of 6 min or more with 2 or more chapters as a mix (new chapters
         column). Step 2, the list and each listener's choice (18 Dec): files classed "mix" (never talk) are video mixes;
         each listener picks never, list (the default, as the owner chose) or mixed in, once on Home or any time in
         Preferences, and daily-mixes.py writes their "YouTube mixes" list and lets mixes into their Daily mixes only on
         "mixed in". Writing a Mix tag into the files waits for the owner's yes (48c's switch). Step 3 (22 Dec):
         `sonomill/listening/mixsongs.py` matches each chapter's title to a song in the listener's library by the browser
         listens' rules, and the chapters they heard (up to the player's stop point or the next song) count as plays of
         those songs for taste, recommendations, Radio and the mixes' replay weight. A named chapter that isn't in the
         library, heard on 2 days or 3 times, joins Discovery's list, five a week at most. Step 4 (22 Dec):
         `sonomill/tags/mixid.py` cuts a mix with no chapters at its silences and asks AcoustID about each part that no
         chapter names; Library > Recognise has "Songs inside your mixes" with a Listen to mixes button, and what it
         names counts like a named chapter. Only whole songs can be recognised, not ones a DJ cut or blended. Browser
         check and a run on the real mixes **[PC]** (needs fpcalc and both AcoustID keys). The nightly mix-detect reads
         every enabled listener's library since 22 Dec, so a mix only a listener holds is found too. Still open: a run
         against the real mixes on the server **[PC]** (`python -m sonomill.listening.mixsongs` shows what matched).
         Talk comes first (checked 18 Dec): a podcast or long talk video with chapters is classed as a mix too, but
         talkclass still judges it by sound (only a mix with mix words in its title counts as a music sign there), and
         step 2 takes talk out of the video mixes, so a talk file never reaches the mixes list or "mixed in". Step 3
         must keep that: a file talkclass calls talk, or the owner marks as talk in Library > Talk, gets no Mix label,
         and a Talk tab "song" answer doesn't bring a chaptered file into mixes.
51. Ship the Sonomill Bridge plugin (added 17 Dec): the Navidrome plugin prototype sends every player's plays to
    Sonomill and fills Navidrome's Instant Mix with Sonomill's similar songs. Finish it, test it on Navidrome 0.64 and
    up, and let the installer add it. Done when Instant Mix in any player uses Sonomill's picks. (Should)
    **Step 1 built** (18 Dec, cloud queue): the receiver answers the plugin's similar-songs URL on `/similar` (same
    token as `/plugin`) with Sonomill's sound vectors and tempo filter, by Navidrome song ID, for a song, an album, an
    artist (at most half by that artist) and Song Path. Answers stay inside the seed song's own Navidrome library.
    **Step 2 built** (21 Dec, PR #326): Settings > Navidrome plugin, and a later step in Get started. Connect copies the
    plugin into Navidrome's plugins folder, asks Navidrome to look again, sets both URLs and the receiver's token and
    switches it on, through Navidrome's own admin interface with no restart (checked against Navidrome 0.65.0). Docker
    mounts Navidrome's folder read-only into Sonomill, so there the admin copies the file first. Step 3 **[PC]**:
    Connect on the server, the agents line for Instant Mix in navidrome.toml, and checking which call AmpSonic's Instant
    Mix makes.
76. Better picks for similar songs (owner, 23 Dec 2026, on Instant Mix: "could use some better" similarity tuning; after
    0.4.0). First make sure the picks are Sonomill's (item 51). Today they are ranked by sound and tempo alone. Step 1: a
    score on data the server already has (are songs played close together or finished ranked above skipped ones), for
    today's picks. Step 2: try one thing at a time and keep it only when the score rises: genre overlap; slowed, sped-up
    and nightcore songs kept with their own kind; a limit per artist and per album; sung against instrumental; what this
    listener plays and skips together, inside the seed song's library. Radio uses the same scoring. (Should)
    **Step 1 built** (24 Dec, PR #452): `python -m sonomill.audio.similar_score`, which only reads. **Step 2 built** (24 Dec,
    PR #462): the score also tries nine ideas, each on its own. **Scored on the owner's listening** (24 Dec, 1,012 pairs of
    songs, 50 is chance): Instant Mix 57.2, "most played first" 58.4, too close to call. Strong genre overlap gained 1.7 and
    is **switched on**. What a listener plays together gained 0.2, but Instant Mix isn't told who is asking. Keeping slowed
    songs together lost 1.1 and sung with sung 0.9, so they stay off. Next: a small lift for songs the listener finishes
    often, tried by the score first, and the owner's ear on the same song as before **[PC]**.
    **Radio** (25 Dec): of everything that picks by likeness, only Daily - Radio looks for similar songs by sound and tempo
    alone; the other daily mixes and Discovery work with genres already. Radio can now count shared genres the way Instant
    Mix does. It is off (`GENRE` in `sonomill/mixes/radio.py`) until `python -m sonomill.mixes.radio_score` says it helps on
    real plays **[PC]**: that replays the last 30 days of Radio with and without it, and only reads. `python -m
    sonomill.mixes.radio --genre 1.5` prints today's list with it, to compare by ear.
90. A song you turned down in Discovery stays away, whichever upload it is (found 24 Dec 2026 on the owner's server: one
    song was removed on 21 December, a second upload of it is on trial, and a third was in the next week's preview). Songs
    are told apart by name and artist already (`sonomill/tags/songid.py`), so find out why these uploads weren't seen as the
    same song, then check a new pick against what was removed and what is on trial. Discovery's replay check has to score at
    least as well afterwards. (Should)
    **Built** (24 Dec, PR #479): the song's name was in Russian, and only Latin, Japanese and Chinese letters counted as words.
    Now every alphabet does. Next: the replay check again on the server **[PC]**.

**Theme J. Nightly jobs**

50. Nightly jobs that finish inside their hour (16 Dec: the Library Digest ran 70 minutes and Windows stopped it at its
    60-minute limit). **Built** (PR #241): an overall time budget for the nightly run, and lyrics matching saves as it
    goes. Raising the task's limit waits for the next server session **[PC]**. (Must)

**Theme K. More sources** (added 17 Dec)

75. Sonomill without a Last.fm key (22 Dec 2026). Since 1 December 2026 Last.fm answers read calls only for a key whose
    owner pays for Last.fm Pro (error 33); sending plays stays free. Three places read it: the weekly discovery's similar
    artists, a listener's Last.fm taste source, and the key's Test in Services & keys. (Must)
    **Built** (22 Dec): discovery asks Deezer's public catalogue (`sonomill/discovery/neighbours.py`), with Last.fm only
    as an extra for a Pro key; the Test, the key's help and the guides say what Last.fm wants. The taste source's message
    and once-a-week retry come with 42f. The first sign-in's listening history step and You > Taste sources put ListenBrainz
    first and offer Last.fm only where the server's key works: a read that Last.fm refuses, or answers, counts as the key's
    test. One weekly plan on a short week, and both screens on a phone **[PC]**.
52. Sync Spotify, Tidal, Apple Music and Deezer playlists: paste a playlist link; Sonomill reads only its track list,
    through each service's own interface and within its terms, finds each song through today's sources and keeps it in
    step like a YouTube playlist. Get started (44) offers it once built. Done when a Spotify playlist stays in step in
    Navidrome. (Should)
    **Step 1 built** (18 Dec): public Deezer playlists, matched to YouTube Music songs (`sonomill/ops/playlist_sync.py`).
    **Step 2 built** (23 Dec): Spotify playlists as a copy on YouTube Music that a free transfer service keeps in step, with
    the steps on the listener page and in Get started; no Premium and no key. A real Spotify account is untried. Step 3
    (Tidal, Apple Music) waits for the owner's answer in docs/designs/playlist-sync-52.md.
53. Follow an artist, get new releases: Sonomill checks MusicBrainz for new releases and fetches them, with an option to
    fill in the whole discography. Done when a new album from a followed artist arrives by itself. (Should)
    **Step 1 built** (18 Dec): follow by MusicBrainz id and list new albums, EPs and singles
    (`python -m sonomill.ops.follow`); plan in docs/designs/follow-artists-53.md. **Step 2 built** (19 Dec): Library >
    Following (follow by name with a namesake picker, the new-release list with Clear and Clear all, Check now) and a
    nightly step (run-digest.ps1 and the scheduler). **Step 3 built** (21 Dec, PR #327): "Get it" on a release that is
    out reads its track list from MusicBrainz, finds each song on YouTube Music and files it in the request queue as the
    owner's request, so the album arrives like any requested song. Browser check and a real album **[PC]**.
    **Step 4a built** (21 Dec, PR #333): "Get new releases by themselves" per followed artist (off by default): after
    each check, that artist's releases that are out and not in the library are got without a press, to Lidarr when its
    switch is on, the request queue otherwise, three a night at most. **Step 4b built** (21 Dec, PR #334): "Fill in a
    discography": the artist's studio albums counted on MusicBrainz, the admin confirms the count, then the ones not in
    the library are got the same way, 40 a fill. Browser check of both and one real artist overnight **[PC]**; then 53
    is done by the roadmap's own test.
    **Step 4c** (owner's notes, 21 Dec: "I should be able to choose which albums and songs I want, instead of just
    importing all"): Fill in a discography and Get it first show the albums, each with its songs, all ticked, and only
    the ticked ones are got; Lidarr's album monitoring and Plex's "choose tracks" work this way. The owner also asked
    whether an imported album's YouTube copies go: not yet, they stay next to it; 55 step 2 keeps the better copy and
    moves the plays and likes onto it. (Should)
    **Step 4c built** (22 Dec, PR #356): both show the albums with their songs to tick. Albums already here or already
    requested start unticked. With Lidarr on, albums go whole. Browser check **[PC]**.
54. Send album requests to Lidarr: for people who already run Lidarr, hand requests and followed artists to it instead
    of downloading inside Sonomill. Done when a request made in Sonomill shows up in Lidarr. (Could)
    **Step 1 built** (18 Dec): the Lidarr connection and a command line to add an artist or want one album
    (`python -m sonomill.ops.lidarr`); plan in docs/designs/lidarr-54.md.
    **Step 2 built** (19 Dec): Library > Following has "Get albums with Lidarr" (off by default, shown once Lidarr is set
    up); with it on, each new release has Get with Lidarr and shows what Lidarr is doing with it. Next: a check against
    a real Lidarr **[PC]**, then step 3, the owner's choice whether following an artist lets Lidarr get every new album.
84. Easy ways for anyone to link their music (owner, 23 Dec 2026: "things that the average person will use", for "somebody
    who's never self-hosted in their life"; after 0.4.0). Research on YouTube listening, sharing from a phone and Shazam,
    with steps counted: docs/designs/easy-links-84.md. One PR each, in this order:
    - 84a. A card that makes one YouTube playlist the inbox: save a song in YouTube, or press Add Song in TikTok, and it
      arrives. (Must)
      **The YouTube half built** 26 Dec: the steps are in the form under You > Your source playlists, and a playlist that is
      still private is told at once. Still to do: add one from a phone's Share, and the TikTok half, which waits for a
      check whether TikTok's playlist can be Unlisted **[owner]**.
    - 84b. Paste a YouTube, Spotify, Apple Music or Shazam link in Find and get the song. **Built** 24 Dec and tried
      with real links: YouTube, Apple Music and Shazam work, Spotify half of the time (84h). (Must)
    - 84c. The listener page installs as an app on Android and shows in its Share menu; needs HTTPS. **Built** 25 Dec.
      Still to do **[owner]**: install it on an Android phone and share one song from YouTube, Spotify and Shazam. (Should)
    - 84d. An iPhone Shortcut that does the same; needs somebody with an iPhone. (Should)
    - 84e. The listener page takes browser listens at its own address, so the admin publishes one address.
      **Built** 23 Dec with item 81. (Should)
    - 84f. A Connect button in Web Scrobbler, so nobody pastes an address or a code: ask its makers first **[owner]**. (Should)
    - 84g. Listening in Android's YouTube app, through an existing app: try it, then a guide **[PC]**. (Could)
    - 84h. More Spotify links found: 2 of 4 real ones worked on 24 Dec, because MusicBrainz doesn't list every link. Look for
      another open source that may be used this way (Spotify's own terms rule its answers out, see `sonoweb/songlink.py`),
      and until then let the "not found" answer lead straight to typing the song's name. (Should)
      **Built** 25 Dec: Wikidata is asked when MusicBrainz doesn't have the link, and "not found" has a button that empties
      the box to type in. Not tried with real links yet: the four from 24 Dec again, on the server **[PC]**.
    Shazam needs no step of its own: a press through 84c or 84d, and by itself through 52's Spotify copy.
    Done when somebody new to all this adds a song from YouTube, TikTok and Spotify on their own phone without help.
85. Sound data for every install (found 23 Dec 2026 while preparing 0.4.0). The Radio mix, the brain's lists, "New in your
    rotation", Sonomill's picks in Instant Mix, activity tags that find more songs, Discovery's sound check, "More like
    this" and the part of Taste sources that steers mixes all need the sound vectors, and only the first server has them: nothing in the default schedule, the Docker files or INSTALL.md makes
    them. **Step 0 built** (23 Dec): the nightly job no longer fails without them, and the pages and the website say it.
    First compare two ways: (a) an optional extra that installs the model's own Python (torch and transformers, a few GB)
    and a nightly step for new songs; (b) the sound data AudioMuse-AI already makes for people who run it. Measure on a
    computer without a graphics card, then build one. Done when a new install with the extra on gets a Radio mix. (Must)
    *Built 24 Dec 2026, a third way:* `sonomill/audio/sound_data.py` runs the audio half of the same CLAP model as an ONNX
    file with onnxruntime. Measured on 4 processor cores without a graphics card, with a file of the same shape: 0.5 to
    0.75 s a song, under 0.6 GB of memory, 66 MB installed plus the 118 MB model. Way (a) installed 5.9 GB on Linux; way (b)
    needs AudioMuse-AI's own three containers. MERT stays out: it is for non-commercial use only and
    needs PyTorch. A switch in Settings > AI models; hourly rounds; Discovery's sound check uses it too.
    **The real model file passed** on the server (24 Dec): 20 songs, all 1.0000 alike against the vectors there, 0.4 s a song
    on the processor. Next: the talk check's fixed word vectors, made once and shipped, so it works without
    PyTorch, and the two website guides at the next stable release.
86. The admin and listener pages, laid out by need (owner, 24 Dec 2026: "place things intentionally in the ui where people
    need them most"; merges after 0.4.0). Settings has its own item, 78. The research, the pages one by one and before and
    after pictures: docs/designs/layout-by-need-86.md. One PR each:
    - 86a. Restart and Stop first on System > Machines. **Built** 24 Dec (PR #442). (Must)
    - 86b. Listener page > You: playlists first, and clearing the starting picks asks. **Built** 24 Dec (PR #443). (Should)
    - 86c. A Library with no songs says what to do next. **Built** 24 Dec (PR #444). (Should)
    - 86d. The Library, System and Listeners menus in groups. The owner picked them on 24 Dec, with fonts and theme unchanged.
      **Built** 24 Dec (PR #446). (Should)
    - 86e. The groups on a phone, and a count beside Requests and Cover review. **Built** 24 Dec (PR #446). (Could)
    - 86g. A new admin lands on the setup guide after signing in, not on their own empty pages (owner's Docker test).
      **Built** 24 Dec (PR #447). (Should)
    - 86f. A look at all of it in a real browser **[PC]**. (Must) *25 Dec:* every admin page opened in a real browser in the cloud
      (WebKit, 375 and 1280 px, a new install with three made-up people): no sideways scroll, and the wrong names and words
      found on the way are fixed. The listener page the same way (PR #497), and the leftovers of both (PR #499). Still to do: a real
      phone, and the owner's own server with real data **[PC]**.
    Done when a new admin finds restart, a waiting request and the covers to review without searching.
55. Quality upgrades: when a better copy of a song turns up (higher bitrate or lossless), swap it in and keep its play
    counts, likes and playlists. Done when an upgraded song keeps its history. (Could)
    **Step 1 built** (21 Dec, PR #336): Library > Health's "Same song in two files" lists each file's quality and names
    the clearly better copy. Next: step 2, the swap with history kept, after checking Navidrome 0.65's move detection
    across an extension change on a real Navidrome (plan in docs/designs/quality-upgrades-55.md). Step 2 also answers the
    owner's question of 21 Dec: when an album is imported (53 step 4b/4c), its YouTube copies are swapped for the
    better files, not left beside them.
    **Step 2 built** (22 Dec, PR #349): "Use the better copy" on Library > File check puts the better copy in the other
    one's place, so plays, likes, playlists and the cover stay, with an Undo. It is a press per song; an import doesn't
    swap by itself. The swap and its Undo were tried on beta 43 (22 Dec) and the main library was right at once.
    *Built 22 Dec* (PR #377): a swap, a rename and the Undo of either reach the listeners' own libraries and the shared
    collections right away. One swap and its Undo with a listener's app open **[PC]**.
    **Step 3 built** (25 Dec): "Better copies by themselves" on Library > File check, off by default: at night an album's
    version takes the place of the YouTube copy Sonomill added, when both sound the same from start to end. A list first, 10 a
    night, Undo for a song or a night. The list on a real library, then one night and its Undo **[PC]**.
81. Songs you play on YouTube, easy to find on a new install (owner, 23 Dec 2026: "how to set up the browser listens"
    made apparent to someone who just installed Sonomill). **Built** (23 Dec): every listener has the steps and their own
    details on their page, Get started has a step for it, and the listener page takes the plays itself, so no second
    address has to be opened. To check with a real browser and Web Scrobbler **[PC]**. (Must)
80. Three integrations as ideas (owner, 23 Dec 2026: yes to the roadmap; after 0.4.0). None is researched yet.
    a) iPhone Shortcuts start a mix, for instance on arriving at the gym; works best with a player.
    b) AniList as a taste source beside MyAnimeList (42c). **Built** 26 Dec: the public list by user name, and no key needed.
       To check with a real AniList name on the server **[PC]**.
    c) A Discord status that shows what you're playing. (Could) *2 Jan: not worth building.* Discord lets only an app on the
       listener's own computer set a status. Navidrome's Discord plugins get round that with each listener's own Discord
       token, which their own README says may break Discord's terms, so Sonomill shouldn't ask people for one.
82. Release Radar (owner, 23 Dec 2026: "a playlist called like Release Radar that maybe encapsulates all the new songs by
    artists that you listen to"; after 0.4.0). A playlist for each listener with new releases by the artists they play,
    in any music app. It can be switched off, since the songs take storage. It builds on item 53, which already follows
    artists by hand, lists their releases and gets them, but only on the admin side and with no playlist. Needed: the
    artists come from each listener's own plays, a limit on songs and storage, and a rule for when old ones leave. It
    needs no player of our own. Done when a new song by an artist a listener plays shows up there by itself. (Should)
    **Built** 25 Dec (docs/designs/release-radar-82.md, `sonoweb/radar.py`). 28 Dec: two dry runs on the real server found no
    songs, because YouTube Music isn't offered in its country and shows no releases there. Deezer's public catalogue is asked
    next now (`sonoweb/deezer.py`), and a busy MusicBrainz gets more tries. Left: a dry run and one night there **[PC]**.
83. Wrapped (owner, 23 Dec 2026: "our own version", with trends "even deeper"; after 0.4.0). Each listener's own look back
    at their year, maybe every six months too, and a smaller one each month. It builds on the "so far" month card on the
    listener page's Home, which already counts plays, time, new songs, comebacks and the artist who climbed most. Needed:
    a finished month kept to look back at, the year's trends, and a page to go through them. Only the listener sees
    theirs. It needs no player of our own. Done when a listener can open last month and their year. (Should)
    **Built** 25 Dec as "Look back" (docs/designs/look-back-83.md): year, half year and month, with a playlist of the top
    songs and a picture to save. To check on the real server **[PC]**: that the first night keeps the plays, and the page itself.
    83b. **Built** 25 Dec: the year as a click-through of moving cards, from a banner on top of Home in a season the admin
    sets (docs/designs/look-back-story-83b.md). To check on the real server **[PC]**: real covers, and how smooth it is on a phone.
    83c. **Built** 25 Dec: plays from elsewhere (Spotify's and Google's own files, and ListenBrainz) in one store that the look
    back, the story, Home's numbers and the mixes all read, each play counted once (docs/designs/plays-elsewhere-83c.md). To
    check **[PC]**: a real file from Spotify and from Google, and a real ListenBrainz account.
    83d. **Built** 25 Dec: a story for a month, a half year and all time, and all time on the look back page
    (docs/designs/look-back-more-83d.md). To check **[PC]**: a real month, and the card on Home on the first days of January.
57. Not planned yet **[owner]**: Soulseek, torrents or Usenet inside Sonomill (copyright risk on every server that runs
    it; Lidarr in 54 covers it for people who choose it), podcasts (Audiobookshelf suits them) and a phone app of its own
    (Navidrome's players already cover phones). The owner says keep out or plan it.

**Theme L. A player of its own** (added 23 Dec, after 0.4.0)

79. A browser player: one endless station, then a Home made of the listener's own data. The owner said yes on 23 Dec to a
    listening test first, and on 29 Dec to start building before it. So the station begins with songs in the listener's own
    library, and new songs join it after the test. Plan, research, the test and its limits: docs/designs/browser-player-79.md.
    - 79a. Better new songs: places of their own, seeds from each taste, the Mixes' agreement before sound, one filter, and
      a replay check. Worth having without a player. **Built** 24 Dec. The replay check ran on the owner's server the same day:
      28 of the songs taken up in the hidden four weeks were among the candidates, 10 of them in the recipe's top 20 against 9 in
      the Mixes' own order (3.6 by chance), so the recipe stays, with a narrow lead. (Must)
    - 79b. The blind test page, off by default. **Built** 25 Dec: Settings > Mixes and Discovery > Blind listening test. How it
      works is in the plan under "As built". Still to do **[PC]**: save one real YouTube Mix page and see that it is read, since
      YouTube can't be reached from the computer it was built on. (Must)
    - 79c. **Gate for new songs in the station:** the listening test, up to three sittings of about 40 minutes **[owner]**. Go,
      stop and in-between limits are fixed in the plan.
    - 79d. The station, from songs the listener has: playing full songs, picking the next one, a sign-in that lasts, then the
      player itself, behind an admin setting that starts off. Each listener chooses at the first sign-in whether their page is
      also a player or only manages their library, and can change it later. **Second gate:** four weeks of real use. Picking is
      built (30 Dec) and starts on a simple rule; `station_score.py` decides on the server if the fuller recipe is better **[PC]**.
      The bar, queue, full view and station card are built too (30 Dec), off until the admin switches the player on.
      (Should)
    - 79e. Home's rows, from the mixes and lists there are, and the whole dash laid out as one app for playing and managing:
      Home, Find, Library, You. The plan lists where every card goes. **Built** (31 Dec): twelve kinds of rows, each can be hidden. Hits across
      all listeners wait for a yes from the owner. (Should)
    - 79h. What the owner missed on the first try (31 Dec), one pull request each: ten seconds back and on, volume, shuffle, repeat,
      the whole queue and songs that fit after a single song; then the look and motion of the full view, then chapters of a
      mix on the progress bar (all built 31 Dec); then the player on the website. (Should)
    - 79i. What other players have, in this order: sort Up next, Play last and what played before (**built** 1 Jan 2027); words that move along (**built** 1 Jan 2027); even
      loudness (**built** 1 Jan 2027); take back Not for me (**built** 1 Jan 2027); the queue on another device (**built** 1 Jan 2027); songs kept on the device (not for now, reason in the plan); speed (**built** 1 Jan 2027).
      The list, the reasons and what is left out are in the plan. (Should for the first four, Could for the rest)
    - 79f. On a taskbar or a home screen, opening like an app (owner, 2 Jan 2027: "launched directly from the homescreen"): an offer on Home and You for
      Windows, Mac, Linux, Android, iPhone and iPad, one window, shortcuts on its icon. **Built** 2 Jan 2027. Left **[owner]**: add it on a real
      iPhone and on Windows. (Should)
    - 79g. Android, only if the player is used daily **[owner]**. (Could)
    - 79j. Popular here: a row of what this server's listeners play most, counting only those who agree, once four do. Planned (31 Dec) in
      docs/designs/hits-79j.md, with the choices that are the owner's **[owner]**. First a count on the server **[PC]**. (Could)
    - 79k. Photos of artists wherever the listener page shows one (`sonoweb/photos.py`), from Deezer once a song proves who it is, then
      from the artist's own YouTube channel. **Built** 1 Jan 2027. Left **[PC]**: how many artists on the real library get one.
    Done when the owner's normal listening at the computer happens in it.

**Cloud queue, in order (14 Dec):** 35 personal removal, 27 forgot password, 40 Find page "Add to", 29 update
notifications, 30 auto-update with channels, 41a schedule screen, 37 Worker pairing, 39 alert choices, 38 light preset,
28 mixes, 41b to 41e, 25a's SHA pins, 26 (after the owner's yes). Added 15 Dec: 45, 46, then 44a to 44d (the owner said yes to
the plan on 15 Dec). Theme A runs whenever the owner's PC is free.

**Ideas (not scheduled)**

I1. Overnight code auditor on a local model. Owner's idea (8 Dec), for development only; see the note below. (Could)

### Note on I1: can a local model audit the code overnight?

Honest answer, 8 Dec 2026: possible, but it would be noisy, and cheaper tools catch more of the same bugs first.

- **Context.** The repo is about 3.5 MB of code (roughly a million tokens). The server and laptop models (Qwen4-35B-A3B
  class) work well up to about 32K to 64K tokens on this hardware, so the model can never see the whole app at once. It
  has to go file by file: one file, plus the files it imports, plus a short brief (CLAUDE.md, the doc for that area,
  the relevant tests). Bugs that live between files (a setting written in one place and read wrongly in another, which is
  what most of BUG-01..13 were) are the ones it would miss.
- **Quality.** Mid-size local models flag plenty of things that are not bugs. Expect most findings to be false alarms,
  so someone still has to check each one, which is the work it was meant to save.
- **Timing.** The server's AI jobs already run at night; an auditor would compete with them for the GPU. The Sonomill
  Worker laptop is the better place, using the Worker's active-hours rules.

What to do first, in order of value for effort:

1. **CodeQL** (GitHub code scanning, free for public repos): Settings > Code security > Code scanning > Default setup.
   One click, scans Python and JavaScript on every PR.
   **Done 9 Dec** as a workflow in the repo (`.github/workflows/codeql.yml`, advanced setup; leave Default setup off).
2. **A linter in CI**: `ruff` with only bug-finding rules (unused names, undefined names, likely mistakes), added to
   `tests.yml`. Deterministic, no false-alarm flood.
   **Done 9 Dec** (`lint` job in `tests.yml`, rules E9, F63, F7, F82). Its first run found a real crash: `embed-opening.py`
   used `_sp` before assignment in `load_compare()`.
3. **A scheduled Claude review**: a weekly Claude Code run on the week's merged PRs, writing a findings list, the same as
   the G1 audit. Strongest at bugs between files, costs plan usage.
4. **Then, as an experiment**, the local auditor: nightly on the Worker laptop, only on files changed that day, writing
   a report into the dashboard. Keep it only if, after two weeks, at least a third of its findings turn out to be real.

## Vault practices by phase

Added 7 Dec 2026 after the owner asked for the Claude-tips vault (PR #33) to shape design and development, not only
security. The general rules are in [`HOW-WE-BUILD.md`](HOW-WE-BUILD.md); this table says what each roadmap item must
use. Security items from the same vault are tracked in the 7 Dec security audit (SEC-01..12) and are not repeated here.

### Phase 1

| Item | How it is built (vault tip, tool) | Done when |
|---|---|---|
| 3 Missing scheduled scripts (TODO-02, TODO-03) | Failing test first (`tdd`): a test that every script named in `schedule.default.json` exists in the repo. Then commit `lyrics-sync.ps1` and `speed-tiers.py`. | the schedule test passes on Windows and Ubuntu CI |
| 4 Community standards (TODO-11) | PR template asks "skills used" and "how verified" (playbook 1.1, V17). Issue templates for bug, feature, design feedback. Add Dependabot (hole 18). Copy through `humanizer`. | GitHub community profile 100% |
| 4a VAULT-01 `CLAUDE.md` + build guide (*proposed*) | Short root `CLAUDE.md` pointing to `HOW-WE-BUILD.md`, `ROADMAP.md`, `dashboard/DESIGN.md`, test command, owner rules (V17 "one place every agent reads"). | merged; threads cite it |
| 4b VAULT-02 Repo hooks (*proposed*) | Run `claude-automation-recommender` once (TOOL-15), then pick by hand: run tests before a commit, refuse `*.bak-*` files in served folders, refuse starting Docker from a shell. Needs owner OK (config change). | **Built (PR for VAULT-02):** `.claude/settings.json` + `.claude/hooks/guard.py`, tests in `tests/test_claude_hooks.py`. The recommender only runs on the server PC, so the three hooks named here were built directly. |

### Phase 2

| Item | How it is built | Done when |
|---|---|---|
| 5 Model audit (TODO-12) | Measure first (V07): fixed test sets per job (tagging, artist lookup, playlist box, covers); same inputs for old and new model; record accuracy and time. Big model plans, small model works, a check verifies (V17). | a results table in the PR, not an opinion |
| 6 One helper (TODO-08) and 7 Sonomill Worker (TODO-09) | Spec before code: brainstorm, `PLAN.md`, a clarify batch for the owner (one helper or two, profiles, active hours, pause, token scope), then **Claudex Loop** so Codex attacks the plan before code (TOOL-14). Admin > Settings controls follow the UI rules below. | plan approved by owner, then tests for each gate rule |
| 8 Hardware table (TODO-10) | Numbers come from the model-audit runs, not estimates. Add a "promo/video render" row (laptop GPU). Table uses tabular numbers on the site. | INSTALL.md and site show the same table |

### Phase 3

| Item | How it is built | Done when |
|---|---|---|
| 9 Design system (TODO-13) | Brand work stays in its own thread (Oto Press). This roadmap only asks that the result is written as `design-system/DESIGN.md` in the DESIGN.md format (Colors, Type, Spacing, Radius, Shadow, Components; TOOL-03), colours defined in OKLCH, and that the existing Liquid Glass rules are kept and limited to cards, nav bars and buttons (S2). | any agent can be told "use `design-system/DESIGN.md`". **Written 11 Dec:** `design-system/DESIGN.md` from the current tokens (front matter with OKLCH colours, type, radius and spacing; `tests/test_design_md.py` fails on drift). The Oto Press palette change, when it lands, updates `tokens.css` and this file together. |
| 10 Website rebuild (TODO-14) | Taste Skill dials, then build: giant-type hero and a bento grid of features (S2), a draggable before/after cover slider, tag chips with tabular counts, a karaoke-style lyrics line, a masked-edge carousel of daily mixes (V06), real screenshots only (V29). Motion with GSAP + ScrollTrigger via the repo's `gsap-skills`, reveals run once, `prefers-reduced-motion` honoured. Pre-launch gate (playbook 2.7): privacy note, custom 404, alt text, contrast, load-speed check, one call to action ("Install on your server"). Audit: unslop, Impeccable `/audit`, `web-design-guidelines`. | gate list ticked in the PR with screenshots |
| 11 Promo video (TODO-15) | `saas-animation` brief, numbered storyboard table (V16) for owner approval, beats modelled on V28 (messy rip, cover before/after, tags fill in, lyrics, mixes, dashboard, logo), built in HyperFrames, rendered on the laptop, checked with `video-perception`. Cut-downs from the same edit: the 15 second loop and the README GIF with `social-media-skills:short-form-video-script` and `youtube-shorts` (hook in the first 2 seconds, readable without sound). | owner approves the storyboard, then the cut and its two cut-downs |
| 11a VAULT-03 UI quality pass (*proposed*) | Brand-neutral, so it can start now. Run unslop + Impeccable `/audit` + `web-design-guidelines` on the dashboard, listener page (`sonoweb/static`) and Admin tab, then fix layout and detail findings only (no colour or logo changes). Known from a 7 Dec scan: the listener page has no skeleton loaders, no undo toasts, no `100dvh`, no `text-wrap: balance`; `dashboard/static/cover-audit.html` uses `100vh`; six test pages (`dashboard/static/app/_check*.html`, `_mock-ui01.html`) are committed and served (old pages, hole 13). | before/after screenshots at 375 px and desktop, both themes. **First pass built (VAULT-03 PR):** six test pages no longer committed or served, `100dvh` in cover-audit, balanced headings on site, listener page and dashboard, 44 px tap targets for site nav (touch) and the cover-audit filter. **11 Dec:** skeleton loaders on Home, Mixes, You and genre lists, and an Undo toast for deleting a box playlist (listener PR). Still open: Impeccable `/audit` + `web-design-guidelines` run on the server. |
| 11b VAULT-04 Copy pass (*proposed*) | unslop and `humanizer` on README, INSTALL, `docs/`, site text and Admin help text; plain words, no filler. | diff reviewed by owner. **Done 7 Dec (VAULT-04 PR):** README, INSTALL, CONTRIBUTING, SECURITY, `docs/*.md` and site text checked with `humanizer` plus a word-list scan. They were already plain: no em dashes, none of the AI word list, no filler. One site heading changed ("A dashboard you can trust" became "Health checks and dry runs"). Recheck new text as it is written. |

### Phase 4

| Item | How it is built | Done when |
|---|---|---|
| 12 Phonk/funk skew + activity tags (TODO-04, TODO-05) | Measure first: 20 fixed playlist-box prompts plus one week of daily mixes, record genre share; change one thing at a time (the "aggressive phonk... cowbell" example, hardcoded phonk mixes, history weight); re-measure. Activity tags get a spec, a clarify batch and `grill-me` on the data model before code; mixes become config, Gym is one preset. Admin UI for tags follows the UI rules (undo toast on delete, optimistic updates). | genre share before and after in the PR. **First PR (9 Dec):** measured with `skew-report.py`; playlist-box example made genre-neutral; mixes moved to config (`mixplan.py`, auto genre mixes, neutral themes); Gym is an admin activity tag in config; Radio calibrated to 90-day taste (`calibrate.py`). Owner's answers and the learning step for any tag: [ACTIVITY-TAGS.md](ACTIVITY-TAGS.md). **Second PR (9 Dec):** any tag learns from a playlist or seed songs (`activity_tags.py`, nightly, Genre field, share limit) and Library > Activity tags in the Admin tab. **Third PR (11 Dec):** the brain's ranking is calibrated in blocks of 5% (`calibrate.order`), so its top 10% keeps the long-term genre mix; `brain.py --calibration-preview` prints before and after on a real library, read-only. Still open: the box's 20-prompt run (needs the box model loaded) and the preview numbers from the server. |
| 13 Synced-lyrics lag (TODO-03) | `systematic-debugging`: reproduce on 5 known songs, compare AmpSonic and Feishin, find the cause before fixing. If a UI fix is needed, use interruptible line transitions (V18). | cause named and a test for it |
| 14 Cover review UI v2 (TODO-07) | V18 details: skeleton or BlurHash placeholders, optimistic flag with undo toast, keyboard hints (J/K to move, F to flag), tabular counts, before/after slider (original vs processed), `100dvh`. Vision review of flags uses "big model judges, check verifies". Impeccable `/audit` before the PR. | flagging 20 covers by keyboard only works. Checked by `tests/test_cover_review_keyboard.py` (headless browser, keys only; skips without Playwright and Chromium). |
| 15 Slowed tier tag (TODO-02) | Tests first for tag writing; tier shown as a chip in the UI, not colour alone. | tag visible in Navidrome and the listener page |
| 16 Lyrics as a signal (TODO-01) | Research free tools first (Whisper variants), measure on a fixed set, model downloads only when its switch is on, CPU-only path still works. | measured gain in the PR |

### Phase 5

| Item | How it is built | Done when |
|---|---|---|
| 17 Server catch-up | Port `main` to the server with the owner, then the Docker stack test of the merged updates; record what was server-only. | bugs 3b and 6 gone on the server, update test passed, server-only script list written |
| 18 SEC-13 rework | `tdd`: tests for a tailnet owner device save, a proxied admin save of a guard key (allowed, logged, alert sent), key names only in the log, backup cap. | tests pass; finding closed as accepted in `SECURITY.md` notes |
| 19 Cover seam | Setting first (tests), then the blend experiment measured with `cover_vision.py`'s seam check on the same covers. | seam score before and after in the PR; owner's A/B pick |
| 20 Storage guard | Plan first (touches sources, worker, scheduler, cover AI); `grill-me` on stop and resume levels; tests with a fake disk. | a job below the floor is skipped with a reason and an alert; worker refuses jobs |
| 21-23 Counts, labels, footer | Failing test first for each; UI checked at 375 px and desktop, light and dark. | counts match the saved membership; "not read yet" shown; labels name their source |
| 24 Ask box | Fake `lms` + fake LM Studio server tests (pattern of `tests/test_lmroom.py`); `ux-writing` for the messages. | every case gives its own message; a stopped LM Studio starts and answers on the server |
| 25 Security and dependencies | One PR per group; CI runs the suite; server items with the owner. | pins bumped, tests green; SEC-14/15 pinned to tested versions |
| 26 Wallpapers | Spec, privacy note, re-encode tests, design skill for the swatch tokens. | wallpaper follows the account on a second browser; mobile picture on a phone |
| 27 Forgot password | Spec and `adversarial-review` before code (security); OWASP checklist; tests for expiry, single use, decoy requests, rate limits, session end. | a listener resets on their own device after one admin tap, with no password passed by the admin |
| 28 Mixes | Spec, then one PR per step (tracklist first). | tapping a mix shows its tracks; a kept copy survives the next refresh |
| 29-30 Updates | 29 first; 30 gets a plan with `adversarial-review`, a fake release feed and a forced bad release in tests. | a broken release rolls back by itself and alerts the owner |
| 32 Cleanup sweep | Search the repo for features outside music serving, discovery, covers, listening and the admin tools; one PR per removal with its tests and docs; questions to the owner for anything unclear. | nothing left that the owner calls "not Sonomill"; suite green after each PR |
| 31 Brand and root | With the owner; copy through `humanizer`; file moves keep `tests/` green. | owner approves the README top and site title; root holds only docs and entry points |

### Changes this update (7 Dec 2026)

- Added the "Vault practices by phase" section above and `docs/HOW-WE-BUILD.md`.
- Item 9 status: brand direction **Oto Press** picked (was "pending owner choice").
- Four new items marked *proposed* and waiting for owner OK: VAULT-01 (Phase 1, Must), VAULT-02 (Phase 1, Should),
  VAULT-03 (Phase 3, Should, can start now), VAULT-04 (Phase 3, Could). Nothing was removed or moved; the new items
  are small, and VAULT-03 replaces ad-hoc polish that would otherwise land inside TODO-14.

### Changes this update (8 Dec 2026)

- Added item 11c (dashboards in the new design language), the **Pre-release gate** G1 to G4 (PR audit, find 20 bugs,
  first release, launch), and idea I1 (overnight local-model auditor, with a feasibility note).
- New docs: [RELEASING.md](RELEASING.md) (versions and how to cut a release) and a launch plan (where and when
  to post), plus `CHANGELOG.md` at the repo root.

### Changes this update (9 Dec 2026)

Light review after the owner asked whether the video knowledge base and newly installed skills should change the
roadmap. Verdict: no rethink; the order still holds. Changes:

- Statuses caught up: items 4, 4a, 4b, 11a, 11b, 11c and gates G1 to G3 are done.
- *Proposed:* G5 first two weeks after launch. (G3a and G3b were done 9 Dec.)
- Item 11 (promo) gains cut-down skills (see Phase 3 table). `HOW-WE-BUILD.md` skills table refreshed with the
  skills cloud threads can use.
- Not added, on purpose: product analytics or usage tracking (a self-hosted app should not phone home), Product Hunt,
  and work other threads already own (scheduled scripts, lyrics timing, CodeQL, the hardware table,
  the recommendation skew).

### Changes this update (11 Dec 2026)

- Statuses caught up: items 5 (model audit), 7 (Sonomill Worker), 8 (hardware table) and 10 (website rebuild) were
  done 7 to 10 Dec but still read as open. The triage table rows for TODO-09, TODO-12 and TODO-14 now say so too.

### Changes this update (13 Dec 2026)

- Added Phase 5 (items 17 to 31) from the 13 Dec review; details in [designs/review-2026-12.md](designs/review-2026-12.md).
- Owner's decisions recorded: no permission tiers, admins are owners (SEC-13 reworked, patch dropped); Sonomill should
  start LM Studio and load the model itself; password reset without relaying anything; auto-update approved with tagged
  releases, health check and automatic rollback.
- Bugs 3b and 6 are already fixed on `main` (`66229b7`); the server is behind (item 17).
- G4 (launch) now also waits for item 31: the Lemmy post was removed under that community's disclosure rules, and the
  comments read Sonomill as a yt-dlp wrapper.
- Added item 32 (cleanup sweep), built after item 20. The security camera is removed (PR #131), not switched off.
- Statuses: item 18 is PR #131 (with the cookie-path limit as PR #132), item 24 is PR #133, and the manual update guide
  is PR #130.
- Statuses: item 14's keyboard test merged in PR #128 and still needs one run with a browser; item 16's measured gain
  and item 12's runs still need the server.

### Changes this update (14 Dec 2026)

- Phase 5 re-sorted by theme (owner's request) with a cloud queue; items keep their numbers. Items 18 to 24, 25a and the
  13 Dec cleanup are marked built.
- New items: 33 Worker unloads models on pause (PR #143), 34 alerts say Fixed and stop repeating (PR #144), 35 personal
  features removed (high priority), 36 server repairs from the 14 Dec server check, 37 Worker pairing, 38 light model
  preset, 39 alert choices, 40 Find page "Add to", 41 settings screens.
- Item 30 gains Stable and Beta channels and moves up to Should.
- Item 35 built (PRs #146 to #150). New item 42: opt-in taste connectors (MyAnimeList, Takeout and others) may come
  back later, per listener and off by default.
- Item 17 done and 36a to 36d done or explained on the server (see the items); what is left of 36c is a code fix.
- New design note [designs/setup-and-updates-2026-12.md](designs/setup-and-updates-2026-12.md): the five
  configurability answers and the update channels.

### Changes this update (15 Dec 2026)

- New item 44, the admin first-run setup guide (plan only, waiting for the owner's yes), with the design note
  [designs/admin-onboarding.md](designs/admin-onboarding.md). New bugs from its fresh install: 45 (version 0.0.0 in
  packaged installs) and 46 (`update-check.json` shipped in the repo).
- New item 37b: the Worker reports its version so the dashboard can say whether it's in step with the server. Alerts
  now record whether they reached ntfy (PR #198), and Get started shows whether the Worker is connected.

### Changes this update (22 Dec 2026)

- PRs #340 to #357 are merged. Built since the last update: 40b albums in Find (#348), 53 step 4c (#356), 55 step 2 (#349),
  56's later parts (#350), 63's one place for a hosted service (#357), 70 (#351), 71 for fpcalc (#352) and 72 (#355).
  73 is PR #358.
- From the owner's marked-up pictures: Discovery at full width and no sideways scrollbar in the side menu (#353), and
  31c's hero line (#354), which finishes 31c. The rest of the marked spots were already fixed.
- 65b (preview the onboarding) is PR #360. Next in the cloud: 69 steps 2 and 3, once Home is timed on the owner's server.
  #349 to #357 still need their browser checks **[PC]**.
- Later on 22 Dec, PRs #358 to #371 are merged: 73 (#358), 65b (#360), 69 (#361 and #364), 31b areas 5 and 6 (#365, #370), 48i
  steps 3 and 4 (#366, #371), 41f step 1 (#367), 48h (#368) and the AcoustID user key (#369).
- The original server ran an old copy of daily-mixes.py from its music folder, so its mixes missed every change since 11 Dec.
  Switched to the app's own script the same day; the old copy also hid that the taste sources were never read (42f, 74).
- PRs #372 to #379 are merged: 41f step 2 (#372), 31b steps 1 to 3 (#373 to #375), the mix finder for every listener (#376),
  55's follow-up (#377), 42f (#378) and 75, similar artists without Last.fm (#379).
- PRs #380 to #389 are merged: Not for me can be taken back (#380), 31b steps 4 and 5 (#381, #384), betas that a slower
  run can't cancel (#382), Gemini fixes in 63's hosted service (#383), four wrong numbers on screen (#385), 74 and 42f's
  health checks (#386), 75's screens (#387), 47b (#388) and 60 (#389).
- PRs #390 to #396 are merged: 31b step 6's first half (#390), account pages on pipx and Docker (#391), the onboarding
  leftovers (#392, #394), the update check that couldn't read GitHub's list any more (#393), tests that leave nothing in the
  app folder (#395) and LM Link on any Worker (#396).
- From the live test of beta 48: a hosted service's limit per minute is a short break (#397), Taste sources match by the
  songs' tags and fit a phone (#398), every save waits for a held file and a half-done Discovery check is put right (#399),
  a script with your own setting is not an old copy (#400). The Beta job tries again when GitHub fails (#401).
- 22 Dec: users and ndread moved (#402), Gym songs kept from Discovery are in All my music (#403), Discovery knows a song
  you already have (#404), a used-up Gemini day says when it is back (#405), small text is easier to read (#406).
- From the release tests for 0.4.0: Get started and the version on pipx and Docker (#408), a git update says to restart and the
  updater checks every page (#409).
- Updating 0.3.0 to today's code and going back were tried in the cloud with 0.3.0's own updater: both work, and every panel
  loads. On Windows, with the scheduled tasks, it is still to do **[PC]**.

### Changes this update (21 Dec 2026)

- Night of 21 Dec, after the owner's fresh-install testing: PRs #340 to #346 fix what it found (see 65). New items 70
  (artist recognition), 71 (installing what Sonomill can't ship), 72 (speed tags off Activity tags) and 73 (one kind of
  playlist in code), 53 step 4c (choose albums and songs), 65b (preview the onboarding), and notes on 55, 60 and 63
  from the owner's notes doc.

- Evening of 21 Dec: 53 step 4a (#333) and 4b (#334), 56 two-step sign-in (#335) and 55 step 1 (#336) built. The
  owner's notes doc had nothing new. 69 steps 2 and 3 wait on the timing from #318 on the owner's server.

- Later on 21 Dec: 16 done (lyrics share 0.3 on the owner's server from the measured gain, default stays 0). 51 step 2
  (#326), 53 step 3 (#327) and 63 step 3 (#328 to #331) built.

- Built marks for 62, 64 step 1, 65, 66, 67 and 68 (PRs #300 to #314). 66 part B closed: admins keep full access
  (owner, 21 Dec), so no owner-only level is built.
- 59 part 1 checked by the owner on beta.37; 59 part 2 built (#316). 63 step 2 (genre tagging follows the order) is
  #321.
- From the owner's notes doc: new item 69 (the listener page opens slowly; a timing first, then the fix), and a direct
  answer on keeping the notes doc short (a PLACED line the owner moves entries below). Every other entry in the doc
  was already placed (48i, 58, 59, 60, 61, 31c, 62 to 68; "two Health tabs" was settled when Library > Health became
  Library > File check).

### Changes this update (20 Dec 2026)

- From the owner's notes doc: new items 62 (AI covers missing from Cover review, first in the queue), 63 (AI services
  in the order you choose, including the Hosted AI key and FreeLLMAPI), 64 (Restart Sonomill and start with the PC),
  65 (onboarding review), 66 (dashboard audit), 67 (admins see every song on the server) and 68 (Discovery on the
  listener page you can act on); the "Remove your picture" alignment joins 59. On their own PRs: 48f step 3b part 2 (Download
  again) and 31b area 4 (the Worker).

### Changes this update (19 Dec 2026)

- From the owner's notes doc: new items 59 (listener page look), 60 (Settings layout), 61 (Services & keys test),
  31b (repo root cleanup, now next in the cloud queue) and 31c (website). Fixed straight away on their own PRs: the
  AI lyrics list names songs and shows their lyrics, Library > Health is now File check, the alert level menus no
  longer cut off, cover Redo repaints songs that had an AI cover (why the laptop made none), and browser listens
  show on the listener's Home.

### Changes this update (18 Dec 2026)

- New 48i, video mixes as their own kind of song, from the owner's new notes doc. Item 48 progress (48d steps 2 and 3,
  Daily Mixes for every format). Queue order is unchanged: 48c next.
- New 58, cover AI through a hosted image service with the owner's own key (Cloudflare's free allowance or fal.ai),
  from the notes doc's second idea; routers over free tiers and notebooks are ruled out. It waits behind the 48 jobs.
  48c (the switch for songs Sonomill didn't add) is built.

### Changes this update (17 Dec 2026)

- Item 48 answers and progress; new 48e (recognise songs by sound), 48f (duplicates and health report), 48g (rename
  and sort, opt-in). The plan's old 48e (covers for songs Sonomill didn't add) is now 48h.
- New items 40b, 41f, 42d, 42e, 51 and 56; Theme J (item 50, nightly jobs) and Theme K "More sources" (52 to 55, and
  57, not planned without the owner's say). Queue order is unchanged.

## Risks and dependencies
- Phase 2 hardware table depends on Workstream C model picks.
- Website (TODO-14) and the promo video (TODO-15) wait for the TODO-13 brand pick.
- TODO-04 and TODO-05 share code (`daily-mixes.py`, genre tags), so do them together (BUG-02 is fixed).
- The server copy follows GitHub main; Phase 1 item 3 must also be ported to C:\navidrome.
- 13 Dec: the server fell behind `main` (bugs 3b and 6, SEC-12). Item 17 catches it up; item 30 moves it to tagged releases.
- 14 Dec: the live folder is 121 files different and 119 missing, some on purpose, so item 17 needs a backup and a
  file-by-file check, not a plain copy. Until item 36a lands there is no nightly backup.
- Items 29 and 30 need GHCR images and at least one patch release before any automatic install.
- With admins as owners, every admin password guards the whole server; item 18's alert is how the owner hears of changes.
- r/selfhosted takes new projects only while they are under about 3 months old (Sonomill went public 1 Dec 2026), so
  the gate should finish by mid-February 2027 or the launch goes ahead without it.
