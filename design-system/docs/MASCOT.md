# Sona: character bible

Sona is the Sonomill mascot: the mechanic who keeps the mill running. This page holds everything needed to draw her again so she stays the same character in every picture. Brand rules on where she may appear are in [BRAND.md](BRAND.md#mascot).

## Who she is

- **Role:** the mill mechanic. She tinkers, fixes and keeps your library in good order, so she suits a self-hosted tool.
- **Personality:** confident, friendly and a little cheeky. She is hands-on and calm under pressure, and she never scolds.
- **Default expression:** a small confident smile.
- **Gestures:** a wrench on her shoulder, a hand on her hip, holding her headphones to her ears while listening, a thumbs up.

## Look

| Part | Detail | Colour |
|---|---|---|
| Hair | silver-white, messy high ponytail, loose side bangs, one streak in the front bangs | `#E6E6EA`, streak `#E3311B` |
| Eyes | grey | `#7A7A82` |
| Top | fitted white cropped short-sleeve tee, small black vinyl-record logo on the left chest | `#F7F7F7` |
| Bottom | black work jumpsuit with the top half tied around her waist by the sleeves | `#141414` |
| Belt | red tool belt, two pouches, a screwdriver, a coiled black cable | `#E3311B` |
| Hands | black fingerless gloves; red tape around her left forearm | |
| Feet | chunky black lace-up work boots | |
| Extras | pencil behind her right ear; black over-ear headphones around her neck, ear cups styled as records with red labels (the logo mark) | |

**Never:** a hat, animal ears, an eyepatch, a choker, brown hair, a red dress, or a mage cape. These keep her clear of existing characters.

## Two forms

- **Full size:** about 7 heads tall, anime proportions. Use her for the website hero, README and social images.
- **Chibi:** about 2.5 heads tall. Use her for empty states, avatars, stickers and anything under about 200 px.

## Files (`design-system/brand/mascot/`)

| Folder | Contents |
|---|---|
| `full/` | `sona-hero.png` (thumbs up, hand on hip), plus `front`, `threequarter`, `side`, `back`, all transparent PNG |
| `heads/` | 512 px expression heads: `neutral`, `happy`, `grin`, `laugh`, `surprised`, `thinking` |
| `chibi/` | 512 px chibi poses: `front`, `wave`, `wrench`, `listen`, `sleep`, `search`, `confused`, `thumbs`; avatars at 256, 128 and 64 px |
| `sheets/` | reference sheets: `sona-turnaround.jpg`, `sona-expressions.jpg`, `sona-chibi.jpg` |

Suggested pairings: `chibi-search` for "no results", `chibi-sleep` for "nothing playing yet" and empty queues, `chibi-wave` for onboarding, `chibi-wrench` for "setting things up", `chibi-thumbs` for success, `chibi-confused` for "nothing here yet". Don't use any of them for errors (see BRAND.md).

## How she was made, and how to make more

The art was generated on a local ComfyUI with **FLUX.2 [klein] 4B** (Apache-2.0 licence; fp8 model, `qwen_3_4b_fp4_flux2` text encoder, `flux2-vae`; 4 steps, euler, cfg 1). The method comes from the character-design-sheet approach:

1. **Anchor description.** Paste the block below word for word into every prompt, and change only the pose or expression in front of it.
2. **Reference image.** Feed a canonical image through `ReferenceLatent`: `full/sona-front.png` for full-size art, `chibi/sona-chibi-front.png` for chibi art.
3. **One image per view or expression,** then stitch them into sheets. Asking for a whole sheet in one image drifts.
4. **Re-run anything with artifacts** (extra arms or hands, stray text). Render 3 to 4 seeds per view and pick by eye. Klein tends to draw a held wrench twice on full-size art, so the hero uses a thumbs up instead.
   - **Expressions:** drop "small confident grin" from the anchor and repeat the expression at the end of the prompt, or every face comes out smiling.
   - **Stronger expressions:** Z-Image Turbo (Apache-2.0) draws expressions much more clearly but drifts off-model. Render the expression with it first, then pass its image to klein as a second `ReferenceLatent` after the canonical front, with "the character from the first reference image with the facial expression from the second". The neutral and grin heads were made this way.
   - **Side and back views:** spell out "strict 90-degree side profile, only one eye visible" and "seen from directly behind, her face is not visible".
5. **Cut-out:** a flood fill of the white background from the edges, then a slight feather. This works because the art has a closed black outline.

Anchor description:

> Sona, a 20-year-old woman, the Sonomill mill mechanic. Silver-white hair (#E6E6EA) in a messy high ponytail with loose side bangs framing her face and one bright red streak (#E3311B) in the front bangs, grey eyes (#7A7A82), light skin, small confident grin. Fitted white cropped short-sleeve t-shirt (#F7F7F7) with a small black vinyl-record logo on the left chest; black work jumpsuit (#141414) worn with the top half tied around her waist by the sleeves; red tool belt (#E3311B) with two red pouches, a screwdriver and a coiled black cable; black fingerless gloves; red tape wrapped around her left forearm; chunky black lace-up work boots; a pencil tucked behind her right ear; big black over-ear headphones resting around her neck, each round ear cup styled like a black vinyl record with a red label. Human ears only, no hat, no animal ears, no text, no labels.

Style suffixes used: full size "anime character art, attractive realistic anime proportions about 7 heads tall, polished clean lineart, flat cel shading, plain pure white background"; chibi "cute chibi mascot, about 2.5 heads tall, big head and small body, bold clean lineart, flat cel shading, plain pure white background".

**Copyright note:** art made purely by AI has weak copyright protection in many countries. If Sona becomes important to the project, have an illustrator redraw the final sheet so she is properly owned (see [AUDIT.md](AUDIT.md)).
