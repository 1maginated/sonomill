# Look back (roadmap 83)

25 Dec 2026. Roadmap 83, the owner's words: "our own version" of Wrapped, with trends "even deeper": the year, maybe every six
months, and a smaller one each month. Read this before changing `sonomill/listening/lookback.py`, `sonoweb/lookbackweb.py` or
`sonoweb/static/lookback.js`. The page says "Look back", because Wrapped is Spotify's name.

## What others do (read 25 Dec 2026)

- **Spotify Wrapped 2026** counts 1 January to 15 November, needs 30 songs and 5 artists, and adds playful cards (a listening age,
  an "audio twin", a year as a book title). It comes once a year.
- **Apple Music Replay 2026** has the year, every month and all time, with top songs, artists, albums and genres.
- **For Navidrome** there are separate tools (Make a Wrapped, Navidrome Wrapped, Rewind), each to install and run apart.

So ours: the whole year to 31 December, any month whenever you like, on a page people already have, and only things that are
counted. No listening age, no made-up character: every line can be checked against the plays.

## How it works

- **Keeping.** Navidrome deletes a song's plays with the song, and the digest only ever described "now". The nightly digest
  therefore saves each listener's plays (time and song) and what was known about each song in
  `<state folder>/lookback/plays.json`. A year of 4,000 plays is about 110 KB. Tonight's list wins over what was kept: a play at the
  same second is the same play, and a kept browser play goes once the scrobble of that listen arrives. A file that can't be read is
  never written over; the digest's log line says so.
- **Counting** happens when the page opens, from that file, so a better calculation shows for old months too (0.04 s for a year).
- **Whole days only.** The nightly run comes at 3:30 AM, so the last whole day is yesterday, and a period is done once its last day
  was counted.

## What it may claim

- A period that began before the listener's history says from which day it counts.
- It is compared with the period before only when all of that was counted, and a running one with the same days.
- "New to you" starts 30 days into the history: before that everything would be new. A new song "stuck" after three plays on two days.
- "What changed" compares the first and last third of a year or half year (a month: with the month before). It needs 60 plays on
  each side, a move of 5 points and z >= 3.
- Talk isn't counted and is named apart. Long video mixes count in the time, not in the top songs.
- Under 20 plays there is no look back.
- The estimated plays of the November outage (`gapplays.py`) are left out: their times are made up.

## Choices and switches

- Listeners: You > Preferences > Look back at (year, every six months, every month; all on). None: nothing new is kept.
- Admin: Settings > People > What people can do (`listener_dashboard.lookback`, on).
- Home's card: a month for 10 days after it ends, a half year for 14, a year through January, and the year so far in December. Opening
  it or "Not now" puts it away; the link under "More about your listening" stays.
- The playlist is the listener's own ("My top songs 2026"), made through their login, and is never replaced.
- The picture is drawn in the browser (1080 x 1920) and holds no name.

## Left for later

(All time and a story for every period: built 25 Dec, look-back-more-83d.md.) A comparison of years once there are two, and history imported from Spotify or Last.fm: taste sources keep
counts, not the time of each play.
