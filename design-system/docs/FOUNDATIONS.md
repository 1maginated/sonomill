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
| `--text-3` | #a8a8a8 | #999da3 | Disabled text, footers. Never for anything a person must read to act |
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

One family: **Manrope** (variable, 200 to 800), falling back to Segoe UI. Code uses `--mono`.

| Role | Size / weight | Token |
|---|---|---|
| Website hero | 64 (40 on phones) / 800, tracking -0.03em | `--fs-hero`, `--fw-display`, `--track-display` |
| Website section heading | 40 (30 on phones) / 800 | `--fs-display` |
| Dialog title | 20 / 700 | `--fs-dialog` |
| Section heading | 18 / 700, tracking -0.01em | `--fs-section` |
| Card title | 15 / 600 | `--fs-title` |
| Body | 14 / 500 (16 in "large text" mode) | `--body-size`, `--fs-body` |
| Buttons, tabs, meta | 13 / 600 | `--fs-small` |
| Captions, pills, badges | 12 / 600. Nothing smaller | `--fs-caption` |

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
