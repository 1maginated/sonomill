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
| TODO-07 Cover audit + flagging page | Partly Done | PR #23: `/cover-audit` on the local dashboard (`dashboard/cover_audit.py`, `static/cover-audit.html`): every cover, filter, flag with issue type (crop, text/logo, wrong subject, low quality), export. **Gaps:** shows only embedded/folder/missing state, not processing/outpainting state or the original; no vision-model review of flags. BUG-10 (PR #30) bounded its flag backups. | 4 | Should |
| TODO-08 Helper in repo + installer flow | Partly Done | PR #25: `laptop-helper/` (agent, install.ps1, create-token.py, uninstall) + `docs/LAPTOP_HELPER.md`. **But** the owner's live helper is the older `laptop-agent-v2` on port 8189, which is not in the repo, nor are `power-sync.ps1` and `register-lhm-task.ps1` that `dashboard/DEVELOPMENT.md` names. Two agents now exist side by side. | 2 | Must |
| TODO-09 Rename + scheduling controls | Net-New | Gate rules exist but are laptop-shaped and hardcoded in `laptop_llm.py` (AC only, no game, CPU <50%, GPU <30%, 12 GB RAM, 3 GB VRAM free). No active hours, no pause/resume, no "always-on desktop" profile. New name: **Sonomill Worker** (approved with this roadmap). | 2 | Should |
| TODO-10 Hardware requirements | Partly Done | `INSTALL.md` says 2 cores / 4 GB for core features; nothing for AI tiers, GPU/VRAM, storage per 1,000 songs, or worker specs. Needs a tiered table, fed by the Workstream C model audit. | 2 | Must |
| TODO-11 GitHub Community Standards | Partly Done | GitHub community profile is **71%**. Present: README, LICENSE (MIT), CONTRIBUTING, SECURITY, description, homepage, 9 topics. Missing: CODE_OF_CONDUCT, issue templates, PR template (also no SUPPORT.md, discussions off). | 1 | Must (quick win) |
| TODO-12 Model upgrades via Hugging Face | Merged Into Active Audit | Workstream C in "Audit the design system and promo videos". Keep the memory rule: artist lookup stays on the 27B. | 2 | - |
| TODO-13 Palette, Liquid Glass, logo | Merged Into Active Audit | Workstream A. Note: PR #22 already replaced the record-disc logo with a waveform "S" mark and moved to "Seal red" `#ff2b4b` with Night Port/Salt/Clay/Kiln, but it is still a bright red, so the "too close to YouTube" concern stands. BUG-13 (PR #30) put app surfaces back to neutral greys with Seal as brand-only. The owner rejected the first 5 new brand directions as too similar; 10 directions are now being compared and the pick is pending. Pinterest run (89% mono/muted, minimal, few red accents) is an input. Liquid Glass spec located (below). | 3 | - |
| TODO-14 Website overhaul | Partly Done + Net-New | PR #22 added 4 cover examples and feature sections to `site/index.html`. Still missing: before/after slider, tag enrichment, lyrics, daily mixes, dashboards. Rebuild after TODO-13 lands. | 3 | Should |
| TODO-15 Promo video | Merged Into Active Audit | Workstream A covers the Codex promo videos; watching the reference video with the video skill and the saas-animation plan happen there. Blender on the laptop is available if needed. | 3 | Could |

## Direct answers

- **TODO-02 slowed tiers:** implemented in `songid.py` and documented, but only half wired: not scheduled, the audio measurer is not in the repo, and only 62 versions had a speed on 20 Nov. It affects song matching, not tags or mixes.
- **TODO-08 helper:** a new helper is committed (`laptop-helper/`), with a manual 5-step install (token, copy, install.ps1, firewall rule, `laptop_ip`). The owner's running v2 agent and its power scripts are not committed.
- **TODO-01 similarity:** found. `brain.py` is the multi-signal scorer; lyrics are the one missing signal.
- **Liquid Glass doc:** found. The spec is `dashboard/DEVELOPMENT.md` ("Liquid glass and hover feedback" and "Edge refraction", 14 Nov), `dashboard/DESIGN.md` (glass tokens table), `dashboard/static/app/css/glass.css` header, and the "Glass" section of `design-system/docs/BRAND.md`. No separate skill or prompt file was found in the repo, project files, project memory, or a name search of the laptop user folder (the server was not searched).

## Integrated master queue

**Phase 1: PR bug fixes (Now)**
1. ~~BUG-01..13 from the Codex audit, including BUG-02 Gym seeds~~ Done: PR #30, merged and live on the server 7 Dec.
2. ~~Playlist box big model pointed at the laptop's current model~~ Done: PR #31.
3. Commit missing scheduled scripts: `lyrics-sync.ps1` (TODO-03) and `speed-tiers.py` + schedule `songid.py --tiers` (TODO-02). (Must)
4. Community standards quick win: CODE_OF_CONDUCT, issue + PR templates, SUPPORT.md (TODO-11). (Must)

**Phase 2: Model upgrades and offload worker (Next)**
5. Model audit results (TODO-12, Workstream C).
6. Commit or retire `laptop-agent-v2`; one helper only (TODO-08). (Must)
7. Rename to Sonomill Worker + configurable rules: profiles (laptop / always-on desktop), AC and battery, CPU/GPU/VRAM thresholds, active hours, pause/resume in Admin > Settings (TODO-09). (Should)
8. Hardware requirements table: core, AI on CPU, AI on GPU, worker (TODO-10). (Must)

**Phase 3: Design system, website and promo (Next)**
9. Brand pick: 10 directions under comparison after the first 5 were rejected as too similar (pending owner choice). Then palette, logo and Liquid Glass formalised in `design-system/` (TODO-13, Workstream A).
10. Website showcase rebuild (TODO-14). (Should)
11. Promo video (TODO-15, Workstream A). (Could)

**Phase 4: New features (Later)**
12. Diagnose and fix phonk/funk skew + generic activity tags and config-driven mixes (TODO-04 + TODO-05). (Should)
13. Synced-lyrics lag fix after diagnosis (TODO-03). (Should)
14. Cover review UI v2: processing/outpaint state, original vs result, vision review of flags (TODO-07). (Should)
15. Slowed tier as a visible tag and mix input (TODO-02). (Could)
16. Lyrics transcription and lyrics as a similarity signal (TODO-01). (Could)

## Risks and dependencies
- Phase 2 hardware table depends on Workstream C model picks.
- Website (TODO-14) and the promo video (TODO-15) wait for the TODO-13 brand pick.
- TODO-04 and TODO-05 share code (`daily-mixes.py`, genre tags), so do them together (BUG-02 is fixed).
- The server copy follows GitHub main; Phase 1 item 3 must also be ported to C:\navidrome.
