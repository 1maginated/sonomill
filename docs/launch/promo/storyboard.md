# Promo video storyboard (roadmap item 11)

**Status: second draft, waiting for the owner's approval.** Nothing is built or rendered until the storyboard is approved. Notes on
shots, their order or a transition change this file and get approved again.

![Storyboard](storyboard.png)

## Brief

- **What:** a motion-graphics ad for Sonomill, about 48 seconds, built as code (the `saas-animation` workflow, level 1:
  Sonomill's own logo, fonts, colours, screenshots and invented covers, no AI video or image model).
- **Who:** people who run, or want to run, a Navidrome server (r/selfhosted, r/navidrome, Lemmy, Hacker News).
- **Story:** a messy YouTube upload turns into a clean song in your library, then into lyrics, mixes and a page for
  each listener. Each shot turns into the next one; nothing cuts or cross-fades.
- **Sound:** none needed. Every line is on screen, so it works muted in a feed. Music can be added after the picture is
  approved.
- **Ending:** the dashboard's jobs ring fills, grows into a press red field and becomes the website button. The
  viewer's next step is the website, which links to the install guide.

## Look (second draft, after the owner's motion inspo)

The owner's motion inspo (studied 12 Dec; notes kept outside the repo, no clips here) shares a few moves. This draft
uses them with Sonomill's own tokens:

- **A broadcast frame that never moves.** Thin corner brackets, small IBM Plex Mono labels ("sonomill / promo",
  the shot number "03 / 08", a running timecode, "1920 x 1080 / 25 fps") and a thin rule along the bottom that fills
  in press red as the ad plays. Everything inside the frame moves; the frame holds still.
- **One field colour per shot.** Night, salt or paper fills the whole frame, and the colour changes as the main shape
  moves, never by a fade. The last shot is the one press red field.
- **One word per shot.** Each shot opens with one big Oswald word with a press red full stop ("Messy.", "Square.",
  "Tagged.", "Synced.", "Mixed.", "Shared.", "Watched."). It lands in the centre fast, eases out slowly, then settles
  into the top left corner as the shot's content arrives. The plain-language line follows in Manrope.
- **One motif in the centre.** A cover, a card, a lyrics line, a sphere of songs, a phone, a ring.
- **The red dot carries the eye.** The full stop of each word is the thread through the ad: it becomes the crop
  handle, the Genre tag, the lyrics bar, a song in the sphere, the playing cover, and finally the ring that becomes
  the button.
- **Press red only on data and the thread.** UI shows as clean floating cards with soft shadows; red marks a value, a
  bar or the dot, never the chrome. Springs keep their speed when a move changes target, so nothing stops and
  restarts.

## Shots

| # | Time | Shot | On screen | What moves | Into the next shot |
|---|---|---|---|---|---|
| 1 | 0 to 4.8 s | Messy. | Night field. "Messy." then a 16:9 video thumbnail with its title, "song_title (Official Video) [4K] ft. lyrics HQ". | The word lands fast in the centre and settles top left. Slow push in on the thumbnail. The junk words in the title dim one by one. | The red full stop drops onto the thumbnail's right edge and pushes both sides in until the picture is square. |
| 2 | 4.8 to 9.3 s | Square. | Salt field. The same picture as a square cover, the old 16:9 outline fading behind it. Line: "A clean square cover." | As the crop closes, salt spreads out from the square and replaces the night field. The red dot rests on the cover's corner. | The cover slides left and a white tag card unfolds from its right edge. |
| 3 | 9.3 to 15.8 s | Tagged. | Salt field. The cover beside a floating white card: Title, Artist, Album, Year, Genre. Line: "Tagged properly." | Each value fades up from blurred to sharp, top to bottom. The red dot opens into the Genre value, a press red pill. | The Genre pill stretches sideways into a thin red bar, and night closes in around it. |
| 4 | 15.8 to 22.1 s | Synced. | Night field with a soft glow behind the middle. Three lyrics lines, the middle one lit and heavier, a red bar filling under it. Line: "Synced lyrics." | The lines step up as the bar fills; each new lit line gains weight as it reaches the middle. | The lit line shrinks to one red dot, which falls into a sphere of dots. |
| 5 | 22.1 to 29.4 s | Mixed. | Night field. A slowly turning sphere of small dots, one per song; streams of dots fall into a row of five covers, the middle one larger, "Daily mix 1". Line: "Daily mixes from what you play." | The sphere turns at an even speed; dots stream down and gather into covers. | The middle cover drops into a phone as the phone frame closes around it, and paper fills the field. |
| 6 | 29.4 to 35.4 s | Shared. | Paper field. The real listener page (Home) in a phone, with two small cards floating beside it: "Now playing" and "Daily mix 1". Line: "A page for everyone you share with." | The page scrolls once, slowly; the cards drift outward. | The phone tilts back and shrinks; the floating cards spread into the dashboard's cards and salt fills the field. |
| 7 | 35.4 to 42.1 s | Watched. | Salt field. Dashboard pieces as floating cards: a jobs ring counting "9 of 12" in the middle, plays this week as bars, last backup with a green ok dot. Line: "Every job, play and backup at a glance." | Cards drift apart slowly; the ring keeps counting. | The ring reaches 12 of 12, fills press red and grows until it covers the frame. |
| 8 | 42.1 to 48.4 s | Logo and call to action | Press red field. The Sonomill logo in white, "Free and self-hosted, for Navidrome." and a white button with "1maginated.github.io/sonomill". | The logo draws in from its construction circle; the words fade up one by one; the centre of the ring becomes the button. The push continues to the last frame. | End. Holds for 3 seconds. |

## Cut-downs from the same edit

- **15 second loop** (Reddit and Lemmy posts): shots 1 to 3, sped to fit, ending on the tagged song, then back to shot 1.
- **Silent GIF** (README): the best five seconds of shots 2 and 3, from square crop to tags filled in.
- **Release clips:** later releases can reuse any single shot as a 10 second clip.

## Checked before anything is published

- Every claim on screen is in the README today: square covers, tags, synced lyrics, daily mixes, a listener page, the
  dashboard.
- Covers are Sonomill's own invented covers (`design-system/brand/invented-covers/`); the screenshots are the website's,
  with no personal details.
- The title in shot 1 is made up; no real artist, song or channel appears.

## Making the board again

`python docs/launch/promo/make_storyboard.py` redraws `storyboard.png` and `frames/` from this table and the brand
assets. The frames are sketches for timing and layout; the real build follows the shot list above.
