# Design system audit (2 Dec 2026)

How the three Sonomill surfaces compared before this design system, and what changed.

## Summary

**Surfaces reviewed:** 3 (dashboard, listener page, website) · **Drift found:** 3 palettes, 3 type families, 4 corner styles · **Fixed in this change:** all colour and type drift, logo unified

## Before

| | Dashboard | Listener page (`sonoweb`) | Website (`site`) |
|---|---|---|---|
| Palette | Monochrome greys, hues only on status dots | Warm off-white, **green-teal accent** (#2f6f62) | White, **label red** lead (#e3311b), warm greys |
| Type | Manrope | System UI font | Archivo Expanded + Inter + JetBrains Mono |
| Corners | Cards 24, buttons pills | Cards 14, buttons 10 | Buttons pills, code 10 |
| Logo | Text only | Text "Sonomill" | Record mark + "Sonomill" in Archivo |
| Dark mode | `data-theme` | system setting | system setting |

## Token coverage

| Category | Source of truth | Hardcoded values left |
|---|---|---|
| Colours | `tokens/tokens.css` | Dashboard: `glass.css` and `prefs.js` (known, listed in dashboard/DESIGN.md). Website: inline SVG drawing colours in its script (match the tokens) |
| Spacing | `--s1` to `--s9` | Listener page still uses some literal px paddings; they sit on the 4 px scale |
| Type | Manrope everywhere | none |

## What changed

1. **Listener page:** loads `static/tokens.css`; teal replaced by ink; Manrope bundled; pill buttons, tabs in a grey track, 24 px cards with the card shadow, record logo in the header, favicon. Dark mode now uses the dashboard's dark palette.
2. **Website:** Archivo, Inter and JetBrains Mono replaced by Manrope; greys and dark mode moved to the dashboard's values; label red kept as the brand lead; logo redrawn to the new mark and lowercase wordmark; favicon added.
3. **Dashboard:** unchanged. Its tokens are the reference; a test fails if they drift.

## Priority actions next

1. Replace the colour literals in the dashboard's `glass.css` and `prefs.js` with tokens.
2. When Claude Design has the system, build the GitHub social preview (1280 by 640) and a README banner from it.
3. Mascot art done (2 Dec 2026, see MASCOT.md). Optional later: have an illustrator redraw the final sheet so the art is fully human-made.

## Website follow-up (2 Dec 2026)

- Manrope is now served from `site/fonts/` (the design system's variable file) instead of Google Fonts, so the page makes no third-party requests.
- Label red was still used for "On" in the switches table (status text) and for a second call to action ("Contributing guide"). Both are now ink; the page keeps one red call to action ("Install Sonomill") plus the mill band.
- The mill drawing no longer hard-codes a lighter red (#eb5039); its stations are ink at 18% over the band, so dark mode follows `--brand` too.
- New "Screens" section: the real dashboard and listener page rendered with invented demo data (`design-system/scripts/site-screens/`), so no one's listening or server details are published. Third-party players are named in the text, not pictured.
- Dashboard: the sidebar used a generic disc icon and "Sonomill" in title case; it now shows the Sonomill mark and the lowercase wordmark, and has the brand favicon (it had none).
- Listener page: the active tab lost its pill while hovered, which on phones (where a tapped tab stays hovered) left dark text on a dark ground. Fixed.
- Chibi Sona waves in the hero (`site/img/sona-wave.webp`, a third column on laptops, under the actions on phones), holds a wrench by the install steps and gives a thumbs up by contributing. The full-size art read as too AI-looking on the site (owner, 2 Dec), so the site uses the chibi form only.
