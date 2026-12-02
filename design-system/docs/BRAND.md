# Brand

## The idea

Sonomill is a **record pressing plant** for your playlists: raw uploads go in one end, clean labelled records come out the other. The logo is the record that comes out.

## Logo

| File | Use |
|---|---|
| `brand/logo-color.svg` | Default lockup on light backgrounds |
| `brand/logo-color-dark.svg` | Lockup on dark backgrounds |
| `brand/logo-mono.svg`, `brand/logo-mono-white.svg` | One-colour use: app chrome, small print, stamps, places where red would compete |
| `brand/mark-*.svg` | The mark alone: avatars, small spaces |
| `brand/app-icon.svg` | App and PWA icon, social avatar (white record on an ink square) |
| `brand/favicon.svg` | Browser tab; follows light and dark |

**The mark:** an ink disc with two faint grooves, a label-red centre and the spindle hole. **The wordmark:** "sonomill" in lowercase Manrope ExtraBold (800), tracking -0.03em, outlined in the SVGs so it looks the same without the font. In running text the name is written "Sonomill".

- Clear space around the logo: at least the radius of the label (about a third of the mark's height).
- Smallest size: mark 16 px, lockup 80 px wide. Below 24 px use the mark alone, and from 16 px the favicon drops the grooves.
- Don't recolour the label to anything but label red or (mono) the background colour. Don't stretch, outline, add shadows or put the lockup on a busy photo.
- To redraw: `python design-system/scripts/build_logo.py`.

## Label red

`--brand`: #e3311b on light, #ff5a3f on dark, with white text on it.

Allowed: the logo's label, the website's hero band ("the mill"), one brand call to action per screen on the website or in onboarding ("Get Sonomill"), social images and printed matter.

Not allowed: dashboard or listener page chrome, status (use the status tokens), charts, links, body text, large backgrounds in an app.

## Voice

Calm and exact. Short sentences, plain words, no exclamation marks. Say what happened and what to do: "2 downloads failed. Open To do." Numbers in digits. "Sonomill" with a capital S in sentences, lowercase only in the wordmark.

## Social and repository images

White or `--surface-3` ground, the lockup top left, one ink headline in Manrope 800, and at most one band of label red. Size 1280 by 640 for the GitHub social preview.

The current card is `social/sonomill-social-preview.png`, rendered from `social/card.html` (open it in Chromium at 1280 by 640 and screenshot, or see `social/PHILOSOPHY.md`). The website uses the same image as `site/social-preview.png` for its `og:image`. The left edge of the red band is kept free so Sona can stand in front of the record once her final art exists.

## Mascot

**Sona** is the mill mechanic who keeps Sonomill running. She is a young woman with a silver-white high ponytail and one label-red streak in her bangs. She wears a white crop tee with a small record logo, a black work jumpsuit tied at the waist, a red tool belt, fingerless gloves and black work boots. Record headphones rest around her neck, with ear cups shaped like the logo mark. She has two forms: a full-size character for the website, README and social images, and a chibi for empty states, avatars and stickers. She is an original character and must stay clearly her own.

Status: **final design approved by the maintainer (2 Dec 2026)**, replacing the earlier mage concept. The art is in `brand/mascot/`. Her description, colours and the way new poses are made are in [MASCOT.md](MASCOT.md).

Use her for: the website (chibi sprites `site/img/sona-wave.webp`, `sona-wrench.webp`, `sona-thumbs.webp`), README and social images, onboarding and first-run screens, empty states on the listener page ("No requests yet"), release notes and stickers.

Don't use her for: dashboard chrome, error or warning states (she should never look like she is blaming anyone), anything where she would cover data, or in place of the logo. She is an accent, not the brand mark.

Colours: only ink, whites, greys and label red. At small sizes (under 64 px tall) use the chibi avatar (`chibi/sona-avatar-*.png`), not the full body.
