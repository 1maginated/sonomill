# Brand

## The idea

Sonomill takes loose uploads and puts them in orbit as a clean, tagged library. The mark says that in one picture: a music note with its own planet ring, leaning forward like it is already moving, and one small red sparkle for the moment a song lands.

## Logo

Picked by the maintainer on 7 Dec 2026 (the "orbit note" sketches, round 5), redrawn as geometric vector art.

| File | Use |
|---|---|
| brand/logo-color.svg | Default lockup on light backgrounds |
| brand/logo-color-dark.svg | Lockup on dark backgrounds |
| brand/logo-mono.svg, brand/logo-mono-white.svg | One-colour use for app chrome and print |
| brand/mark-*.svg | The mark alone, transparent, 48 px and up |
| brand/mark-small-*.svg | Heavier cut of the mark for 16 to 40 px: thicker ring, wider gap, bigger sparkle |
| brand/wordmark-*.svg | The wordmark alone, for places that already show the mark |
| brand/app-icon.svg, brand/app-icon-light.svg | Rounded app tiles (ink and paper) with the mark |
| brand/favicon.svg | 32 px ink tile with the small cut |

**Mark.** Two beamed eighth notes lean forward 9 degrees. Their heads stay true ellipses; only the stems and beam lean. A tilted ring (-18 degrees) circles the note like a planet ring: it passes behind the beam and in front of the stems, with a clear gap where it crosses. The ring is thicker at the front and thinner behind, which gives it depth without shading. A four-point sparkle with curved sides sits top left in the brand red. Without the ring, the sparkle and the lean it would be a generic note, so never drop them, except that the 16 px favicon may lose the sparkle if a platform renders it as a smudge.

**Wordmark.** SONOMILL in Oswald SemiBold capitals (SIL Open Font License, `fonts/Oswald-var.woff2`), leaning 9 degrees with the note. The foot of the last L runs out into a blade, the ring's motion leaving the word. It is outlined in the SVGs so it looks the same without the font. In running text the name is written Sonomill.

**Colour.** Ink `#171616` (oklch 20.4% 0.003 17) for the note and ring, paper `#F5F6F6` on dark grounds, and seal red `#D02229` (oklch 55.3% 0.206 26) for the sparkle only. These are the Oto Press brand colours, and since 16 Dec 2026 the token palette below uses them too. The React `<Mark>` and `<Logo>` take their colours from `--ink` and `--brand`, so they follow the tokens.

**Size and space.** Clear space at least the height of the sparkle (about a tenth of the mark's width) on every side. Full mark from 48 px tall; below that use the small cut (`<Mark>` switches by itself under 40 px). Lockup at least 96 px wide. Do not stretch, recolour the ring, add shadows or outlines, separate the sparkle from the note, or place the logo over busy art.

**Motion (proposal, not built).** On play, the sparkle twinkles once (scale 0.6 to 1, 300 ms) and the note settles back from a 2 degree overshoot. Nothing loops. Honour `prefers-reduced-motion`.

To redraw every SVG and the component art (`src/components/logoArt.js`), change the numbers at the top of `scripts/build_logo.py` and run `python design-system/scripts/build_logo.py`.

## Press palette

| Token | Colour | Role |
|---|---|---|
| `--brand-night` | `#171616` | Night Port (ink): deepest ground and primary ink |
| `--brand-clay` | `#6E0B10` | Clay: dark red support surface |
| `--brand-kiln` | `#910E16` | Kiln: deep red emphasis and hover state |
| `--brand-seal` | `#D02229` | Seal: live accent, mark seal, hero band and one brand action |
| `--brand-rose-300` | `#FF5157` | Rose: accent on dark surfaces |
| `--brand-rose-200` | `#FF9C92` | Light Rose: quiet brand detail |
| `--brand-paper-100` | `#F8C5BF` | Paper: soft highlight and tinted panel |
| `--brand-salt` | `#F5F6F6` | Salt (paper): light ground and reverse ink |

The app interface (dashboard and listener page) stays monochrome: neutral greys for grounds, surfaces, glass shells and text (FOUNDATIONS.md), as the maintainer decided on 2 Dec 2026. Salt and Paper are brand colours for the website, social images and print, not app chrome. Seal is used sparingly, with Salt (paper) text on it for contrast (4.9:1; Night Port on the darker Oto Press red would be 3.4:1). Kiln, Clay and the rose tints are available for illustration, hover states, and focused brand moments.

Allowed: the mark's seal, the website's hero band ("the mill"), one brand call to action per screen on the website or in onboarding, social images and printed matter. Never use brand colours as status meaning, chart series, or body text. Keep dashboard and listener chrome neutral apart from clear focus and selected states.

## Glass

Liquid Glass is how Sonomill looks on screens: the website, the dashboard and the listener page share one material,
defined in [`tokens/glass.css`](../tokens/glass.css) and taken from the dashboard's `glass.css` and `refract.js`. A panel
is a light blur with boosted saturation, a bright top rim, one soft shadow, and a sheen that follows the light (the
pointer on the website, the wallpaper's brightest spot in the dashboard). In Chromium, the edges of hero panels bend
what is behind them through an SVG displacement map.

The press stays in charge: Oswald headlines leaning 9 degrees, paper and ink, one seal red, halftone, the kana margin
notes. Glass softens the frame around them. Since 8 Dec 2026 the website uses rounded glass panels instead of the hard
3 px boxes of the first Oto Press site, Manrope for reading text and Plex Mono only for code and small data, so the
site and the app read as one product.

- Glass is for things that float: navigation, players, cards over a picture or the red sun, toasts, modals. Dense text
  sits on the thicker fill (`--g-fill-2`) or a solid app surface.
- Nested radius: inner = outer - padding. Capsule buttons and tabs, as in the dashboard.
- The seal is never a glass tint. Glass takes its colour from what is behind it: the sun on the website, the user's
  wallpaper in the dashboard.
- On the website, a 3D sun with the logo's planet ring sits behind the page and moves with scroll. In the app the
  wallpaper plays that role. Brand red stays out of app chrome, including the mockups of the app on the website.
- Respect the dashboard's glass slider, and honour `prefers-reduced-transparency` (solid panels), `prefers-contrast`
  and `prefers-reduced-motion` (no tilt, no drift). Do not copy Apple's native controls.

## Voice

Calm and exact. Short sentences, plain words, no exclamation marks. Say what happened and what to do: "2 downloads failed. Open To do." Numbers in digits. "Sonomill" with a capital S in sentences, lowercase only in the wordmark.

## Social and repository images

Oto Press, like the website: paper ground, a 4 px ink frame, the lockup top left, one ink headline in Oswald 700 capitals leaning 9 degrees (the middle line outlined), and one plain red sun disc with the mark beside it, its sparkle kept off the red. Size 1280 by 640 for the GitHub social preview.

The current card is `social/sonomill-social-preview.png`, rendered from `social/card.html`; the website uses the same image as `site/social-preview.png` for its `og:image`. It uses the website's own fonts and logo files from `site/`, so it always matches the site.

## Mascot

**Sona** is the mill mechanic who keeps Sonomill running. She is a young woman with a silver-white high ponytail and one label-red streak in her bangs. She wears a white crop tee with a small record logo, a black work jumpsuit tied at the waist, a red tool belt, fingerless gloves and black work boots. Record headphones rest around her neck, with ear cups shaped like the logo mark. She has two forms: a full-size character for the website, README and social images, and a chibi for empty states, avatars and stickers. She is an original character and must stay clearly her own.

Status: **final design approved by the maintainer (2 Dec 2026)**, replacing the earlier mage concept. The art is in `brand/mascot/`. Her description, colours and the way new poses are made are in [MASCOT.md](MASCOT.md).

Use her for: the website (a hidden slot in the hero, `figure.sona` in `site/index.html`, waits for her redesigned art as `site/img/sona-hero.webp`), README and social images, onboarding and first-run screens, empty states on the listener page ("No requests yet"), release notes and stickers.

Don't use her for: dashboard chrome, error or warning states (she should never look like she is blaming anyone), anything where she would cover data, or in place of the logo. She is an accent, not the brand mark.

Colours: Night Port, Salt, neutral warm greys and the Seal/Kiln red family. At small sizes (under 64 px tall) use the chibi avatar (`chibi/sona-avatar-*.png`), not the full body.
