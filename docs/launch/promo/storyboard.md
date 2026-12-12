# Promo video storyboard (roadmap item 11)

**Status: waiting for the owner's approval.** Nothing is built or rendered until the storyboard is approved. Notes on
shots, their order or a transition change this file and get approved again.

![Storyboard](storyboard.png)

## Brief

- **What:** a motion-graphics ad for Sonomill, about 75 seconds, built as code (the `saas-animation` workflow, level 1:
  Sonomill's own logo, fonts, colours, screenshots and invented covers, no AI video or image model).
- **Who:** people who run, or want to run, a Navidrome server (r/selfhosted, r/navidrome, Lemmy, Hacker News).
- **Story:** a messy YouTube upload turns into a clean song in your library, then into lyrics, mixes and a page for
  each listener. Each shot turns into the next one; nothing cuts or cross-fades.
- **Sound:** none needed. Every line is on screen, so it works muted in a feed. Music can be added after the picture is
  approved.
- **Ending:** the logo, "Free and self-hosted, for Navidrome." and the website address. The viewer's next step is the
  website, which links to the install guide.
- **Look:** dark brand night background, Manrope for lines, Oswald for labels, IBM Plex Mono for the file name and the
  address, press red used once per shot at most. One slow camera push runs through every hold.

## Shots

| # | Time | Shot | On screen | What moves | Into the next shot |
|---|---|---|---|---|---|
| 1 | 0 to 6 s | A messy upload | A 16:9 video thumbnail and its title, "song_title (Official Video) [4K] ft. lyrics HQ", with the uploader and view count under it. | Slow push in. The junk words in the title dim one by one. | The thumbnail's left and right edges slide in until it is square. |
| 2 | 6 to 14 s | A clean square cover | The same picture as a square cover, the old 16:9 outline fading behind it. Line: "A clean square cover." | The crop settles, the outline fades out. | The cover slides left and tag rows unfold to its right. |
| 3 | 14 to 24 s | Tagged properly | The cover on the left; Title, Artist, Album, Year and Genre fill in on the right. Line: "Tagged properly." | Each value fades up from blurred to sharp, top to bottom. Genre arrives last, in press red. | The red Genre value stretches into a progress bar under a lyrics line. |
| 4 | 24 to 34 s | Synced lyrics | Three lyrics lines with their timestamps; the middle one is lit, a red bar fills under it. Line: "Synced lyrics." | The lines scroll up one step as the bar fills, the lit line changes. | The lit line shrinks into the middle cover of a row of covers. |
| 5 | 34 to 46 s | Daily mixes | A row of five covers, the middle one larger, labelled "Daily Mix 1". Line: "Daily mixes from what you play." | The row glides left at an even speed; the cover in the centre grows as it passes. | The centre cover drops into a phone screen as the phone frame closes around it. |
| 6 | 46 to 56 s | A page for each listener | The real listener page (Home) in a phone frame. Line: "A page for everyone you share with." | The page scrolls once, slowly, through mixes and stats. | The phone tilts back and shrinks; the dashboard rises behind it. |
| 7 | 56 to 66 s | The dashboard | The real admin dashboard (Today). Line: "Every job, play and backup at a glance." | A slow drift across the job health cards. | The dashboard shrinks into the Sonomill mark at the centre. |
| 8 | 66 to 75 s | Logo and call to action | The Sonomill logo, "Free and self-hosted, for Navidrome." and "1maginated.github.io/sonomill". | The words fade up one by one; the push continues to the last frame. | End. Holds for 3 seconds. |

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
