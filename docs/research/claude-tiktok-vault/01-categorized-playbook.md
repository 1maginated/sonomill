# 01 — Categorized playbook (deduplicated)

Built from the 36 items in [`00-raw-extractions.md`](00-raw-extractions.md) (V01–V30 videos, S1–S6 slideshows).
Item ids in brackets say where each tip came from. Star counts and status were checked on GitHub on 2026-12-07
(see the verification table in [`02-sonomill-action-plan.md`](02-sonomill-action-plan.md#tool-verification)).
Claims from the videos that could not be confirmed are marked *(unverified)*.

---

## 1. Claude Code architecture, skills, plugins and spec-driven workflows

### 1.1 Plan before code (the single most repeated idea)
- **Spec-driven flow** [V21]: `/specify` → `/clarify` → `/plan` → `/tasks` → `/implement` (github/spec-kit, 154k★). The value is that "a bad assumption is caught while it is still a sentence". `/clarify` is the step people skip; it is where the agent asks about missing details before writing code.
- **Superpowers** [V26, S3] (obra/superpowers, 334k★): brainstorm → plan → tests → build → self-review. Already installed on the server.
- **`/grill-me`** [V03, S6] (mattpocock/skills, 342k★): "interview the user relentlessly about a plan until shared understanding". Pair with `/tdd`, `/code-review`, `/diagnosing-bugs` from the same repo. Already installed on the server as `mattpocock-skills:*`.
- **Adversarial plan loop** [V08] (chaseai-yt/claudex-loop, 3.7k★): Claude writes `PLAN.md`, Codex reviews, verdict REVISE until both agree. Sonomill already runs Codex audits after the fact; this moves the second opinion *before* the code.

### 1.2 Orchestration and cost
- **Opus plans, Haiku works** [V17]: one Opus orchestrator (high effort) dispatches Haiku subagents for `research`, `build`, `test`, `review`, each followed by a verification check; Opus re-runs failed checks. Anthropic's own Haiku page describes this split.
- **Compact early** [V17]: compact context at ~40% (60% for big tasks) instead of waiting for the limit. Matches the owner rule "hand off before ~300k tokens".
- **One skill per agent, plus a `reflect` skill that rewrites the others** [V17]: folder pattern `.claude/agents/*.md` + `.claude/skills/{frontend,test-runner,code-review,reflect}/`.
- **Session hygiene** [S6]: `/handoff` writes session state to a file so you can `/clear`; `/find-skills` to discover skills. Both already installed.
- **Persistent memory** [S3] (thedotmack/claude-mem, 122k★): captures sessions and re-injects context. Overlaps with project memory and handoff files already used here.
- **Token-terse skills** [V07, V26]: Ponytail (DietrichGebert/ponytail, 206k★) and Caveman (JuliusBrussee/caveman, 125k★). V07's independent benchmark: same correctness, about 60% less code and 29% cheaper on tightly specified tasks, but on vague prompts it drops the "fill the gaps" extras (nav, FAQ, toggles, imagery). **Rule: use terse modes only for spec'd tasks, never for design or open-ended work.**
- **Model routers** [V26] (OmniRoute, 93k★): routes prompts to 400+ free-tier providers. Sends code and prompts to third parties; not suitable for a project with private keys and user data.

### 1.3 Setup and auditing your own harness
- **claude-code-setup** [V26]: official Anthropic plugin that scans a codebase and recommends hooks, skills, subagents and MCP servers (in `anthropics/claude-plugins-official`).
- **Everything-Claude-Code / ECC** [S3] (affaan-m/ECC, 318k★): a large bundle of skills, "instincts", memory and security rules. Useful as a reference to copy from; installing all of it would overlap heavily with gstack + superpowers already on the server.
- Install syntax seen across videos (for reference, not run): `npx skills add <owner>/<repo>`, `/plugin marketplace add <owner>/<repo>`, or `git clone … && cp -r <skill> ~/.claude/skills/`.

### 1.4 Browser and tool access
- **Playwright MCP** [V02, V08, V09, V19] (microsoft/playwright-mcp, 41k★) and **Playwright CLI** (microsoft/playwright-cli, "token-efficient for coding agents"): Claude opens the site, reads the accessibility tree, clicks through, screenshots and fixes. Already covered on the server by gstack `/browse`, `/qa` and the built-in browser.
- **browser-use** [S3] (123k★): for sites with no API.
- **n8n-MCP** [S3]: only relevant if Sonomill adopts n8n (it does not).
- **Research**: **last30days** [V08, V22] (mvanhorn/last30days-skill, 82k★) searches Reddit, X, YouTube, TikTok for the last 30 days on a topic.

---

## 2. UI/UX, web design systems and "anti-slop" rules

### 2.1 The slop tells (deduplicated from V01, V08, V09, V12, V25, V29, S3, S4)
Avoid all of these unless deliberately chosen:
- Inter (or any default sans) everywhere; one icon tile above every heading.
- Purple/indigo gradients, glowing buttons, gradient logos.
- Cards inside cards; identical three-card grids.
- Emoji used as icons or labels; em dashes and "vacuous" filler copy; words like *delve, testament, landscape, showcasing* [V03 Humanizer].
- Pill-shaped buttons by default; over-the-top scroll animations; custom cursors.
- Fake reviews, fake metrics, fake customer logos, AI-slop stock photos, "made with AI" badges.

### 2.2 Concrete CSS rules (paste-ready) [V06]
1. Nested radius: `inner = outer − padding`.
2. Borders in alpha: `rgb(0 0 0 / 0.12)` (dark UI: `rgb(255 255 255 / 0.08)`).
3. Build palettes in **OKLCH**, not HSL, so equal lightness looks equal.
4. Gradients `in oklch` so they don't go grey mid-way: `linear-gradient(90deg in oklch, …)`.
5. Icon stroke width matches the adjacent text weight.
6. Carousels: `mask: linear-gradient(90deg, transparent, black 15% 85%, transparent)`.
7. Icon swaps: blur the outgoing icon `filter: blur(4px)` while it fades.
8. Dark mode depth = lighter surfaces, not shadows.
9. Full-height = `100dvh`, never `100vh`.
10. Product shots on white: `mix-blend-mode: multiply`.

### 2.3 Product-quality details "the best apps have" [V18]
Skeleton loaders, optimistic updates, command menu (⌘K), shortcut hints, undo toasts, stale-while-revalidate, pre-rendering, BlurHash placeholders, view transitions, swipe-to-dismiss sheets, interruptible animations, predictive back, hit slop (bigger tap targets than the visual), safe-area insets, one-time-code autofill, **tabular numbers**, balanced headlines (`text-wrap: balance`), continuous (squircle) corners, idempotency keys, "Amazon safe triangle" for hover menus.

### 2.4 Skills that encode taste (ranked by how often they appeared and verified health)
| Skill | What it adds | Seen in |
|---|---|---|
| **Impeccable** (pbakaus/impeccable, 123k★, Apache-2.0) | ~24 design commands (`/critique /audit /polish /distill /clarify /bolder /quieter /harden /normalize /optimize /extract /shape /document`) + ~60 anti-slop rules + live in-browser editor | V01 V02 V08 V09 V19 V23 S5 |
| **Taste Skill** (Leonxlnx/taste-skill, 127k★, MIT) | art direction from real references; dials for boldness, motion, density | V01 V02 V09 V19 S1 |
| **UI UX Pro Max** (nextlevelbuilder, 160k★, MIT) | searchable DB: ~50–57 styles, ~95 palettes, 57 font pairings, 99 UX rules; one sentence → full design system + anti-patterns | V25 S3 S4 |
| **Awesome DESIGN.md** (VoltAgent, 136k★, MIT) | `DESIGN.md` files for 70+ real brands (Stripe, Linear…); drop one in and say "use this design system" | V02 V09 V23 |
| **unslop** (heydamir/unslop, 27k★, CC-BY-4.0) | audits an *existing* site for slop tells and fixes them in the product's own style | V12 |
| **Hallmark** (Nutlope/hallmark, 68k★, MIT) | anti-slop design skill | V23 |
| **Emil Kowalski skills** (emilkowalski/skills, 63k★, MIT) | easing and motion taste (animations.dev author) | V01 V19 |
| **Vercel agent-skills** (35k★) | `web-design-guidelines` audit (tap targets, zoom, loading states, a11y, perf) + React composition patterns | V09 S4 S5 |
| **Anthropic official** `frontend-design`, `brand-guidelines`, `canvas-design`, `artifacts-builder` | 4-dimension design thinking; apply a brand guide everywhere; posters; React+Tailwind artifacts | S1 S4 |
| Apple design skill (dickwu/apple-design-skill, 6.9k★) | Apple HIG principles (springs, momentum, depth, restraint) | V03 |
| Bencium UX designer (bencium/bencium-marketplace, 0.5k★) | full UX spec incl. motion durations and easing; "innovative" vs "controlled" variants | S4 |
| AccessLint (AccessLint/skills, 0.1k★) | WCAG 2.1 audit and fixes | S4 |
| UX Designer (szilu, 0.1k★), App Store Screenshots (ParthJadhav, 8k★), Transitions.dev (Jakubantalik, 6.7k★) | niche | S1 |

Already on this server and overlapping: `frontend-design`, `design-skills:*`, `design:*`, `ui-design-review:*`, `website-design:*`, gstack `/design-review`, `/design-consultation`, `/design-shotgun`, `accessibility-testing`, `superdesign`.

### 2.5 Workflow that combined best across creators [V19, V09, V02]
1. Pick a reference system: a `DESIGN.md` (Awesome DESIGN.md) or your own brand file.
2. Taste/art-direction skill sets the dials (boldness, motion, density).
3. Build with a component base (shadcn/ui [S5], React Bits / 21st.dev for motion pieces [V11, V25]).
4. Audit: Impeccable `/audit` + `/critique`, Vercel `web-design-guidelines`, AccessLint.
5. Verify in a real browser (Playwright / gstack `/qa`), screenshot, fix, repeat.
6. Optional: Figma MCP / Figma AI skills library [V19, S5] for design-to-code.

### 2.6 2026 trend board [S2] and references [V30]
- Trends: **Liquid glass** (blur, light edges, depth; for cards, nav bars, buttons), **bento grids** (landing and feature sections), **giant type** (heroes, posters), **soft 3D** (app icons, product visuals).
- "Copy the principle, not the look": animations Apple · onboarding Duolingo · UI Linear · typography Pentagram · minimalism Muji · search/filters Airbnb · art direction Aesop · dashboards Notion · landing layout Stripe · micro-interactions Framer.

### 2.7 Pre-launch website checklist (merged V15 + V29 + V04 + V09)
Privacy policy · Terms · secrets off the frontend · force HTTPS · cookie consent (only if analytics/cookies) · meta titles + descriptions · social preview (OG) image · favicon · sitemap.xml + robots.txt · alt text · compressed images · load-speed check · colour contrast · mobile-friendly · custom 404 · no broken links · form validation · spam protection · analytics · one clear call to action · custom domain · remove "made with AI" tags · no fake metrics or testimonials.

---

## 3. Motion graphics, web animation and 3D/video production

### 3.1 Web animation stack
- **GSAP** (greensock/GSAP, now fully free) + **gsap-skills** (official, 20k★): timelines, ScrollTrigger. Prompt: "Create a subtle hero reveal. Use a GSAP timeline." [V11, S5]
- **Lenis** (darkroomengineering, 18k★): smooth scroll [V11].
- **Motion** (ex Framer Motion, motiondivision/motion, 36k★) for React section animations [V25].
- **React Bits** (DavidHDev, 54k★) and **21st.dev**: copy-paste animated text, backgrounds, buttons, heroes [V11, V25].
- **Transitions.dev**: 43+ production transitions (modal, dropdown, number pop-in, badge) [S1].
- **Three.js**: "Build a lightweight 3D hero with pointer interaction." [S5, V02]
- **Named interactions to ask for** [V24]: magnetic button, cursor spotlight on card borders, tilt card, scroll reveal (once), shrinking sticky nav with frosted glass, hover feedback, dropdowns, custom cursor, smooth scroll, back-to-top.
- **MotionSites** (Motionsites-AI/claude-skill, 2.9k★): 700+ cinematic site designs as a skill [V20].

### 3.2 Video made as code (no video model)
- **HyperFrames** (heygen-com/hyperframes, 97k★, Apache-2.0): HTML + GSAP scenes on a timeline with captions and camera, rendered to MP4; "remake any video with Claude". V08 is itself made with it [V08, V23].
- **Remotion** (78k★, special licence — free for individuals/small teams): React video; already installed on the server as `remotion-*` skills. Prompt Motion gallery shows "senior motion designer + Remotion engineer… Apple-level product film… NOT a generic SaaS explainer" prompts [V10].
- **Lemo-Opuscar** (lemomo-ai/lemo-opuscar, 27k★): 99 film looks (spy titles, glass product, etc.) as code for Claude Code [V03, V23].
- **Motion-skill workflow** [V16]: one sentence → brief → brand assets in → numbered storyboard table (Timecode / Beat HOOK-SETUP-PROBLEM / What happens / In frame) → approve → code → local 4K render. Same shape as the server's `saas-animation` and `animation-studio` skills.
- **Music-app promo reference** [V28]: a Spotify-style promo built by Claude in ~30 min (library view → track card with reactions → "See what your friends are playing" → logo end card). [V16] also shows a glass Spotify folder. These are the closest references to a Sonomill promo.

### 3.3 3D
- **Blender MCP** (ahujasid/mcp-for-blender, 38k★, GPL-3.0; formerly blender-mcp): Claude drives Blender scenes [V23]. Fits the laptop GPU.
- **3D Model Anything** (wesbos, 3.3k★): iPhone LiDAR scan → editable Three.js room [V23]. Not relevant to Sonomill.
- Low-poly character prompts with animation clips (Idle/Walk/Attack…) [V13]; image → Three.js model [V02].

---

## 4. Security hardening and pre-launch code audits

### 4.1 The 20-hole checklist [V04] (mapped to standard names)
| # | Hole | Standard check |
|---|---|---|
| 1 | Secret keys in website code | secrets scanning; no keys in frontend bundles or repo |
| 2 | Database open to anyone with the link | auth on every DB/API route; no public buckets |
| 3 | Any password works | real credential check |
| 4 | No limit on login tries | rate limiting / lockout |
| 5 | Change one number in the URL, see another user's data | IDOR / object-level authorization |
| 6 | Admin page is just `/admin` | admin behind auth + role check, not obscurity |
| 7 | Trust whatever people type | input validation / output encoding |
| 8 | Uploads accept anything | type/size allow-list, scan, store outside web root |
| 9 | No two-step login | MFA for admin |
| 10 | Test account still live (password 123) | remove seed/test accounts |
| 11 | Errors tell hackers what went wrong | generic errors, detailed logs server-side |
| 12 | Copied code never read | review dependencies and pasted code |
| 13 | Old pages still online | remove dead routes |
| 14 | Payment can be skipped by editing the page | server-side price/state checks |
| 15 | AI chatbot does anything typed into it | prompt-injection limits, no tool access to secrets |
| 16 | Passwords in plain text | bcrypt/argon2 |
| 17 | Anyone can sign up as admin | server-assigned roles |
| 18 | Never updated | dependency updates / Dependabot |
| 19 | No backup | tested backups |
| 20 | No idea it happened | audit logging |

### 4.2 Automated audit tools mentioned
- **Claude Security** (official Anthropic plugin) [V26] — installed on this server (`claude-security:*`).
- `security-guidance` (official plugin), gstack `/cso`, `VibeSec-Skill`, `security-testing`, `/security-review` — all already on the server.
- Vercel `web-design-guidelines` doubles as a UX/a11y audit; AccessLint for WCAG.
- Ponytail benchmark [V07] is a useful method: re-run a tool's claimed benchmark yourself before adopting it.

---

## 5. Prompt engineering, launch and marketing workflows

### 5.1 Reusable prompts (verbatim or near-verbatim)
- **Anti-vibe-coded brief** [V29]: "I do not want my website to look vibe coded. Never use purple gradients, pill-shaped buttons, fake reviews or fake metrics. No vacuous text, emoji icons, em dashes or over-the-top scroll animations. We do not launch until we've connected a custom domain, added a favicon, removed the made-with-AI tag, and added privacy and terms pages."
- **Design hacks block** [V06] (section 2.2) and **20 UI details** [V18] (section 2.3): "Screenshot this list and paste it into Claude."
- **Reference brief** [V30]: "Take inspiration from these design principles [site → principle list] and adapt them to our brand."
- **Motion film brief** [V10]: "You are the senior motion designer, product designer and Remotion engineer for X. Create a genuinely premium, Apple-level product film… This is NOT a generic SaaS explainer."
- **Audit prompts** [S5]: "Review this page against web-design-guidelines." · "Audit this UI for generic patterns. Then polish the essentials." · "Critique this layout and rank the most useful improvements."

### 5.2 Marketing and launch skills
- **coreyhaines31/marketingskills** (65k★, MIT) [V03, V05, V22]: CRO, copywriting, SEO audit, pricing/competitor research, marketing psychology (50+ principles), "marketing council" of debating personas. Counts on screen varied 23–54; check the repo for the current list.
- **Humanizer** (blader/humanizer, 78k★) [V03]: strips AI-writing tells (based on Wikipedia's "Signs of AI writing"). Server already has `humanizer:humanizer`.
- **last30days** for audience research before writing copy [V08, V22].
- **Social carousels**: three strong templates seen (S1 terracotta editorial, S4 deep-blue glass, S5 black/cream/acid-lime "fieldnotes"). Pattern: cover hook → one item per slide with a "Prompt to try" line and a source URL → save/CTA slide.
- **Video hooks that recur**: "Don't [do X] until you've installed these N…", numbered progress tracker (1/5…5/5), the tool's GitHub card with stars, before/after split, a DM keyword CTA. (Sonomill should use the structure, not the DM-bait CTA.)

### 5.3 Things to ignore
DM/comment-gated "links" (V01, V05, V16, V27, V28, S1, S4), paid "systems" (V14), Skool upsells (V04), free-token routers (V26 OmniRoute), "bypass permissions on" (S6), the Discord-gated monster prompt (V13).
