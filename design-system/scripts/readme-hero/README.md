# README hero animation

`docs/media/sonomill-hero.gif` is drawn from `hero.html`: a YouTube playlist's messy titles become tagged songs with
covers, then albums in a phone library. Demo data only (fictional artists, the generated covers in `design-system/brand/invented-covers/`),
and the phone is a plain drawing, not any real player's interface.

Run from the repo root (needs Node with Playwright, and ffmpeg):

    node design-system/scripts/readme-hero/render.cjs docs/media/sonomill-hero.gif

Add `--stills` to also save PNGs at 2, 5 and 9 seconds for checking. Change the songs in `SONGS` and the timing in
`frame(t)`; brand red appears only in the sparkle, as BRAND.md asks.
