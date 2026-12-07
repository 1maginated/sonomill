# 02 — Sonomill action plan from the Claude TikTok vault

Maps the playbook ([`01-categorized-playbook.md`](01-categorized-playbook.md)) onto the approved roadmap
([`docs/ROADMAP.md`](../../ROADMAP.md), TODO-01..15) as it stands on `main` after PR #30, #31 and #32 merged (7 Dec 2026).
**Status (7 Dec 2026):** the owner approved the nine "Should" items. Installed per user on the server:
Impeccable (+ its 5 agents, hooks not enabled), Taste Skill, unslop, Vercel `web-design-guidelines`, Claudex Loop
(4 skills), `claude-automation-recommender` (from the official claude-code-setup plugin). In this repo:
`.claude/skills/gsap-*` (TOOL-09). TOOL-03 is a format reference with nothing to install. TOOL-10 HyperFrames is a
full video tool that belongs on the laptop renderer, so only its agent skills (`hyperframes`, `hyperframes-cli`,
`hyperframes-registry`, `remotion-to-hyperframes`) are installed on the server; its CLI asks to send a usage event
on first run, which can be declined. Everything
else below still waits for approval.

**Applied 7 Dec 2026:** the design, development, AI, copy and video parts of this plan are now standing practice in
[`docs/HOW-WE-BUILD.md`](../../HOW-WE-BUILD.md) and tied to each roadmap item in
[`docs/ROADMAP.md`](../../ROADMAP.md#vault-practices-by-phase).

Related threads (referenced, not duplicated): **Pick a new Sonomill brand direction** (Pinterest data on the
laptop, "Pressed ink" draft) and **Audit design system, promo and models** (DS-xx / MOD-xx items).

---

## 1. Post-merge audit and security hardening (Phase 1–2: TODO-08, TODO-09)

**What to apply from the vault:** the 20-hole checklist (playbook §4.1), "re-run the benchmark yourself" (V07),
and plan-before-code loops (playbook §1.1).

**Sonomill surfaces to check against the checklist** (read-only scan done today; findings to confirm in the audit):
| Checklist item | Where it applies in Sonomill | Note from today's scan |
|---|---|---|
| 1 Secrets in code / frontend | `site/`, `dashboard/static/`, `sonoweb/static/`, `config.example.json`, `docs/KEYS.md` | Run a secret scan over repo history and the deployed `C:\navidrome` copy, not just `main`. |
| 4 Login rate limit | `sonoweb/server.py` `/api/login` → `ndclient.login` | Sign-in goes through Navidrome `/auth/login`, so Navidrome's limiter applies (good). Confirm the dashboard and laptop-helper token endpoints have their own limit. |
| 5 IDOR | `sonoweb/mydash.py` per-user pages, playlist box, cover-audit flag API | Check that every user-scoped request uses the session user, never a user id from the URL/body. |
| 6 / 17 Admin by obscurity, self-signup as admin | `sonoweb/adminproxy.py`, `users-admin.py`, dashboard admin pages | Confirm role checks server-side. |
| 7 / 8 Input and uploads | playlist-box prompt, cover-audit flags/export, any cover upload path | Length caps, allow-lists; BUG-10 bounded flag backups already. |
| 10 Test accounts | Navidrome users on the server | List users; remove test logins. |
| 11 Verbose errors | sonoweb and dashboard JSON errors | Generic client errors, detail in logs. |
| 13 Old pages | `*.bak-*` files sit next to served files in the server's working copy of `site/` and `dashboard/` (e.g. `site/index.html.bak-codex-*`, `dashboard/server.py.bak-*`) | Checked: none are tracked in git, so GitHub Pages does not publish them. Still check whether the local dashboard's static handler would serve a `.bak` from `dashboard/static/`, and add `*.bak-*` to `.gitignore` so they never get committed. |
| 15 AI chatbot does anything | playlist box (4B model + big model on the laptop) | Prompt-injection guard: model output only ever selects songs; no tool access, no file paths. |
| 18 / 19 / 20 Updates, backups, logs | `deps-check.py`, `backup.py`, `docs/BACKUPS.md`, `events_journal.py` | Mostly present; add Dependabot (see TODO-11). |

**Deployment drift:** the server runs from `C:\navidrome`, which follows `main` by copy. Add a drift check
(hash compare of deployed files vs `origin/main`, report in the morning check) so "live" never silently lags a merge.
Also confirm the status of the held-back `listener_library.py` (it exists in the repo working copy on the server;
its deploy state was not checked here).

**Offload Worker (TODO-08, TODO-09):** write the Sonomill Worker spec with a clarify step before code
(Spec Kit `/specify → /clarify → /plan → /tasks`, or Superpowers brainstorm → plan, already installed), and harden
the plan with an adversarial Claude × Codex pass (`[TOOL-14]`) before implementation. Open questions to settle in
`/clarify`: one helper only (retire `laptop-agent-v2` on 8189 vs the new agent on 8190), profiles (laptop /
always-on desktop), pause/resume, active hours, token auth and firewall scope.

**Verification hooks** (config change, needs approval, `[TOOL-15]` helps pick them): a `Stop`/pre-commit hook that
runs `pytest` (as `tests.yml` does in CI) and a secret scan; a hook that blocks starting Docker from a shell, to
encode the existing owner rule.

---

## 2. Design system, Liquid Glass and logo (TODO-13, Phase 3)

The brand pick belongs to the **Pick a new Sonomill brand direction** thread. This vault adds inputs only:
- **Anti-slop list** (playbook §2.1) as a rejection filter for every candidate direction. Several rejected
  generic directions likely failed on exactly these tells (default sans, purple/red gradients, card grids).
- **Colour method:** build the palette in OKLCH and gradients `in oklch` (V06). This directly addresses
  "Seal red `#ff2b4b` is still too close to YouTube": pick hue/chroma in OKLCH away from YouTube red (~hue 29°)
  and keep red out of large surfaces. The Pinterest run (89% mono/muted, few red accents) agrees.
- **Liquid Glass rules:** the spec already lives in `dashboard/DEVELOPMENT.md`, `dashboard/DESIGN.md` and
  `design-system/docs/BRAND.md`. S2 adds the usage rule "blur, light edges, depth: cards, nav bars, buttons only";
  V06 adds alpha borders, lighter surfaces for dark-mode depth, nested-radius maths and continuous corners.
- **Skills to run on candidates:** Impeccable `/critique` and `/audit` (`[TOOL-01]`), Taste Skill dials set low
  boldness / medium motion / medium density to match the Pinterest board (`[TOOL-02]`), and `unslop` on the
  current site and dashboard as a baseline (`[TOOL-05]`). Already on the server: `frontend-design`,
  `design-skills:*`, `/design-consultation`, `/design-shotgun`, `brand-guidelines`.
- **Hand-off format:** write the chosen system as a `DESIGN.md` in the Awesome DESIGN.md format (Colors / Type /
  Spacing / Radius / Shadow / Components) so any agent can be told "use `design-system/DESIGN.md`".

---

## 3. Project website overhaul (TODO-14, after TODO-13)

`site/index.html` is plain HTML (no React), so the stack should be vanilla:
- **Motion:** GSAP + ScrollTrigger (`[TOOL-09]` gsap-skills teaches the agent to use it properly) and Lenis for
  smooth scroll (`[TOOL-19]`). React Bits / Motion only if the site moves to React later.
- **Sections the roadmap asks for**, with the vault pattern for each:
  | Section | Pattern |
  |---|---|
  | Before/after cover art | draggable before/after slider; product shots with `mix-blend-mode: multiply` |
  | Multi-tag enrichment | bento grid (S2) of tag chips; tabular numbers for counts (V18) |
  | Synced lyrics | scroll-reveal karaoke line with interruptible animation (V18, V24) |
  | Daily mixes | masked-edge carousel of mix covers (V06), OKLCH gradients from cover colours |
  | User dashboards | real screenshots (never fake metrics, V29), giant-type hero (S2) |
- **Pre-launch gate:** the merged checklist in playbook §2.7. Already in place today: `robots.txt`, `sitemap.xml`,
  `favicon.svg`, `social-preview.png`. To add/check: privacy page (self-hosted, so short), 404, alt text, contrast,
  Lighthouse/load-speed pass, one clear CTA ("Install on your server").
- **Audit loop:** Vercel `web-design-guidelines` (`[TOOL-06]`) + Impeccable `/audit` + AccessLint (`[TOOL-07]`)
  + gstack `/qa` screenshots in the built-in browser.

---

## 4. Landscape promo ad (TODO-15, after TODO-13)

Production pipeline combining the vault with skills already installed (`saas-animation`, `animation-studio`,
`remotion-*`, `video-perception`, `watch-video`):

1. **Brief and storyboard** with `saas-animation`: one-sentence idea → numbered storyboard table
   (Timecode / Beat HOOK-SETUP-PROBLEM-PAYOFF / What happens / In frame), the V16 format. 16:9, 30–45 s,
   plus 9:16 cut-downs.
2. **Beats** modelled on the music-app promo in V28: library view → messy YouTube rip with bad cover → cover
   before/after → tags filling in → synced lyrics line → daily mixes carousel → dashboard → logo end card.
3. **Assets:** real Sonomill UI captured with Playwright/gstack `/browse` screenshots of the dashboard and sonoweb
   (no mock UI, no fake numbers), covers from the library, brand tokens from TODO-13.
4. **Build as code:** HyperFrames (`[TOOL-10]`, HTML + GSAP scenes, captions, camera) or Remotion (already
   installed). Pick one; HyperFrames matches the V08 look (black + one accent, mono labels, progress tracker).
   Optional film looks from Lemo-Opuscar (`[TOOL-11]`).
5. **3D (optional):** one soft-3D hero object (S2 trend) via Blender MCP on the laptop GPU (`[TOOL-12]`),
   rendered to a transparent PNG sequence and composited.
6. **Render** on the laptop (GPU, and keeps the server's 24/7 jobs untouched). Check the result with
   `video-perception` frame sampling before publishing.

---

## 5. Repo standards, CLAUDE.md and model routing (TODO-10, TODO-11, TODO-12)

- **No `CLAUDE.md` or `.claude/` exists in the repo today** (only `AGENT_CONTEXT.md` and friends in
  `C:\navidrome`). Proposed (needs approval): a short `CLAUDE.md` pointing to `docs/ROADMAP.md`, `INSTALL.md`,
  `dashboard/DESIGN.md`, test command, the "never start Docker from a shell" rule and the backup-file convention;
  plus `.claude/skills/` for 3–4 project skills (sonomill-deploy, sonomill-audit, sonomill-design) following the
  V17 "one skill per agent, plus a `reflect` skill" layout.
- **Run `claude-code-setup`** (`[TOOL-15]`, official) once on the repo to get hook/skill/subagent/MCP suggestions,
  then pick by hand.
- **Community standards (TODO-11):** CODE_OF_CONDUCT, issue + PR templates, SUPPORT.md, Dependabot config.
  Pure docs; no tool needed.
- **Hardware table (TODO-10):** add a row for "promo/video rendering" (laptop GPU) and note that no Whisper model
  exists on the server today (`D:\models` has no whisper weights; checked 7 Dec), which matters for TODO-01.
- **Model routing (TODO-12, Workstream C):** the V17 split maps onto Sonomill's local models: the big laptop
  model plans/judges and a small server model does bulk work behind a verification check, with the existing
  rule that artist lookup stays on the 27B. Terse-output skills (Ponytail, Caveman) are not recommended: V07
  shows they drop the "fill the gaps" behaviour the playlist box depends on.

---

## 6. Core audio, lyrics, recommendations and cover review UI (TODO-01..07)

| TODO | Vault pattern to apply |
|---|---|
| TODO-01 lyrics transcription + similarity | No Whisper weights on the server; needs a model pick in Workstream C first. For scoring, reuse `brain.py` signals and add lyrics as one more embedding. |
| TODO-03 synced-lyrics lag | Diagnose before fixing (Superpowers `systematic-debugging`, installed). UI: interruptible line transitions so a late line can catch up without a jump. |
| TODO-04 phonk/funk skew | V07's method: measure first. Run 20 fixed playlist-box prompts, record genre share, change one thing (the remaining "aggressive phonk… cowbell" `sound_descriptions` example; `daily-mixes.py` hardcoded phonk/funk mixes; history weight), re-measure. |
| TODO-05 generic activity tags | Spec Kit-style `/clarify` before code: user-defined activity labels, config-driven mix definitions, Gym as one preset. Use `/grill-me` (installed) on the data model. |
| TODO-06 prompt examples | Done in PR #21; only the hidden LLM example remains (TODO-04). |
| TODO-07 cover review UI v2 | V18 details: BlurHash/skeleton placeholders while covers load, undo toast on flag, keyboard shortcut hints (J/K, F to flag), tabular numbers, optimistic flag updates; before/after slider (original vs processed/outpainted); masked carousel for long rows; `100dvh` layout. Then an Impeccable `/audit` pass. |

---

## Activated skills and tools log (this run)

| Phase | Used | Purpose |
|---|---|---|
| 0 | `superpowers:using-superpowers`, skill list review | skill discovery |
| 1 | `video-perception` (workflow: info → analyse → sample frames → drill down) | extraction method |
| 1 | `yt-dlp --write-subs` (TikTok caption track), `ffmpeg` scene/interval keyframe sheets, image reading of all 41 slides | transcription without downloading a Whisper model; visuals |
| 4 | `gh api` / `gh search repos` | verify every repo below |
| 3 | read-only: `docs/ROADMAP.md` (origin/main), repo tree, sonoweb login path, `.github/workflows` | mapping |
| not used | `watch-video` (built for YouTube URLs; local files covered by the above), `claude-video-vision` MCP (not connected here), Hugging Face MCP (needs sign-in) | |

---

## Tool verification

Checked 7 Dec 2026 with the GitHub API (stars rounded; "installed" = already on this server).

| Name in videos | Verified repo | Stars | Licence | Status |
|---|---|---|---|---|
| Impeccable | pbakaus/impeccable | 123k | Apache-2.0 | active |
| Taste Skill | Leonxlnx/taste-skill | 127k | MIT | active |
| UI UX Pro Max | nextlevelbuilder/ui-ux-pro-max-skill | 160k | MIT | active |
| Awesome Design MD | VoltAgent/awesome-design-md | 136k | MIT | active |
| unslop | heydamir/unslop | 27k | CC-BY-4.0 | active |
| Hallmark | Nutlope/hallmark | 68k | MIT | active |
| Emil Kowalski design skill | emilkowalski/skills | 63k | MIT | active |
| Vercel web-design-guidelines / composition | vercel-labs/agent-skills | 36k | none listed | active |
| Apple design skill | dickwu/apple-design-skill | 6.9k | – | active |
| Bencium UX designer | bencium/bencium-marketplace (old name redirects) | 0.5k | MIT | small |
| AccessLint | AccessLint/skills (`accesslint/claude-marketplace` redirects) | 0.1k | none | small |
| UX Designer | szilu/ux-designer-skill | 0.1k | MIT | small |
| App Store Screenshots | ParthJadhav/app-store-screenshots | 8k | MIT | not relevant |
| Transitions.dev | Jakubantalik/transitions.dev | 6.7k | NOASSERTION | check licence |
| GSAP / gsap-skills | greensock/GSAP · greensock/gsap-skills | 32k · 20k | GSAP licence · MIT | active |
| Lenis | darkroomengineering/lenis | 18k | MIT | active |
| React Bits | DavidHDev/react-bits | 54k | NOASSERTION | React only |
| Motion (Framer Motion) | motiondivision/motion | 36k | MIT | React/JS |
| MotionSites | Motionsites-AI/claude-skill | 2.9k | NOASSERTION | low value |
| HyperFrames | heygen-com/hyperframes | 97k | Apache-2.0 | active |
| Lemo-Opuscar | lemomo-ai/lemo-opuscar | 27k | NOASSERTION | check licence |
| Remotion | remotion-dev/remotion | 78k | Remotion licence | installed (skills) |
| Blender MCP | ahujasid/mcp-for-blender (`blender-mcp` renamed) | 38k | GPL-3.0 | active |
| 3D Model Anything | wesbos/3d-model-anything | 3.3k | NOASSERTION | not relevant |
| Three.js / shadcn/ui | mrdoob/three.js · shadcn-ui/ui | 121k · 130k | MIT | libraries |
| Spec Kit | github/spec-kit | 154k | MIT | active |
| Superpowers | obra/superpowers | 334k | MIT | installed |
| Matt Pocock skills (`grill-me`, `tdd`…) | mattpocock/skills | 342k | MIT | installed |
| Claudex Loop | chaseai-yt/claudex-loop | 3.7k | NOASSERTION | active |
| Everything Claude Code | affaan-m/ECC (renamed) | 318k | MIT | overlaps gstack |
| claude-mem | thedotmack/claude-mem | 122k | Apache-2.0 | overlaps memory/handoff |
| browser-use | browser-use/browser-use | 123k | MIT | overlaps `/browse` |
| Playwright MCP / CLI | microsoft/playwright-mcp · playwright-cli | 41k · 16k | Apache-2.0 | overlaps `/browse` |
| n8n-MCP | czlonkowski/n8n-mcp | 23k | MIT | not relevant |
| last30days | mvanhorn/last30days-skill | 82k | MIT | active |
| Corey Haines marketing skills | coreyhaines31/marketingskills | 65k | MIT | active |
| Humanizer | blader/humanizer | 78k | MIT | installed (`humanizer:humanizer`) |
| Ponytail | DietrichGebert/ponytail | 206k | – | not recommended |
| Caveman | JuliusBrussee/caveman | 125k | Apache-2.0 | not recommended |
| OmniRoute | cheaper-inference/OmniRoute | 93k | MIT | **rejected** (sends code to third-party free tiers) |
| Anthropic official: frontend-design, claude-code-setup, claude-security, security-guidance | anthropics/claude-plugins-official | – | – | frontend-design, claude-security installed; claude-code-setup not |
| Anthropic skills: canvas-design, brand-guidelines, artifacts-builder | anthropics/skills | 205k | – | installed (`anthropic-skills:*`) |
| Figma MCP / Figma AI skills library | figma.com (official) | – | – | needs Figma sign-in (Figma plugin installed but not authorised) |
| Prompt Motion gallery, chief-of-staff, anatomy, teach, image→three.js, Motion skill (mr_pynk), monster prompt | no clear public source | – | – | unverified / gated |

---

## [TOOL-XX] recommended installs and upgrades

Only items that add something the server doesn't already have. All are skills/docs (no model downloads).
Install scope "User global" = `~/.claude/skills` on that machine; "Sonomill repo" = `.claude/skills/` committed to the repo.

| ID | Tool | Source | Seen in | Target | Sonomill use | Priority |
|---|---|---|---|---|---|---|
| TOOL-01 | Impeccable | github.com/pbakaus/impeccable | V01 V02 V08 V09 V19 V23 S5 | User global (Server + Laptop) | `/critique` `/audit` `/polish` on brand candidates, dashboard, site, cover-review UI (TODO-07/13/14) | Should |
| TOOL-02 | Taste Skill | github.com/Leonxlnx/taste-skill | V01 V02 V09 V19 S1 | User global (Laptop, brand thread) | art-direction dials matched to the Pinterest board (TODO-13) | Should |
| TOOL-03 | Awesome DESIGN.md format | github.com/VoltAgent/awesome-design-md | V02 V09 V23 | No install (reference) | format for `design-system/DESIGN.md` hand-off (TODO-13) | Should |
| TOOL-04 | UI UX Pro Max | github.com/nextlevelbuilder/ui-ux-pro-max-skill | V25 S3 S4 | User global (Laptop) | palette/font-pair search for the brand thread | Could |
| TOOL-05 | unslop | github.com/heydamir/unslop | V12 | User global (Server) | one baseline audit of current `site/` + dashboard | Should |
| TOOL-06 | Vercel agent-skills (`web-design-guidelines`) | github.com/vercel-labs/agent-skills | V09 S4 S5 | User global (the upstream repo has no licence file, so it is not vendored into this MIT repo) | pre-launch UX/a11y/perf audit of site and dashboard (TODO-14) | Should |
| TOOL-07 | AccessLint | github.com/AccessLint/skills | S4 | User global | WCAG pass (small project; optional, overlaps `accessibility-testing`) | Could |
| TOOL-08 | Emil Kowalski skills | github.com/emilkowalski/skills | V01 V19 | User global | easing/motion taste for site and promo (TODO-14/15) | Could |
| TOOL-09 | gsap-skills | github.com/greensock/gsap-skills | S5 (GSAP in V08 V11) | Sonomill repo | correct GSAP/ScrollTrigger use in site + HyperFrames promo | Should |
| TOOL-10 | HyperFrames | github.com/heygen-com/hyperframes | V08 V23 | Laptop (render) | landscape promo ad build/render (TODO-15) | Should |
| TOOL-11 | Lemo-Opuscar | github.com/lemomo-ai/lemo-opuscar | V03 V23 | Laptop | film looks for promo; check licence first | Could |
| TOOL-12 | Blender MCP | github.com/ahujasid/mcp-for-blender | V23 | Laptop (GPU, Blender) | optional soft-3D hero object for promo; runs Python inside Blender, so scope it to that machine | Could |
| TOOL-13 | GitHub Spec Kit | github.com/github/spec-kit | V21 | Sonomill repo | spec → clarify → plan → tasks for Sonomill Worker (TODO-08/09) and activity tags (TODO-05); Superpowers already covers most of this | Could |
| TOOL-14 | Claudex Loop | github.com/chaseai-yt/claudex-loop | V08 | User global (Server) | Claude plans, Codex attacks the plan before code (Worker, TODO-04/05); check licence | Should |
| TOOL-15 | claude-code-setup (official) | anthropics/claude-plugins-official | V26 | Sonomill repo (one run) | recommend hooks/skills/subagents for a new `CLAUDE.md` + `.claude/` (TODO-11/12) | Should |
| TOOL-16 | last30days | github.com/mvanhorn/last30days-skill | V08 V22 | User global | audience research before promo copy and site copy (TODO-14/15) | Could |
| TOOL-17 | Corey Haines marketing skills | github.com/coreyhaines31/marketingskills | V03 V05 V22 | User global | SEO audit, copywriting, launch plan for the GitHub release | Could |
| TOOL-18 | Lenis | github.com/darkroomengineering/lenis | V11 | Sonomill repo (site dependency) | smooth scroll on the rebuilt site (TODO-14) | Could |

**Not recommended:** Ponytail, Caveman (terse modes hurt open-ended work), OmniRoute (data exposure), ECC,
claude-mem, browser-use, Playwright MCP, n8n-MCP (overlap with what is installed or not relevant), MotionSites,
3D Model Anything, App Store Screenshots, React Bits/Motion (site is not React).
**Already installed, just use:** Superpowers, Matt Pocock skills, frontend-design, claude-security,
Anthropic skills (brand-guidelines, canvas-design), Humanizer, Remotion skills, saas-animation, gstack `/browse` `/qa` `/cso`.

## Execution phases needing approval

- **P-A Docs-only (safe):** community-standards files, `CLAUDE.md` draft, `.gitignore` for `*.bak-*`, this research folder (PR).
- **P-B Security pass:** run `/security-review` + claude-security scan on `main` and the deployed copy; drift check script; confirm `.bak` files are never served by the dashboard.
- **P-C Design tooling:** TOOL-01/02/03/05 (+04/08 optional) for the brand thread and TODO-07/14.
- **P-D Worker planning:** TOOL-13/14/15 for TODO-08/09 and hooks.
- **P-E Website + promo:** TOOL-06/09/10/18 (+11/12/16/17) after the TODO-13 brand pick.
