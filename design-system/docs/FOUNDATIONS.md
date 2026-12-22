# Foundations

Values live in [`../tokens/tokens.css`](../tokens/tokens.css). This page says when to use which.

## Principles

1. **Monochrome first.** Ink on near-white. Colour never carries meaning on its own.
2. **Honest states.** Every section says how old its data is, counts while it waits, and says "unavailable" with a reason instead of a blank or a zero.
3. **Calm by default.** When nothing needs attention, show one calm line, not an empty table.
4. **Phone is a first-class size.** Everything works at 375 px with no sideways scroll.
5. **Plain words.** "Updated 2 min ago", "Navidrome unavailable. The server did not answer in 20 seconds." No jargon, no exclamation marks.

## Colour

| Token | Light | Dark | Use |
|---|---|---|---|
| `--ink` | #0a0a0a | #f4f4f4 | The strongest colour: primary buttons, hero cards, badges, the "needs you" calm line |
| `--text` | #151515 | #f1f1f1 | Body text |
| `--text-2` | #6b6b6b | #c0c0c0 | Summaries, meta, placeholders |
| `--text-3` | #a8a8a8 | #999da3 | Disabled text, icons, outlines. Never for anything a person must read to act |
| `--text-meta` | #6b6b6b | #a6aab0 | Small facts people read: times, counts, notes, footers |
| `--sig-bad-text` | #c42532 | #ff7f88 | An error said in words |
| `--surface` | #ffffff | #222428 | Cards, dialogs, the selected tab |
| `--surface-2` | #f6f6f6 | #2a2c30 | Wells: inputs, calm lines, stats, chips |
| `--surface-3` | #ececec | #33363b | The page ground behind cards, the segmented control track |
| `--line`, `--line-strong` | 7% / 14% black | 9% / 18% white | Hairlines and control borders |
| `--brand` | #ff2b4b | #ff2b4b | **Seal red. Brand only** (see BRAND.md); Night Port is its text colour |
| `--sig-ok/warn/bad` | green / amber / red | same | Only on a status dot or an alert row's left edge, only when the owner turns hues on (`data-signal="hue"`) |
| `--chart-1/2/3` | three greys | three greys | Data, strongest series first |

The dashboard also has an opt-in glass shell (`--shell*`, `--backdrop`, `--blur`) for its frame; other surfaces use `--surface-3` as the ground. It respects the user's glass setting and system reduced-transparency preference. The shared glass material for floating panels (website, dashboard cards, listener page) is in `tokens/glass.css`; see BRAND.md, Glass.

The supporting press palette is `--brand-night` #121212, `--brand-clay` #4A0A16, `--brand-kiln` #B3122E, `--brand-seal` #FF2B4B, `--brand-rose-300` #FF627A, `--brand-rose-200` #FF9AA9, `--brand-paper-100` #F7C4C9 and `--brand-salt` #EFEDE8. See [BRAND.md](BRAND.md) for roles.

## Type

A pairing, the same on the dashboard, its Admin tab and the listener page (9 Dec 2026):

- **Manrope** (`--font`, variable 200 to 800, falling back to Segoe UI) for everything you read: body, rows, buttons, labels and every heading below the page title.
- **Oswald** (`--display`, variable 200 to 700, falling back to Arial Narrow) only for what you glance at: the page title, numbers and stats, the now-playing title and the avatar initial. Always weight 600 (`--fw-press`), tracking 0, never for a sentence or a list item's name.
- Code uses `--mono`.

Every size comes with its own line height (`--fs-*` with `--lh-*`). Use the tokens; a raw `px` font size in app CSS fails `tests/test_design_tokens.py`.

| Role | Face | Size / line / weight | Tokens |
|---|---|---|---|
| Page title | Oswald | 40/44 (30/34 on phones) / 600 | `--fs-page`, `--lh-page` |
| Now-playing title | Oswald | 56/56 (36/40 on phones) / 600 | `--fs-feature`, `--lh-feature` |
| Big number (one per card) | Oswald | 48/52 (40/44 on phones) / 600 | `--fs-figure-lg`, `--lh-figure-lg` |
| Number, stat | Oswald | 28/32 / 600 | `--fs-figure`, `--lh-figure` |
| Dialog title, Today headline | Manrope | 20/26 / 700 | `--fs-dialog`, `--lh-dialog` |
| Section heading | Manrope | 18/24 / 700, tracking -0.01em | `--fs-section`, `--lh-section` |
| Card title | Manrope | 16/22 / 700 | `--fs-title`, `--lh-title` |
| Listener page text, phone inputs, callouts | Manrope | 16/24 / 500 | `--fs-lead`, `--lh-lead` |
| Body, rows | Manrope | 14/20 / 500 (16 in "large text" mode) | `--fs-body`, `--lh-body` |
| Buttons, tabs, meta | Manrope | 13/18 / 600 | `--fs-small`, `--lh-small` |
| Captions, pills, badges | Manrope | 12/16 / 600. Nothing smaller | `--fs-caption`, `--lh-caption` |
| Website hero, website section heading | Oswald | 64 and 40 (40 and 30 on phones) | `--fs-hero`, `--fs-display` |

Weights: 500 text (`--fw-regular`), 600 strong (`--fw-strong`), 700 headings and bold (`--fw-heading`), 600 for every Oswald use (`--fw-press`). 800 is for the website only.

Numbers that change (counts, stats) use `font-variant-numeric: tabular-nums`.

## Space

A 4 px scale: `--s1` 4, `--s2` 8, `--s3` 12, `--s4` 16, `--s5` 20, `--s6` 24, `--s7` 32, `--s8` 48, `--s9` 72. Card padding is `--pad` (20, 16 on phones, 14 compact); gaps between cards are `--gap`.

## Shape

Outer things are rounder than what they hold: shell 36, sidebar 28, **card 24**, tile 18, row 14, pill 999. On phones cards drop to 20 and tiles to 16. Buttons, tabs, chips, inputs and toasts are pills.

## Elevation

`--shadow-card` for cards (barely there), `--shadow-pop` for menus, dialogs and toasts. Nothing else casts a shadow.

## Motion

`--ease` (150 ms) for hover and selection. Spinners and pulses stop under `prefers-reduced-motion`.

## Modes

Attributes on `<html>`: `data-theme` (light, dark; none follows the system), `data-density="compact"`, `data-text-size="large"`, `data-signal="hue"`. `prefers-contrast: more` turns hairlines to ink; `prefers-reduced-transparency` makes the glass solid.

## Breakpoints

1920 and up, 1439, 1279 (dashboard sidebar to icons), 1023 (sidebar to drawer, one column), 767 (phone: 44 px targets, smaller radii and padding).
