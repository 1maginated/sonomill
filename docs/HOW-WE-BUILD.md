# How we build Sonomill

The working rules every Claude thread, Codex run or human contributor follows when changing Sonomill. They turn the
Claude-tips vault (PR #33; kept outside the public repo since the Dec 2026 cleanup)
into day-to-day practice for **design, development, AI work, docs and ops**, not only security. Where each rule
lands on the roadmap is in [`ROADMAP.md`](ROADMAP.md#vault-practices-by-phase).

Vault item ids (V06, S2, TOOL-01...) point to the source tip in that vault, which is in the git history before the cleanup.

## Where the tools live

| Tool | Where it is installed | Use it for |
|---|---|---|
| Impeccable (`/critique`, `/audit`, `/polish`, `/harden`, `/distill`...) | server PC, user global | every UI change before it ships |
| Taste Skill | server PC, user global | art direction dials on new screens and the website |
| DESIGN.md format (Awesome DESIGN.md) | reference only | the hand-off file for the design system (`design-system/DESIGN.md`, after the brand pick) |
| unslop | server PC, user global | auditing existing pages and copy for generic "AI" tells |
| Vercel `web-design-guidelines` | server PC, user global | UX, accessibility and performance audit of the site, dashboard and listener page |
| gsap-skills | this repo, `.claude/skills/gsap-*` | any GSAP or ScrollTrigger animation (website, promo) |
| HyperFrames | laptop (render), skills on server | promo video as HTML + GSAP scenes |
| Claudex Loop | server PC, user global | Codex attacks a `PLAN.md` before code is written |
| `claude-automation-recommender` (claude-code-setup) | server PC, user global | one-off scan that suggests hooks, skills and subagents for this repo |
| Already on every machine | Superpowers, Matt Pocock skills (`grill-me`, `tdd`, `code-review`, `diagnosing-bugs`), `frontend-design`, `claude-security`, `humanizer` | planning, tests, review, debugging, security, prose |

Cloud threads that cannot reach the server's user-global skills use the closest built-in skill instead
(`frontend-design`, `ui-design-review:*`, `design-skills:*`, `website-design:*`, `humanizer`) and say so in the PR.

### Skills cloud threads can use (checked 9 Dec 2026)

Cloud threads see a larger skill set than the server PC. Use these where they fit; the left column says when.

| When | Skill | Instead of / adds |
|---|---|---|
| A Must plan needs attacking before code, away from the server PC | `zizi-skills:adversarial-review`, `mattpocock-skills:grilling` | stands in for Claudex Loop |
| UI review before a PR | `ui-design-review:review` / `polish` / `compare`, `design-skills:design-critique` | stands in for Impeccable `/audit` and `/critique` |
| Accessibility | `design-skills:accessibility-audit`, `design:accessibility-review` | stands in for AccessLint |
| Anything using Liquid Glass | `anthropic-skills:liquid-glass-design` | read with `design-system/tokens/glass.css` |
| Labels, empty states, error text | `design-skills:ux-writing`, `zizi-skills:plain-language`, then `humanizer` | |
| Model memory for the hardware table or a new model | `huggingface-skills:hf-mem` | a computed figure instead of a guess |
| Research a model, tool or paper | `mattpocock-skills:research`, `huggingface-skills:huggingface-papers` | still verify claims yourself (V07) |
| Self-review | `code-review`, `simplify`, `security-review`, `claude-security:claude-security` | |
| Keep `CLAUDE.md` current after a rule changes | `claude-md-management:claude-md-improver` | |
| Writing a skill or agent instructions | `mattpocock-skills:writing-for-agents`, `anthropic-skills:skill-creator` | |
| Website SEO and AI-search visibility | `searchfit-seo:technical-seo`, `seo-audit`, `schema-markup`, `ai-visibility` | |
| Launch posts and replies (owner posts) | `social-media-skills:reddit-marketing`, `campaign-and-launch-planning`, `community-management` | then `humanizer` |
| Promo video and cut-downs | `anthropic-skills:saas-animation`, `social-media-skills:short-form-video-script`, `youtube-shorts`, `anthropic-skills:video-perception` | |

Skills seen but not for Sonomill: product tracking and analytics (a self-hosted app should not phone home), sales,
CRM and paid-ads skills.

## 1. Every change: plan before code (playbook 1.1)

1. **Small fix (one file, obvious cause):** write the failing test first (`tdd`), fix, run the tests.
2. **Bug with an unclear cause:** `superpowers:systematic-debugging` or `diagnosing-bugs`. Reproduce and measure
   before changing anything. Write the cause in the PR.
3. **Feature or anything touching more than one part (sonoweb, dashboard, scheduler, models):**
   - brainstorm, then a written plan (`superpowers:brainstorming` then `writing-plans`);
   - a clarify step: list the open questions and settle them with the owner in one batch of 3-4 questions
     (owner rule), or with `grill-me` when the owner is away and the answer is in docs or memory;
   - for Must items and anything with security or data-loss risk, run **Claudex Loop**: Codex reviews `PLAN.md`
     and the plan is revised until both agree. This moves the Codex audit *before* the code instead of after it
     (BUG-01..13 were all found after merge).
4. **Research free tools first** (owner rule) and verify claims yourself (V07: re-run a tool's benchmark before
   trusting it).

## 2. Every change: verify before done

- Run `python -m unittest discover -s tests` (what CI runs). Add a test for every bug fixed.
- UI change: open it in a real browser at 375 px and desktop, light and dark, and attach screenshots to the PR.
- Self-review with `code-review` (or `superpowers:requesting-code-review`) before asking the owner to merge.
- GitHub `main` is the source of truth. After merge, port to `C:\navidrome`; backups of replaced files go
  **outside** served folders (SEC-01).
- Never start Docker from a Claude shell (owner rule after the 2 Dec outage).
- Repo hooks in `.claude/settings.json` (script `.claude/hooks/guard.py`) enforce three of these for Claude Code:
  a `git commit` runs the test suite first (about 1-2 minutes) and is refused if it fails; commands that start Docker
  are refused; writing a `*.bak*` file into `site/`, `dashboard/static/` or `sonoweb/static/` is refused. They need
  `python` on the PATH; set `SONOMILL_HOOKS_SKIP_TESTS=1` to skip the test run once you have just run it.

## 3. UI and design work (dashboard, listener page, Admin tab, website)

Owner rule: every UI change uses a proper web design skill. The order that worked best across the vault (playbook 2.5):

1. **Reference:** follow `dashboard/DESIGN.md` and `design-system/` (tokens are the only place for raw colours).
   Keep Liquid Glass and wallpaper-adaptive colours (owner, 7 Dec). Brand colour, logo and type are decided in the
   brand thread (Oto Press direction picked); do not invent them in feature work.
2. **Direction:** Taste Skill dials at low boldness, medium motion, medium density for app screens (matches the
   Pinterest board: 89% mono or muted, minimal).
3. **Build** with these details (V06, V18), which apply whatever the brand is:
   - nested radius `inner = outer - padding`; borders in alpha, not solid greys;
   - new colours and gradients in **OKLCH** (`linear-gradient(in oklch, ...)`); dark-mode depth comes from lighter
     surfaces, not shadows;
   - `100dvh`, never `100vh`; `text-wrap: balance` on headings; `font-variant-numeric: tabular-nums` on every count,
     time and size;
   - skeleton placeholders while data loads, optimistic updates with an **undo toast** for reversible actions
     (flag a cover, approve a request, remove a song from a mix), keyboard hints where a power user repeats an action;
   - tap targets at least `--hit` (44 px on touch) even when the visual is smaller; safe-area insets on phones;
   - animations are interruptible and respect `prefers-reduced-motion`.
4. **Reject slop** (playbook 2.1): no default-sans-everywhere, no purple or glowing gradients, no cards inside cards,
   no identical three-card grids, no emoji as icons, no pill buttons by default, no fake metrics or invented
   testimonials. Real screenshots and real numbers only.
5. **Audit before the PR:** Impeccable `/audit` + `/critique`, then `web-design-guidelines`. Fix the top findings,
   list the rest in the PR.
6. **Verify** in a browser (step 2 above).

Motion on the website and promo uses GSAP with the repo's `gsap-skills`; one subtle hero timeline and scroll
reveals that run once, not "over the top" scroll effects.

## 4. Copy and docs (README, INSTALL, docs/, site text, Admin help text)

- Plain words, short sentences, say what the thing does. Run `humanizer` or unslop's copy check on new user-facing
  text: no "delve / testament / landscape / showcasing", no filler, no em dashes.
- Every claim on the website must be true on a fresh install (no fake numbers, V29).
- New docs get a one-line "when to read this" at the top and a link from the README or `docs/`.

## 5. AI and model work (recommendations, playlist box, tagging, covers)

- **Measure first** (V07): before changing a prompt, weight or model, run a fixed test set and record the numbers;
  change one thing; re-run. Example: TODO-04 uses 20 fixed playlist-box prompts and records genre share.
- **Big model plans, small model works, a check verifies** (V17): the laptop's big model plans or judges; the
  server's small model does bulk work; a deterministic check (schema, allow-list, song exists) gates the output.
  Artist lookup stays on the 27B.
- Model output only ever selects or labels songs; it never gets tool access, file paths or secrets (hole 15).
- No terse-output modes (Ponytail, Caveman) for open-ended or design work; they drop the "fill the gaps" behaviour.
- Heavy models download only when their switch is on; CPU-only installs must still work.

## 5a. Launch and marketing copy

- The owner posts everything personally; agents draft. Drafts follow [LAUNCH.md](LAUNCH.md) (places, order, norms).
- Say plainly that Sonomill was built with AI help. Frame it as **your own playlists into your own library**.
- Every claim in a post must be true on a fresh install today; no star counts, no "fastest", no invented quotes.
- Run drafts through `humanizer`; a post that reads as AI-written loses trust in self-hosting communities.

## 6. Video and promo

`saas-animation` brief, then a numbered storyboard table (Timecode / Beat / What happens / In frame, V16), owner
approves, then build in HyperFrames (HTML + GSAP) and render on the laptop. Only real UI captures and real library
covers. Check the render with `video-perception` frame sampling before publishing.

## 7. Thread hygiene

- One thread per goal; hand off with a short summary before about 300k tokens (owner rule; V17 says compact
  at about 40-60% of context).
- Save lasting facts to project memory in the turn you learn them.
- Every PR says which skills were used and what was verified.
