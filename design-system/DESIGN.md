---
name: Sonomill
description: >-
  One look for the admin dashboard, the listener page and the website. Monochrome app chrome, a press-red brand used
  sparingly, Manrope for reading and Oswald for what you glance at, soft rounded cards and pill controls.
source: tokens/tokens.css (the values here are copies; tests/test_design_md.py fails when they drift)
colors:
  # App chrome, light mode. Keys match the CSS custom properties in tokens/tokens.css; "-dark" is the dark-mode value.
  ink: "oklch(14.5% 0.000 0)"
  ink-dark: "oklch(96.7% 0.000 0)"
  ink-raised: "oklch(26.9% 0.000 0)"
  ink-raised-dark: "oklch(90.1% 0.000 0)"
  text: "oklch(19.6% 0.000 0)"
  text-dark: "oklch(95.8% 0.000 0)"
  text-2: "oklch(52.8% 0.000 0)"
  text-2-dark: "oklch(80.8% 0.000 0)"
  text-3: "oklch(73.2% 0.000 0)"
  text-3-dark: "oklch(69.5% 0.010 258)"
  surface: "oklch(100.0% 0.000 0)"
  surface-dark: "oklch(26.0% 0.008 264)"
  surface-2: "oklch(97.3% 0.000 0)"
  surface-2-dark: "oklch(29.3% 0.008 264)"
  surface-3: "oklch(94.3% 0.000 0)"
  surface-3-dark: "oklch(33.2% 0.010 261)"
  chart-1: "oklch(14.5% 0.000 0)"
  chart-2: "oklch(68.6% 0.000 0)"
  chart-3: "oklch(85.5% 0.000 0)"
  sig-ok: "oklch(61.6% 0.137 157)"
  sig-warn: "oklch(66.8% 0.143 73)"
  sig-bad: "oklch(57.9% 0.206 23)"
  # Press palette (brand only). The same in both modes.
  brand-night: "oklch(18.2% 0.000 0)"
  brand-clay: "oklch(27.0% 0.093 16)"
  brand-kiln: "oklch(49.1% 0.189 21)"
  brand-seal: "oklch(64.7% 0.240 20)"
  brand-rose-300: "oklch(70.4% 0.191 14)"
  brand-rose-200: "oklch(79.4% 0.122 11)"
  brand-paper-100: "oklch(86.7% 0.059 12)"
  brand-salt: "oklch(94.6% 0.007 89)"
typography:
  page-title: {fontFamily: Oswald, fontSize: 40px, lineHeight: 44px, fontWeight: 600}
  feature: {fontFamily: Oswald, fontSize: 56px, lineHeight: 56px, fontWeight: 600}
  figure-lg: {fontFamily: Oswald, fontSize: 48px, lineHeight: 52px, fontWeight: 600}
  figure: {fontFamily: Oswald, fontSize: 28px, lineHeight: 32px, fontWeight: 600}
  dialog: {fontFamily: Manrope, fontSize: 20px, lineHeight: 26px, fontWeight: 700}
  section: {fontFamily: Manrope, fontSize: 18px, lineHeight: 24px, fontWeight: 700}
  title: {fontFamily: Manrope, fontSize: 16px, lineHeight: 22px, fontWeight: 700}
  lead: {fontFamily: Manrope, fontSize: 16px, lineHeight: 24px, fontWeight: 500}
  body: {fontFamily: Manrope, fontSize: 14px, lineHeight: 20px, fontWeight: 500}
  small: {fontFamily: Manrope, fontSize: 13px, lineHeight: 18px, fontWeight: 600}
  caption: {fontFamily: Manrope, fontSize: 12px, lineHeight: 16px, fontWeight: 600}
rounded:
  shell: 36px
  side: 28px
  card: 24px
  tile: 18px
  row: 14px
  pill: 999px
spacing:
  s1: 4px
  s2: 8px
  s3: 12px
  s4: 16px
  s5: 20px
  s6: 24px
  s7: 32px
  s8: 48px
  s9: 72px
---

# Sonomill design

This file is the short version an agent or designer reads first ("use `design-system/DESIGN.md`"). The values live in
[`tokens/tokens.css`](tokens/tokens.css); code uses the token names (`var(--ink)`), never the raw values. The longer
rules are in [FOUNDATIONS.md](docs/FOUNDATIONS.md), [COMPONENTS.md](docs/COMPONENTS.md) and [BRAND.md](docs/BRAND.md).
The dashboard is the reference implementation. Colours are given in OKLCH here; `tokens.css` keeps the same colours
as hex.

## Principles

1. **Monochrome first.** Ink on near-white, or near-white on charcoal in dark mode. Colour never carries meaning alone.
2. **Honest states.** Every section says how old its data is, counts while it waits, and says "unavailable" with a reason.
3. **Calm by default.** Nothing to do shows one calm line, not an empty table.
4. **Phone first.** Everything works at 375 px with no sideways scroll; touch targets are 44 px.
5. **Plain words.** "Updated 2 min ago". No jargon, no exclamation marks.

## Colors

App chrome (dashboard, Admin tab, listener page) is neutral grey. The press palette is for the brand, the website and
print. Light and dark values are in the front matter; dark mode is chosen by `data-theme` or the system setting.

| Token | Role |
|---|---|
| `--ink` | The strongest colour: primary buttons, hero cards, badges, the "needs you" calm line |
| `--ink-raised` | Hover on ink buttons |
| `--text` | Body text (contrast on `--surface`: over 15:1) |
| `--text-2` | Summaries, meta, placeholders (5.3:1 on white, still readable) |
| `--text-3` | Disabled text, icons and outlines only. Never for something a person must read to act |
| `--text-meta` | Small facts people read: times, counts, notes, footers. 4.5:1 on every surface |
| `--surface` | Cards, dialogs, the selected tab |
| `--surface-2` | Wells: inputs, calm lines, stats, chips |
| `--surface-3` | The page ground behind cards, the segmented control track |
| `--line`, `--line-strong` | Hairlines and control borders (7% and 14% ink) |
| `--chart-1` to `--chart-3` | Data series, strongest first. Three greys, never brand red |
| `--sig-ok`, `--sig-warn`, `--sig-bad` | Only on a status dot or an alert row's left edge, and only when the owner turns hues on (`data-signal="hue"`) |
| `--sig-bad-text` | An error said in words. The dot keeps `--sig-bad` |
| `--brand-seal` | Seal red. The mark's sparkle, the website's hero band, at most one brand call to action per screen on the website or in onboarding. Night Port text on it |
| `--brand-kiln`, `--brand-clay`, `--brand-rose-*`, `--brand-paper-100` | Illustration, website hover states and tinted brand panels |
| `--brand-night`, `--brand-salt` | The website's ink and warm paper ground, social images, print |

Never: brand colours as status, chart series or body text; brand red anywhere in dashboard or listener chrome (including
mockups of the app on the website); raw hex outside `tokens.css`.

## Type

Two families, self-hosted, SIL Open Font License: **Manrope** for everything you read, **Oswald** (always 600, tracking
0) only for what you glance at: page titles, numbers and the now-playing title. Code uses `--mono`. Every size comes with
its line height (`--fs-*` with `--lh-*`); nothing is smaller than 12 px. Numbers that change use `tabular-nums`.

| Role | Tokens | Phones (767 px and below) |
|---|---|---|
| Page title | `--fs-page` / `--lh-page` | 30 / 34 |
| Now-playing title | `--fs-feature` / `--lh-feature` | 36 / 40 |
| The one big number on a card | `--fs-figure-lg` / `--lh-figure-lg` | 40 / 44 |
| Numbers and stats | `--fs-figure` / `--lh-figure` | same |
| Dialog title, Today headline | `--fs-dialog` / `--lh-dialog` | same |
| Section heading (tracking -0.01em) | `--fs-section` / `--lh-section` | same |
| Card title | `--fs-title` / `--lh-title` | same |
| Listener page text, phone inputs | `--fs-lead` / `--lh-lead` | same |
| Body, rows (16 in "large text" mode) | `--fs-body` / `--lh-body` | same |
| Buttons, tabs, meta | `--fs-small` / `--lh-small` | same |
| Captions, pills, badges | `--fs-caption` / `--lh-caption` | same |

The website adds `--fs-hero` 64 (40 on phones) and `--fs-display` 40 (30), in Oswald, and may use weight 800 for those.

## Spacing

One 4 px scale, `--s1` (4) to `--s9` (72). Card padding is `--pad` (20, 16 on phones, 14 compact); the gap between cards
is `--gap` (20, 16 under 1440 px, 14 compact). Use the scale; never a new number like 10 or 18.

## Radius

Outer things are rounder than what they hold: shell 36, sidebar 28, **card 24**, tile 18, row 14, pill 999. On phones
cards drop to 20 and tiles to 16. Buttons, tabs, chips, inputs and toasts are pills. Nested corners follow
inner = outer - padding.

## Shadow

Two shadows only: `--shadow-card` for cards (barely there) and `--shadow-pop` for menus, dialogs and toasts. In dark
mode depth comes from a lighter surface, not a darker shadow. Nothing else casts a shadow.

## Glass

Liquid Glass ([`tokens/glass.css`](tokens/glass.css), BRAND.md, Glass) is a material for **cards, nav bars and buttons
only**: floating cards and players over a picture, the navigation and tab bars, and capsule buttons on top of them.
Toasts and modals that float over those may use it too. It is not a page background, not a table, and not a substitute
for solid content surfaces.

- Dense text sits on the thicker fill (`--g-fill-2`) or a solid surface, never on the thinnest glass.
- Depth comes from the bright rim and one soft shadow. The seal red is never a glass tint; glass takes its colour from
  what is behind it.
- Honour the dashboard's glass slider, `prefers-reduced-transparency` (solid panels, no blur), `prefers-contrast` and
  `prefers-reduced-motion` (no tilt or drift). Don't copy Apple's native controls.

## Components

React versions in [`src/components`](src/components), the same pieces as plain JavaScript in the dashboard
(`dashboard/static/app/js/ui/`), with the same class names. Details in [COMPONENTS.md](docs/COMPONENTS.md).

| Component | Rule |
|---|---|
| Button | Pill. One `primary` (ink) per view. `brand` (seal) only on the website and in onboarding |
| IconButton | Always has a `label`: its accessible name and tooltip |
| Card | Every section is a card. Freshness goes in `meta`. At most one `dark` card per page |
| Pill, Badge, Chip | Short status, counts, filters. A chip with an action is a toggle (`aria-pressed`) |
| StatusDot | Shape carries the meaning, with a word for screen readers. Never a bare red or green dot |
| SegmentedControl | Page tabs and either/or settings; arrow keys, Home and End |
| Input | Label always visible; an error replaces the hint and sets `aria-invalid` |
| Calm, Empty, Unavailable, Waiting | The four honest states. Unavailable always gives the reason; Waiting says the server is slow after 20 s |
| Toast | Short confirmations in a polite live region. A destructive action's toast offers Undo |
| Modal | Escape and the scrim close it; a bottom sheet on phones |

Every component handles hover (one surface step), focus (2 px ink outline, 2 px offset), selected, disabled
(`--text-3` on `--surface-2`), loading (`Waiting` or a skeleton bar) and error states.

## Motion

`--ease` (150 ms) for hover and selection. Spinners, pulses and skeleton shimmer stop under `prefers-reduced-motion`.

## Check before you ship

At 375 px and 1440 px, in light and dark: no sideways scroll, 44 px targets on touch, a visible focus ring on every
control, status in shape and words, no brand red in app chrome, and every new section showing its waiting,
unavailable, calm and freshness states.
