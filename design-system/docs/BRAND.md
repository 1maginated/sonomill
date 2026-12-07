# Brand

## The idea

Sonomill is a **record pressing plant** for your playlists: raw uploads go in one end, clean labelled records come out the other. The logo is the record that comes out.

## Logo

| File | Use |
|---|---|
| brand/logo-color.svg | Default lockup on light backgrounds |
| brand/logo-color-dark.svg | Lockup on dark backgrounds |
| brand/logo-mono.svg, brand/logo-mono-white.svg | One-colour use for app chrome and print |
| brand/mark-*.svg | Transparent mark alone for avatars and small spaces |
| brand/app-icon.svg | Rounded app tile with the mark |
| brand/favicon.svg | Dark browser tile with the mark |

The mark is one continuous signal path: an uneven waveform enters from the left, turns through an S-shaped groove, and leaves as a clean Seal-red line. It ties sound, the Sonomill name, and the move from a loose playlist to an organized library into one shape. There is no detached record dot or decorative plate. The rounded square appears only as the app or favicon tile around the transparent mark.

The wordmark uses lowercase Manrope ExtraBold (800), outlined in the SVGs so it remains consistent without the font installed. In running text the name is written Sonomill.

Clear space: at least half the mark width. Smallest mark: 16 px; lockup: 80 px wide. Below 24 px use the mark alone. Do not stretch, outline, add shadows, or place the lockup over busy art. Use a monochrome variant when colour would compete. To redraw the SVGs, run python design-system/scripts/build_logo.py.

## Press palette

| Token | Colour | Role |
|---|---|---|
| `--brand-night` | `#121212` | Night Port: deepest ground and primary ink |
| `--brand-clay` | `#4A0A16` | Clay: dark red support surface |
| `--brand-kiln` | `#B3122E` | Kiln: deep red emphasis and hover state |
| `--brand-seal` | `#FF2B4B` | Seal: live accent, mark seal, hero band and one brand action |
| `--brand-rose-300` | `#FF627A` | Rose: accent on dark surfaces |
| `--brand-rose-200` | `#FF9AA9` | Light Rose: quiet brand detail |
| `--brand-paper-100` | `#F7C4C9` | Paper: soft highlight and tinted panel |
| `--brand-salt` | `#EFEDE8` | Salt: warm light ground and reverse ink |

The app interface (dashboard and listener page) stays monochrome: neutral greys for grounds, surfaces, glass shells and text (FOUNDATIONS.md), as the maintainer decided on 2 Dec 2026. Salt and Paper are brand colours for the website, social images and print, not app chrome. Seal is used sparingly, with Night Port text on it for contrast. Kiln, Clay and the rose tints are available for illustration, hover states, and focused brand moments.

Allowed: the mark's seal, the website's hero band ("the mill"), one brand call to action per screen on the website or in onboarding, social images and printed matter. Never use brand colours as status meaning, chart series, or body text. Keep dashboard and listener chrome neutral apart from clear focus and selected states.

## Glass

The web dashboard's opt-in Liquid Glass treatment is part of the Sonomill language, not a default surface everywhere. The shell uses a blurred, translucent warm-neutral material over the owner's chosen backdrop; controls and content cards remain solid enough to read. Respect the dashboard's glass intensity setting, keep borders and specular highlights subtle, and honor `prefers-reduced-transparency`, `prefers-contrast` and `prefers-reduced-motion`. Do not imitate Apple's native Liquid Glass controls or use blur behind dense text.

## Voice

Calm and exact. Short sentences, plain words, no exclamation marks. Say what happened and what to do: "2 downloads failed. Open To do." Numbers in digits. "Sonomill" with a capital S in sentences, lowercase only in the wordmark.

## Social and repository images

Salt or `--surface-3` ground, the lockup top left, one ink headline in Manrope 800, and at most one field of Seal. Use Clay and Kiln for depth rather than adding unrelated hues. Size 1280 by 640 for the GitHub social preview.

The current card is `social/sonomill-social-preview.png`, rendered from `social/card.html`; the website uses the same image as `site/social-preview.png` for its `og:image`. The card uses synthetic covers only, with the headline area kept open and the mark kept distinct at small sizes.

## Mascot

**Sona** is the mill mechanic who keeps Sonomill running. She is a young woman with a silver-white high ponytail and one label-red streak in her bangs. She wears a white crop tee with a small record logo, a black work jumpsuit tied at the waist, a red tool belt, fingerless gloves and black work boots. Record headphones rest around her neck, with ear cups shaped like the logo mark. She has two forms: a full-size character for the website, README and social images, and a chibi for empty states, avatars and stickers. She is an original character and must stay clearly her own.

Status: **final design approved by the maintainer (2 Dec 2026)**, replacing the earlier mage concept. The art is in `brand/mascot/`. Her description, colours and the way new poses are made are in [MASCOT.md](MASCOT.md).

Use her for: the website (chibi sprites `site/img/sona-wave.webp`, `sona-wrench.webp`, `sona-thumbs.webp`), README and social images, onboarding and first-run screens, empty states on the listener page ("No requests yet"), release notes and stickers.

Don't use her for: dashboard chrome, error or warning states (she should never look like she is blaming anyone), anything where she would cover data, or in place of the logo. She is an accent, not the brand mark.

Colours: Night Port, Salt, neutral warm greys and the Seal/Kiln red family. At small sizes (under 64 px tall) use the chibi avatar (`chibi/sona-avatar-*.png`), not the full body.
