# The year as a story (roadmap 83b)

25 Dec 2026. The owner's words: from 1 to 31 December it "would appear on the top of the user dash, clicking it gives an animated like
click through sequence where you click through your cards, maybe allowing you to save some to ur gallery, and then at the end it drops
you on the wrapped summary page". Admins switch it and set the dates. Read this before changing `sonoweb/static/story.js`.

## What others do (read 25 Dec 2026)

- **Spotify Wrapped 2026**: a story you tap through at your own pace, with things to open and guess. Needs 30 songs by 5 artists,
  counts to 15 November. Its designers say people share the oddly personal facts, and that 2024 failed on depth.
- **YouTube Recap 2026**: up to 13 cards, trivia about your own habits, each card can be downloaded.
- **Apple Music Replay 2026**: a highlight reel to save as pictures or a video, next to a page that is there all year.
- **What goes wrong**: numbers without a rule for what counts, people left out without a word, flattering ranks, labels that don't fit.

Taken from that: the listener sets the pace, 8 to 11 cards, one guess, pictures of single cards, and a line for a listener who hasn't
played enough yet. Left out: an age, a character, a rank against other people, anything that can't be counted from the plays.

## The idea

One picture that keeps changing instead of a row of slides. Four actors stay on the stage and only move:

| Actor | What it is |
|---|---|
| Covers | The listener's own. They fly out of the banner, and land in the hero of the look back page at the end |
| Grains | One for every day of the year. The months' bars, the calendar, the clock and the hundred squares are the same 365 marks |
| The mill | A disc with a printed, furrowed rim that turns with every step: a wheel, a clock face, the record behind the song |
| Ground | One colour a card, taken from a cover. The next one spreads as a disc whose edge breaks up into dots |

So the look is Sonomill's: its two typefaces, normal case, the press's dots, and no colour but the covers' (a grey cover gives a grey ground).
Text on every ground the code can make keeps a contrast of 5.5:1 or more; a test tries them all.

## The cards

| Card | Left out when | Saved |
|---|---|---|
| Your year: the covers as a leaning wall | never | no |
| Hours: the covers on the rim of the mill | never | yes |
| Fullest month: a bar a month, a slice a day | under 3 months with plays | yes |
| Days with music: the longest run lit (weeks instead of months for a short history) | under 14 days counted or 7 with music | yes |
| Time of day: 24 rays, days dealt out by each hour's share | under 40 plays | yes |
| New songs and their share | the history is under 30 days, or under 3 new songs | yes |
| What changed: 100 squares early and late (or the main genre) | no clear change and no genre with 15% | yes |
| Artist | under 3 plays | yes |
| Guess the most played song | no clear first, or not three different covers | no |
| The song, with one mark for each play | under 3 plays | yes |
| Top five, then the look back page | under 3 songs | yes |

## How it is built

- `lookback.story()` gives what only the story needs: minutes of each day, the first day and number of days of the top song, the artist's
  covers and the three songs to guess from. Everything else is the look back page's own answer, so the two never disagree.
- Each card has `words()` and `scene()`. The stage and the saved picture (1080 x 1920) are both drawn from them.
- A canvas for the picture, ordinary HTML for the words, buttons and what a screen reader hears. A `<dialog>`, so the page behind is out of reach.
- Moves can be interrupted: every actor starts its next move from where it is. All lengths are in `T`.
- Nothing plays by itself. Calm motion and `prefers-reduced-motion` show each card at once, with no moves, no drift and no trails.
- Shadows and round corners are drawn once per cover. A device under about 30 pictures a second gets fewer pixels and no trails.
- Right arrow, Enter, a click or a swipe left goes on; left arrow or the left third goes back; Escape, the cross or a swipe down closes.

- A song that isn't in the library gets the picture of the YouTube video it was played from (`lookbackweb.cover()`, asked for once and
  kept). Without one there is a record of the same size in its place, on the card, in the saved picture and on the page.
- The focus sits on "Next", most of the screen. Its ring is drawn only for somebody who moves with Tab or opened the story from the
  keyboard (`.keys`): Safari on a phone draws one around anything a script focuses.

## When it shows

- `listener_dashboard.story` (on), `story_from` (12-01) and `story_to` (12-31), both days included. It may run over New Year. From July on
  it is this year's, before July last year's.
- The banner is the first thing on Home all season, smaller once watched. "Hide" puts it away until next year.
- Under 20 plays it says how many are missing. With none it isn't there. Switched off, the December card of 83 comes back.
- The look back page has "Play the story" for every year, in any month.

## Left for later

Saving the whole story as a video, music under it (needs songs that play on this page, theme L).
Plays from Spotify and other places came with 83c, a month, a half year and all time with 83d (look-back-more-83d.md).
