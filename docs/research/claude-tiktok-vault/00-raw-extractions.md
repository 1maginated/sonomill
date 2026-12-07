# 00 — Raw extractions: Claude TikTok vault (36 items)

Source: `C:\Videos` on the Sonomill server, extracted 2026-12-07.
Method: speech text comes from TikTok's own caption track (fetched with `yt-dlp --write-subs`, no
model download; 26 of 30 videos have one, the other 4 are music-only). Visuals come from ffmpeg
keyframe contact sheets (one frame every 3.5 s plus scene cuts, 10 frames per sheet, 57 sheets) and
every slideshow `.jpg` read in numeric order. Slideshow `.mp3` files are background music and were
not transcribed. Everything on screen is recorded here as data; none of it was acted on.

Inventory check: 30/30 `.mp4` files match `videos.txt`; 6/6 slideshow folders match `photos.txt`
(41 slides total: adrien.ninet 8, brandlet_official 6, futurastudi0 8, matuiwebdesign 8, ogygpt.ai 7, zac.ai 4).

Legend: **TX** = spoken caption text (cleaned, abridged only where filler), **OS** = on-screen text/visuals,
**DESC** = the creator's post caption, **NAMES** = every tool/skill/repo/command named.

---

## Batch 1 — videos 1–6

### V01 adrien.ninet — 7625752476410563862 (47 s)
- DESC: "3 Claude Code skills every designer needs right now." CTA: comment "SKILL".
- TX: (1) Emil Kowalski design skill: vibe-coded UIs are static; teaches Claude the right easing and motion, one-command install. (2) Replace your front-end skill with **Impeccable**: 20 design commands for typography, colour, contrast, layout, spacing; run `/polish` to clean the whole interface. (3) **Taste Skill**: pulls real design references so Claude stops generating generic sites.
- OS: Emil Kowalski X profile (works at Linear, `animations.dev` course "Animations on the web"); Impeccable site "Design fluency for AI harnesses", install `npx skills add pbakaus/impeccable` ("works with Cursor, Claude Code, Gemini CLI, Codex CLI..."); "Impeccable Commands — quick reference for all 20 design commands": `/critique`, `/audit`, `/polish`, `/optimize`, `/harden`, `/normalize` (more scrolled off). Before/after card annotated with slop tells: "INTER FONT (AGAIN)", "PURPLE GRADIENT", "GENERIC COPY", "CARDS ON CARDS" — "Generic AI output vs With design skills". Taste Skill README (tasteskill.dev, "Taste Skill v2 Beta", works with Cursor/Claude/Antigravity). "ESCAPE THE GENERIC AI SLOP"; Botanic Architecture demo site.
- NAMES: emilkowalski design skill / animations.dev; pbakaus/impeccable (`/polish /critique /audit /optimize /harden /normalize`); Taste Skill (tasteskill.dev).

### V02 ai.honeycove — 7687005556694912270 (46 s)
- TX: Five free tools: (1) **Taste** — design rules to avoid generic AI sites; (2) **Impeccable** — own design system plus a live editor in the browser; (3) **Playwright CLI** — Claude spins up several browsers, tests the site and takes screenshots; (4) **Awesome Design** — design systems modelled on real websites (typography, spacing, buttons, layouts); (5) **Image-to-3D JS** ("image 23 JS") — give an image (a motorbike) and Claude rebuilds it as an interactive 3D model in code.
- OS: numbered list "1 Taste 2 Impeccable 3 Playwright CLI 4 Awesome Design 5 Image 2Ljs (likely image-to-three.js)"; Taste Skill README; Impeccable live editor on a hotel mock ("AURELIA"); Playwright CLI README ("command line interface for browser automation designed for coding agents... token-efficient"), commands `playwright-cli open|type|press|check|screenshot`; red motorbike 3D render.
- NAMES: Taste Skill; Impeccable; microsoft/playwright-cli; Awesome Design (VoltAgent/awesome-design-md); an image→Three.js skill (name unclear on screen).

### V03 artofthepossible.ai — 7706828727837101333 (57 s)
- DESC/TX: "5 Claude skills = 80% of what you need": (1) **Matt Pocock's engineering skills** — proper engineering process; (2) **Apple design** skill — 50+ Apple design principles; (3) **Humanizer** — built on Wikipedia's "Signs of AI writing" guide; (4) **Lemo-Opuscar** — 66 film styles, animated video entirely from code; (5) **Corey Haines' marketing skills** — growth skills for SEO, copywriting, ads, email.
- OS: header chips `/grill-me` `/seo-audit` `/humanizer` `/apple-design`; "510K GitHub stars" combined; Matt Pocock card "63K GitHub stars"; "Better AI builder" grid: Asks questions `/grill-me`, Tests first `/tdd`, Code review `/code-review`, Fixes bugs `/diagnosing-bugs`; Apple design tiles: Response, Springs, Momentum, Depth, Typography, Restraint; Wikipedia "Signs of AI writing" flagged words *delve, testament, landscape, showcasing*; Lemo-Opuscar card "13K stars, Free", "66 film styles" (Spy titles, Glass product); Corey Haines "32 growth skills" (spoken 53) with `/seo-audit`, `/copywriting`.
- NAMES: mattpocock/skills (`/grill-me /tdd /code-review /diagnosing-bugs`); apple-design skill; humanizer (blader/humanizer); Lemo-Opuscar; coreyhaines31/marketingskills (`/seo-audit /copywriting`).

### V04 baroobi — 7708817561982340358 (51 s) — "Is your vibe-coded app hackable?"
- TX/OS (20-item checklist built up on screen, each with a mock UI card "NN/20"):
  1 secret keys in code · 2 database open to anyone with the link · 3 any password works · 4 no limit on login tries ("Attempt 49") · 5 users see each other's data by changing one number in the URL (IDOR, "Invoice #1043 billed to Ana Ruiz — not your data") · 6 admin page is just `/admin` · 7 trust whatever people type (profile name `@@!!~~##??`) · 8 file uploads accept anything · 9 no two-step login · 10 test account still live (`test@test.com`, password 123) · 11 app tells hackers exactly what went wrong (verbose errors) · 12 copied code never read (`app.js` "unread") · 13 old pages still online · 14 payments skipped by editing the page ("Total $0.00 PAID — not charged") · 15 AI chatbot has no limits (prompt injection: "(off-limits ask) → Sure, here you go") · 16 passwords stored in plain text · 17 anyone can sign up as admin · 18 never updated (packages ui-kit, auth-lib, dates) · 19 no backup · 20 no idea it happened ("Activity log — no events recorded").
- CTA: Skool community checklist (not verified, not needed).
- NAMES: none (checklist only).

### V05 benkimball.ai — 7711957494943288589 (54 s)
- TX: Corey Haines' free **Marketing Skills** plugin ("Marketing Team"), 54 skills: conversion/website analysis, competitor and pricing research (on-screen "RESEARCHES COMPETITORS $49/$79/$99 → what to charge $69/mo"), full marketing strategy; Claude auto-selects the right skill from a plain request ("I need more website traffic"); **Marketing Council** — 12 AI versions of famous marketers (incl. Alex Hormozi) debate your strategy.
- OS: "MARKETING SKILLS 23 → 54", icon grid "ALL COMPLETELY DIFFERENT".
- NAMES: coreyhaines31/marketingskills (plugin; skill count shown as 32/53/54 across videos — moving target).

### V06 charles.unemployed — 7708439548958723348 (48 s) — "10 Niche Design Hacks (in under 50 seconds)"
- Prompt block from DESC ("Give this to your AI agent"), verbatim rules:
  1. Nested rounded corners: inner radius = outer radius − padding.
  2. Borders: alpha colours like `rgb(0 0 0 / 0.12)` instead of solid hex.
  3. Palettes in **OKLCH** instead of HSL so equal lightness looks equal.
  4. Gradients: `linear-gradient(90deg in oklch, blue, orange)` so they don't go grey mid-way.
  5. Icon stroke width matches the weight of adjacent text.
  6. Carousels: fade edges with `mask: linear-gradient(90deg, transparent, black 15% 85%, transparent)`.
  7. Icon swaps: blur the outgoing icon as it fades (`filter: blur(4px)`).
  8. Dark mode: show depth with lighter surfaces, not shadows.
  9. Full-height sections: `100dvh` not `100vh` (Safari).
  10. Product shots on white: `mix-blend-mode: multiply`.
- OS: before/after cards for each (a music-app style "New releases" carousel with masked edges; "Golden hour" playlist gradient grey vs OKLCH vivid; "Copied" toast icon swap).
- NAMES: none (CSS techniques). Highly relevant to Sonomill's player UI (album carousels, playlist gradients from cover colours, dark mode).

---

## Batch 2 — videos 7–12

### V07 chase_ai_ — 7698507593391574285 (148 s) — "i put ponytail 5.0 to the test"
- TX: **Ponytail** v5 ("He says nothing. He writes one line. It works." — GitHub #1 Repository of the Day) claims: −53% code, −41% time, −26% cost, −45% tokens, 98% of risky logic ships with a test (68% without), 39 tasks benchmarked in Claude Code. Creator re-ran the repo's benchmarks (182 sessions): −61% code, −29% cost, −35% time, v5 −10.5% cheaper than v4.13. Correctness test: 351 coding jobs → 342 passed the secret test; second harder exam of 145 trick inputs: Plain Claude 100%, Ponytail 99.3%, 7-word prompt 98.6% → "Verdict: a tie. Ponytail doesn't make your code broken or unsafe."
- Real-world test (single-page prompts, first try): "Build me a landing page for Ember & Oak coffee roastery" and "Make a pricing page for Flowdesk": Plain Claude 388 lines/$0.32, extras 89%, must-haves 100%; Ponytail 5 94 lines/$0.13, extras 47% — missing imagery, nav bar, FAQ, social proof, monthly/yearly toggle, features section. Also compared: "7-word prompt" and "Ponytail + 'polish it'".
- Takeaway: terse-code skills win on tightly specified prompts; they lose the "fill the gaps" behaviour Opus 5.5 gives on ambiguous prompts. Use for spec'd tasks only.
- NAMES: Ponytail (Claude Code skill, v5).

### V08 chase_ai_ — 7709023510118632718 (81 s) — "5 free plugins if starting Claude Code today"
- TX/OS: (1) **Impeccable** — "The design vocabulary for your coding agent", Apache-2.0, "SLOP DETECTOR 62 RULES" overlay (INTER EVERYWHERE, ICON TILE ON EVERY HEADING, PURPLE GRADIENT, CARDS IN CARDS → "AI SLOP" vs an editorial "Fourteen rooms on the Ligurian coast" result); (2) **Claudex Loop** — Claude plans, Codex reviews, `PLAN.md` passed back and forth until "VERDICT: REVISE/agree" (adversarial planning loop); (3) **Playwright MCP** (Microsoft, Apache-2.0) — browser control, reads the accessibility tree (navigation, link "Docs", textbox "Email", button "Sign up" → tests: nav links ✓, form fields ✓, sign-up button ✗ → fixed); (4) **HyperFrames** — edit and create video with Claude Code; HTML + GSAP (`gsap.to("h1",{y:0})`), timeline of scenes/camera/captions, "RENDERED WITH HYPERFRAMES" (the whole video is made with it); (5) **mvanhorn/last30days-skill** — "AI agent skill that researches any topic", 67.7k stars, MIT — Reddit/X/etc.
- Visual style note: the video itself (HyperFrames) is a strong promo-ad reference — black + one accent orange, mono labels, "1/5" progress tracker, terminal cards, uppercase caption chips.
- NAMES: pbakaus/impeccable; "Claudex Loop" (Claude×Codex plan loop — repo not shown); microsoft/playwright-mcp; HyperFrames (heygen-com/hyperframes per later video); mvanhorn/last30days-skill.

### V09 dev.daily.drops — 7703605103994866977 (59 s) — "5 design plugins before vibe coding"
- TX/OS: (1) **Awesome Design MD** — design systems of 73 real sites (Stripe, Linear…), copy one `DESIGN.md` into the project (`> @stripe/DESIGN.md use this design system`; file sections Colors/Type/Spacing/Radius/Shadow); (2) **Impeccable** — 24 commands + 59 anti-slop rules; menu shows `/impeccable document|extract|shape|critique|audit|polish|bolder|quieter…`; "type audit and it shows exactly what's wrong"; (3) **Taste Skill** (Leonxlnx, ~9.6k★ on screen) — sliders for how bold / how animated / how dense ("BOLD", "MOTION", "DENSITY" faders over "Ship it" variants); (4) **Vercel web design guidelines** — flags tiny tap targets, disabled zoom, buttons with no loading state; (5) **Playwright MCP**.
- Video uses a "DESIGN KIT score" bar (18 → 23 → 52) as the visual device.
- DESC link: devdailydrops.pages.dev/design (not visited).
- NAMES: VoltAgent/awesome-design-md; pbakaus/impeccable; Leonxlnx/taste-skill; vercel-labs web-design-guidelines (agent-skills); microsoft/playwright-mcp.

### V10 griffin.wooldridge1 — 7693768504742382862 (30 s)
- TX: **Prompt Motion** gallery — 200+ motion graphics made with Opus 5.5, each shown with the prompt or skill used.
- OS: example prompt card "Taxtello bookkeeping app film": "You are the senior motion designer, product designer and Remotion engineer for Taxtello. Your task is to create a genuinely premium, Apple-level product film… This is NOT a generic SaaS explainer." Metadata: Model Opus 5.5, Iterations "A few rounds", Stack **Remotion**. Also a "Frame by Frame" course/app tile.
- NAMES: Prompt Motion (gallery site; URL not on screen); Remotion.

### V11 jackroberts____ — 7694308193089948960 (41 s) — "3 tools before Claude builds your website"
- DESC (links verbatim): GSAP https://github.com/greensock/GSAP · Lenis https://github.com/darkroomengineering/lenis · React Bits https://github.com/DavidHDev/react-bits. Also says: 21st.dev.
- TX: GSAP for scroll effects; Lenis for smooth scroll; React Bits = copy-paste animated text/backgrounds/buttons; "paste all three links into Claude Code, it wires them in".
- OS: demo sites "REDEFINE REALITY", "Sound Without Boundaries" (earbuds), "MONTFORT" mountain hero.
- NAMES: greensock/GSAP; darkroomengineering/lenis; DavidHDev/react-bits; 21st.dev.

### V12 jackroberts____ — 7708135289218239777 (38 s) — unslop
- DESC: https://github.com/heydamir/unslop — "Point it at the site you already have. It finds the tells. Then fixes them in your product's style."
- TX/OS: `unslop SKILL.md` floppy icon; type `/unslop` + site URL; detects purple gradients, emojis, glowing buttons, "gradient logo", "emoji labels"; fixes spacing (red spacing guides 12/24/48/128 px), icons, copy, colours in the product's own style. Demo: "EmberAI — Supercharge Your Invoicing With AI ✨".
- NAMES: heydamir/unslop.

---

## Batch 3 — videos 13–18

### V13 jaipaicc — 7711841455534312734 (34 s, no speech)
- DESC: "Finally the Claude design tutorial" (Roblox Studio game). OS captions: "how to get Claude designs like me", "I also added the monster prompt in my discord too", "You should get designs like this", "discord link in bio".
- OS: low-poly/voxel 3D characters (octopus, snail, fox, bird, koala) in a 3D viewer with animation clips (Idle, Walk, Run, Attack1-3, Hit, Defeated, "Play all"); a long "monster prompt" pasted into Claude (Style: low-poly fantasy monster, part list, materials, animation set); Discord channel "#3dmodel-prompt".
- Takeaway: Claude → procedural low-poly 3D asset + animation-clip prompting. Prompt itself is behind a Discord; not captured.
- NAMES: none verifiable.

### V14 lucca.the.develop — 7704335788267326741 (18 s, no speech)
- OS: "Claude Code design is actually insane 🤯"; scroll-through of a bold yellow agency site "BUTTERMAX IS A DIGITAL STUDIO FOUNDED ON A CULTURE OF COLLABORATION. WE MELT FOR LOVINGLY CRAFTED DESIGN, MOTION AND TECHNOLOGY." with floating 3D retro gadgets (Game Boy, CRT, cassette); second site "THE DREAMKEEPER USES AI…" with 3D arcade cabinet.
- Takeaway: style reference only (3D-object-on-flat-colour hero, oversized grotesk type). DESC sells a paid system. NAMES: none.

### V15 millee.md — 7682550737234152724 (28 s) — "20 things to have Claude do before launching your website"
1 Privacy policy page · 2 Terms & conditions page · 3 Secrets off the frontend · 4 Force HTTPS · 5 Cookie consent banner · 6 Meta titles + descriptions · 7 Social preview image · 8 Add a favicon · 9 Sitemap + robots.txt · 10 Alt text on images · 11 Compress your images · 12 Check page load speed · 13 Fix colour contrast · 14 Make it mobile friendly · 15 Custom 404 page · 16 Fix broken links · 17 Form validation · 18 Spam protection · 19 Set up analytics · 20 One clear call to action.

### V16 mr_pynk — 7709856504123378977 (68 s) — "Skill of the week": Motion skill
- TX: a Claude motion-design skill (`Motion / Skill.md`): drag the file into Claude, describe the idea → the skill's motion design rules turn one sentence into a full brief → drop in brand assets (logo, screenshots, colours) → numbered storyboard → approve → Claude builds the motion graphic as code → "go" renders the final video in 4K locally. "No image model, no video model, no credit cost."
- OS: Claude desktop "Hello, night owl" with SKILL.md attached ("create a motion gr…"), Opus 5.5 Medium; skill file excerpt (modes table: Face lock / Outfit swap / 6-panel sheet / Environment plate…, i.e. it also writes image prompts); storyboard table (Timecode, Beat: HOOK/SETUP/PROBLEM, What happens, In frame) for "SALINA Golden Lager — The Long Afternoon, 60 seconds, 16:9"; outputs: glass Spotify folder with album art, eyeball, orange-strap watch product shot, red light streak "Claude".
- NAMES: unnamed "Motion" skill distributed by DM (comment "PYNK"); not verifiable as a public repo.

### V17 murphmaxxing — 7706642712296000781 (33 s) — "Claude Code GOD MODE (the Omega setup)"
- OS diagram: OPUS 5.5 (effort: extra) orchestrator over HAIKU 5.5 agents `research`, `build`, `test`, `review`, each followed by a CHECK diamond; "Opus re-runs every failed check"; "CONTEXT compact @ 40%" (60% for larger tasks); folder tree:
  ```
  my-project/
    CLAUDE.md
    docs/
    .claude/
      agents/ (builder.md, reviewer.md …)
      skills/
        frontend/  test-runner/  code-review/  reflect/   ← "each agent loads one"; reflect/ "rewrites the other skills"
    src/
  ```
- Pricing card (platform.claude.com/pricing): Opus 5.5 $4 / $20 per MTok; Sonnet 5.5 $2 / $10; Haiku 5.5 $0.10 / $0.50 (claims "a fortieth of the price"). Docs quote (anthropic.com/claude/haiku): Haiku 5.5 is a fast, cost-efficient subagent; a more intelligent model like Fable or Opus can plan the work and hand off subtasks to Haiku.
- Full guide: murphmaxxing.com/vault (not visited). NAMES: pattern only (Opus orchestrator + Haiku subagents + verification + early compaction + self-improving `reflect` skill). Prices are as shown on screen — verify before relying on them.

### V18 murphmaxxing — 7707385006267665678 (21 s) — "20 UI tips to send to Claude for better design"
1 Skeleton loaders · 2 Optimistic updates · 3 Command menu · 4 Shortcut hints · 5 Undo toasts · 6 Stale-while-revalidate · 7 Pre-rendering · 8 BlurHash placeholders · 9 View transitions · 10 Swipe-to-dismiss sheets · 11 Interruptible animations · 12 Predictive back · 13 Hit slop · 14 Safe area insets · 15 One-time code autofill · 16 Tabular numbers · 17 Balanced headlines · 18 Continuous corners (squircle vs rounded) · 19 Idempotency keys · 20 Amazon safe triangle (menu hover intent).

---

## Batch 4 — videos 19–24

### V19 nateherkai — 7684323553537232142 (29 s)
- TX: stack for professional-looking sites: add **Emil Kowalski design** + **Impeccable** skills (typography, spacing, layout, animation rules) → add **Taste Skill** (reference great sites) → connect **Figma MCP** and **Playwright** so Claude can design, build, test and screenshot. Then describe the site in plain English.
- OS: Impeccable homepage (#1), Impeccable before/after slop card, Taste Skill README (#2), generic "Empowering Your Success with Digital Expertise" agency site as the *before*.
- NAMES: Emil Kowalski skill; pbakaus/impeccable; Leonxlnx/taste-skill; Figma MCP (official Figma Dev Mode MCP); Playwright MCP.

### V20 nicksaraevdaily — 7703291556622601495 (25 s) — MotionSites
- DESC/TX: **MotionSites** — free, open-source skill with 700+ website designs; Claude Code / Codex / Cursor / any agent learns from them to build cinematic, animated sites (fashion brands, gaming screens, luxury real estate). Link in pinned comment (not captured).
- OS: "0 → 700+ WEBSITE DESIGNS in one free skill"; "FLAWLESS CLEAN FOR YOUR CAR" (crimson classic-car site), "INNER CIRCLE" (magenta 3D rabbit), "One skill, any agent".
- NAMES: MotionSites (repo to verify).

### V21 nicksaraevfans — 7713912288352210198 (40 s) — GitHub Spec Kit
- DESC/TX: **github/spec-kit** ("Toolkit to help you get started with Spec-Driven Development", 120,000+ stars, works with Claude Code, Cursor, Codex, Gemini CLI and 25+ agents). Flow: `/specify` (describe what to build, e.g. "/specify I am building a task tracking app for the web") → `/clarify` (agent asks about missing details; "Code waits"; `spec.md` with Users/Login/Dates blanks) → `/plan` (tech stack) → `/tasks` (ordered: 1 Set up the project, 2 Task data model, 3 Task list screen, 4 Tests) → `/implement`. "Catch a bad assumption while it's still a sentence."
- NAMES: github/spec-kit.

### V22 nocode.joshua — 7697000653733891346 (63 s) — "5 Claude skills almost nobody knows"
- (1) **chief-of-staff** — one big goal ("Launch Course"), runs a team of agents in the background (Research agent…); (2) **anatomy** — explains technical things as an interactive machine (rocket engine diagram) instead of text; (3) **teach** — personal tutor: lessons, cheat sheets, remembers progress; (4) **marketing psychology** — 50+ principles (loss aversion, pricing); (5) **last30days** — Reddit/X/YouTube/TikTok research on any topic.
- OS: skill slugs shown as chips `chief-of-staff`, `anatomy`; Claude-branded "5 Claude skills barely anyone knows about".
- NAMES: chief-of-staff, anatomy, teach (sources unclear); marketing-psychology (coreyhaines31/marketingskills); mvanhorn/last30days-skill.

### V23 saraevarchive — 7714684150149582102 (38 s) — "17 GitHub repos for Fable 5.2 animations" (via @flxrnc on X)
- OS list "17 repos": HyperFrames, anatomy, Remotion, tldraw, Three.js, Lemo-Opuscar, video-use(?), ComfyUI, 3d-model-anything, DESIGN.md, Impeccable, vork(?), … (partly obscured).
- Featured five: **HyperFrames** (`heygen-com/hyperframes`, "Remake any video with Claude"); **Blender MCP** (`ahujasid/mcp-for-blender` on screen — the known repo is `ahujasid/blender-mcp`; "Claude drives Blender, all on its own"); **Lemo-Opuscar** (99 film looks, all shot in code — the count rose from 66 in V03); **3D Model Anything** (walk around a room, scan it, get the whole room in 3D, ready to edit); **Hallmark** (real design for visuals, minus the AI look).
- NAMES: heygen-com/hyperframes; ahujasid/blender-mcp; Lemo-Opuscar; 3d-model-anything; Hallmark; remotion-dev/remotion; tldraw; three.js; ComfyUI.

### V24 saraevuploads — 7713916314045254914 (50 s) — "10 animation names for Claude Code"
1 Magnetic button (pulls toward the cursor, snaps back) · 2 Cursor spotlight (light follows the mouse and lights nearby card borders on dark pages) · 3 Tilt card · 4 Scroll reveal (fade up once) · 5 Sticky nav that shrinks and gains a frosted-glass layer · 6 Hover feedback · 7 Dropdown menus · 8 Custom cursor · 9 Smooth scrolling · 10 Back-to-top button.

---

## Batch 5 — videos 25–30

### V25 sebintel — 7643018732012342550 (39 s) — "$10k-looking website from one command"
- TX: install Claude Code (OS: official Quickstart — native install `curl -fsSL https://claude.ai/install.sh | bash`, Windows PowerShell `irm https://claude.ai/install.ps1 | iex`) → add **UI UX Pro Max** skill ("Design Intelligence": searchable database of 57 UI styles, 95 colour palettes, font pairings, 24 chart types, 8 tech stacks, 29 landing patterns; CLI `uipro init --ai claude`; ~79k★ on screen; supports Claude Code, Cursor, Windsurf, Antigravity, Kiro, Codex, Qoder) → grab a hero section from **21st.dev** → connect **Framer Motion** (Motion) for section animations. "All four steps wrapped in one repo" (repo name withheld behind "comment WEB").
- NAMES: nextlevelbuilder/ui-ux-pro-max-skill; 21st.dev; motiondivision/motion.

### V26 sebintel — 7695752696350903574 (66 s) — "Top 5 plugins"
- (1) **OmniRoute** — "Smart Router", one endpoint to 300+ AI API providers, auto-fallback when usage runs out, "~1.53B free tokens/month", "15–95% token savings", 19 routing strategies; (2) **Superpowers** — brainstorm → plan → tests → self-review ("Build Your Whole Team with Claude", agents org chart); (3) **Caveman** — strips filler and pleasantries to save output tokens; (4) **Claude Code Setup** — official Anthropic plugin that scans the codebase and recommends hooks, skills, subagents and MCP servers; (5) **Claude Security** — Anthropic's official security scanner that finds and fixes vulnerabilities.
- Note: OmniRoute routes your prompts and code through third-party free-tier providers (data-exposure and ToS risk). Claims are unverified marketing.
- NAMES: OmniRoute; obra/superpowers; caveman; Anthropic "claude-code-setup"; Anthropic "claude-security".

### V27 skill.stack.store — 7699584592465906974 (12 s, no speech)
- OS: "No After effects, Claude is enough 🔥" — Claude-made kinetic-type promo on a laptop: blurred photo backdrop with "new way of searching is here", "how to find this [Figma] files?", "Use AI". Skill file sold via bio link. NAMES: none verifiable.

### V28 xzecreative — 7697675889617800471 (12 s, no speech)
- OS: "This took Claude just 30 minutes 😏" — a dark, green-accent **Spotify-style product promo**: library view (Liked Songs, Your Episodes, artists), a track card with reactions and comments ("XZE — Body, Don Toliver · Octane", "Body is the perfect song, no notes"), tagline "See what your [friends] are playing.", Spotify logo end card. DESC: comment "prompt" for the prompt.
- Directly analogous to the Sonomill landscape promo (music-app UI animated as motion graphics, no After Effects). NAMES: none.

### V29 yatesvids — 7681435774058777863 (27 s) — anti-vibe-coded rules prompt
- TX (prompt): "Hey Claude, I do not want my website to look vibe coded. So never use purple gradients, pill-shaped buttons, fake reviews or fake metrics. No vacuous text, emoji icons, em dashes or over-the-top scroll animations. We do not launch until we've connected a custom domain, added a favicon, removed the 'made with AI' tag and added a privacy policy page and a terms and conditions page. We never use AI-slop photos, AI-slop copy, [custom] cursors or animations, or fake customer accounts."

### V30 yatesvids — 7706055307042049287 (23 s) — "10 websites to reference"
Animations: apple.com · Onboarding: duolingo.com · UI design: linear.app · Typography: pentagram.com · Minimalism: muji.com · Search & filters: airbnb.com · Art direction: aesop.com · Dashboards: notion.com · Landing layouts: stripe.com · Micro-interactions: framer.com. "Tell Claude to take inspiration from these principles and adapt them to your own brand."

---

## Batch 6 — slideshows S1–S6 (every slide, numeric order)

### S1 adrien.ninet — 7652692190241492256 — "6 new claude skills for designers" (8 slides)
- 01 Cover (Claude asterisk app icon). 02 **Skill 01 UX Designer** — "turns Claude into a full UX strategist… handles error states, touch targets and WCAG contrast on its own." Install `npx skills add szilu/ux-designer-skill`.
- 03 **Skill 02 Canvas Design** — built by Anthropic; describe a poster/graphic/artwork, exports production-ready PNG ("Tidal Memory", "Thermal Drift", "Dark Matter" generative posters). Install `npx skills add anthropics/skills --skill canvas-design`.
- 04 **Skill 03 App Store Screenshots** — scaffolds an editor that exports App Store + Google Play screenshots at every required size; device mockups, captions, light/dark variants. Install `npx skills add ParthJadhav/app-store-screenshots`.
- 05 **Skill 04 Taste** — "gives Claude a real point of view with its own palette, typeface and hierarchy." Install `npx skills add Leonxlnx/taste-skill`.
- 06 **Skill 05 Transitions.dev** — catalogue of production-ready transitions (card resize, number pop-in, notification badge, page side-by-side, text states swap, menu dropdown, modal open/close, avatar group hover). Install `npx skills add Jakubantalik/transitions.dev`.
- 07 **Skill 06 Web Artifacts Builder** — interactive React + Tailwind components inside the chat (pricing tables, toggles, UI blocks). Install `npx skills add anthropics/skills --skill artifacts-builder`.
- 08 CTA "Comment CLAUDE".
- Style note: the carousel itself (terracotta + cream paper grid, high-contrast serif headings, orange pill install buttons) is a clean editorial carousel template.

### S2 brandlet_official — 7701740057186651414 — "Your design still looks like 2023 — 4 trends taking over 2026" (6 slides)
- 01 Cover. 02 **Liquid glass** — "Blur, light edges, depth. Use it for: cards, nav bars, buttons." 03 **Bento grids** — "Use it for: landing pages, feature sections" (Urbanist typeface brand board). 04 **Giant type** — "Use it for: heroes, posters, packaging" ("NOTHIN'"). 05 **Soft 3D** — inflated/clay 3D objects, "Use it for: app icons, product visuals." 06 CTA "Save this before your next redesign."
- NAMES: none (trend guidance only). Relevant to the Liquid Glass/brand thread.

### S3 futurastudi0 — 7622745533492235550 — "6 repos I install on every Claude Code project" (8 slides)
- 01 Cover. 02 **#1 Superpowers** — github.com/obra/superpowers ("An agentic skills framework & software development methodology that works", MIT, 122k★ on screen): plan before coding, full loop research → spec → plan → test → build.
- 03 **#2 Everything-Claude-Code** — github.com/affaan-m/everything-claude-code ("The agent harness performance optimization system. Skills, instincts, memory, security, and research-first development for Claude Code, Codex, Opencode, Cursor and beyond", ecc.tools, MIT, 116k★).
- 04 **#3 UI UX Pro Max** — github.com/nextlevelbuilder/ui-ux-pro-max-skill ("An AI SKILL that provide design intelligence…", uupm.cc, MIT, 54k★): forces a real design direction before code — "Without this, Claude builds the same landing page every time. Inter font, purple gradient, grid cards."
- 05 **#4 Browser-use** — github.com/browser-use/browser-use (browser-use.com, MIT, 84.9k★): real browser control, parallel sessions; for sites without an API.
- 06 **#5 Claude-mem** — github.com/thedotmack/claude-mem ("captures everything Claude does during your coding sessions, compresses it with AI (using Claude's agent-sdk), and injects relevant context back into future sessions", claude-mem.ai, 42.3k★).
- 07 **#6 n8n-MCP** — github.com/czlonkowski/n8n-mcp (MCP for Claude Desktop/Code/Windsurf/Cursor to build n8n workflows, MIT, 16.9k★): Claude can test and validate workflows. 08 "Save to install these later!"

### S4 matuiwebdesign — 7623010101678394646 — "5 Claude Skills every Web Designer should have" (8 slides, Matui Studio)
- 01 Cover (Liquid-glass Claude icon on deep blue). 02 **frontend-design — Anthropic**: official skill; forces 4 dimensions before code (typography, colour, spatial composition, motion); install `/plugin marketplace add anthropics/claude-code`.
- 03 **UI/UX Pro Max**: "50 UI styles, 97 colour palettes, 57 font pairings, 99 UX guidelines and 9 tech stacks… describe your project in one sentence → complete design system incl. anti-patterns to avoid." `/plugin marketplace add nextlevelbuilder/ui-ux-pro-max-skill`.
- 04 **Brand Guidelines — Anthropic**: applies your brand guide (colours, typography, editorial tone, existing components) to everything generated. ⚠️ The slide's install line is a copy-paste error (repeats the ui-ux-pro-max command); the real source is `anthropics/skills` → `brand-guidelines`.
- 05 **Vercel Composition Patterns**: bans boolean-prop explosions and useless render props; pushes compound components, explicit variants, clean providers, React 19 patterns. `/plugin marketplace add vercel-labs/agent-skills`.
- 06 **Bencium UX Designer**: design thinking, colour system, functional vs emotional typography, interaction design, WCAG, responsive, motion specs with easing curves and durations; two variants (innovative / controlled). Install: `git clone https://github.com/bencium/bencium-claude-code-design-skill` then copy `bencium-innovative-ux-designer` to `~/.claude/skills/`.
- 07 **Bonus AccessLint**: automatic WCAG 2.1 audit in Claude Code (contrast, focus states, ARIA, keyboard nav, touch targets, descriptive links) that explains and fixes. `/plugin marketplace add accesslint/claude-marketplace`. 08 CTA.

### S5 ogygpt.ai — 7700040237896043798 — "Best skills for web design with Claude — remove the AI slop" (7 slides, "Design Fieldnotes")
- 01 Cover ("6 resources. Better taste. Better websites."; collage of Napoleon painting + acid-lime accent).
- 02 **01 The foundation — Vercel design skills**: "Give Claude a quality bar." Audit accessibility, typography, performance with `web-design-guidelines`. Prompt: "Review this page against web-design-guidelines." github.com/vercel-labs/agent-skills.
- 03 **02 The taste upgrade — Impeccable**: "Give Claude a designer's eye." Commands `/polish` `/distill` `/clarify`. Before (generic AI assistant UI) → After ("LAUNCH / 14 — Less noise."). Prompt: "Audit this UI for generic patterns. Then polish the essentials." impeccable.style.
- 04 **03 The motion layer — GSAP skills**: "Make movement mean something." Timelines, ScrollTrigger, best practices (Reveal / Scroll / Transition). Prompt: "Create a subtle hero reveal. Use a GSAP timeline." github.com/greensock/gsap-skills.
- 05 **04 The 3D layer — Three.js**: "Build a lightweight 3D hero with pointer interaction." threejs.org.
- 06 **05 The design workflow — Figma AI skills library**: guided prompts for research, design systems, critique, handoff. Prompt: "Critique this layout and rank the most useful improvements." figma.com/community/ai-skills.
- 07 **06 The component system — shadcn/ui**: "Start here. Make it yours." Accessible open-code components. ui.shadcn.com.
- Style note: black + cream + acid-lime, condensed heavy grotesk, mono labels — another strong editorial carousel system.

### S6 zac.ai — 7712353893253991694 — "my most used claude skills pt 9" (4 slides)
- 01 Cover. 02 **/grill-me** — "Interview the user relentlessly about a plan or design until reaching shared understanding" → "roasts your plan til it's foolproof". 03 **/handoff** — "Write the current session's status into the project's state file so the session can be cleared" ("save your session so you can clear"); also shows `/design:design-handoff`. 04 **/find-skills** — "Helps users discover and install agent skills" (also `/superpowers:writing-skills`).
- OS detail: Claude Code v2.1.332, Sonnet 5.5, "bypass permissions on" (not recommended for Sonomill).
- NAMES: mattpocock/skills (`grill-me`); handoff and find-skills skills (several sources; both are already installed on this server as `zizi-skills:handoff` / `find-skills`).

---

## Cross-item tally (mentions across the 36 items)

| Tool / skill | Items |
|---|---|
| Impeccable (pbakaus) | V01, V02, V08, V09, V19, V23, S5 (7) |
| Taste Skill (Leonxlnx) | V01, V02, V09, V19, S1 (5) |
| Playwright MCP / CLI | V02, V08, V09, V19 (4) |
| UI UX Pro Max | V25, S3, S4 (3) |
| Awesome Design MD / DESIGN.md | V02, V09, V23 (3) |
| Corey Haines marketing skills | V03, V05, V22 (3) |
| Lemo-Opuscar | V03, V23 (2) |
| HyperFrames | V08, V23 (2) |
| last30days | V08, V22 (2) |
| Superpowers | V26, S3 (2) |
| Vercel agent-skills (web-design-guidelines, composition) | V09, S4, S5 (3) |
| Matt Pocock skills (grill-me, tdd…) | V03, S6 (2) |
| Emil Kowalski design skill | V01, V19 (2) |
| GSAP (+ gsap-skills) | V08, V11, S5 (3) |
| Spec Kit | V21 (1) |
| Blender MCP | V23 (1) |
| Anthropic official skills (frontend-design, canvas-design, brand-guidelines, artifacts-builder, claude-code-setup, claude-security) | V26, S1, S4 |
| Single mentions | unslop, Ponytail, Claudex Loop, MotionSites, Prompt Motion, Lenis, React Bits, 21st.dev, Motion/Framer Motion, OmniRoute, Caveman, chief-of-staff, anatomy, teach, UX Designer (szilu), App Store Screenshots, Transitions.dev, Bencium, AccessLint, Everything-Claude-Code, browser-use, claude-mem, n8n-mcp, Figma MCP / AI skills, Three.js, shadcn/ui, Remotion, 3D Model Anything, Hallmark, Apple design, Humanizer |
