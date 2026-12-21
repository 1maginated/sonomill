# Taste connectors (roadmap item 42): plan for approval

15 Dec 2026. Plan only; nothing is built until the owner approves it. Background: the owner's MyAnimeList bonus and Google
Takeout fallback were removed on 14 Dec (item 35, PR #150) because they read the owner's own files. Owner, 14 Dec: "we may
bring back taste impacting connectors like MAL or others in the future". Item 42 says they come back only as connectors any
listener turns on for themselves, off by default.

## What a listener sees

On the listener page, You > Taste sources (a new section under the account settings):

- One row per source: its name, one line on what it reads, a "Connect" button, and after connecting: when it last
  updated, how many songs or shows it matched, "Update now" and "Disconnect and delete".
- Every row is **off until the listener connects it**. Nothing is read before that, and nothing is shared between listeners.
- Under the rows, one control: **How much these move your mixes**: Off, A little (default once something is connected),
  More. It is the same cap for all sources together (see "How much it moves your lists").
- Each row has a short "What this reads" note written in plain words (the text below is the draft).

The admin gets one switch per source in Settings > Listeners: "Listeners can connect <source>" (default **on**), and a line
saying which listeners have it connected (names only, never their data). Off hides the row and stops updates; data already
stored stays until the listener or admin removes it.

## The three sources

| | Last.fm | Google Takeout (YouTube history) | MyAnimeList |
|---|---|---|---|
| How the listener connects | types their Last.fm user name | uploads `watch-history.json` from a Takeout export | types their MAL user name |
| What it reads | their public top tracks, loved tracks and the last 90 days of scrobbles | music videos they watched in the last 90 days (title, channel, date) | their public anime list: show, status (watching, completed...), score |
| Login or token | none: public profile only, read with the server's Last.fm key (already in Settings > Services and keys) | none: a file | none: public list only, read with a MAL Client ID the admin adds once in Services and keys |
| How often | weekly, and "Update now" | only when they upload again | weekly, and "Update now" |
| What it changes | songs and artists they play elsewhere rank higher in their mixes; artists not in the library can become Discovery picks | the same, from what they watch on YouTube | openings and endings (from AnimeThemes, public) of shows they are watching or scored 8+ get a small bonus; themes not in the library can become Discovery picks |

**No passwords and no access tokens are stored in this version.** All three read public data or a file the listener
chooses. That keeps the hard parts out: no OAuth apps to register per install, no tokens to leak or refresh. If a listener's
Last.fm or MAL profile is private, the row says so and asks them to make that part public or skip it.

Last.fm note: Navidrome may already scrobble the listener's Sonomill plays to Last.fm. Scrobbles that match a play in
Sonomill's own log (same song within 10 minutes) are left out, so Sonomill plays aren't counted twice.

## Where things are kept and how they are removed

- Per listener, in their own state folder (`users.state_path`, so `digest\users\<uid>\taste\` and the owner's `digest\taste\`):
  `taste\sources.json` (which sources are on, the user name typed, last update, match counts) and one file per source
  with the **reduced** data only: artist and title (Last.fm, Takeout) or show id, status and score (MAL), with dates.
- The uploaded Takeout file is read once in memory and **never written to disk**; only the music lines that matched are
  kept. Searches, non-music videos and anything older than 90 days are dropped while reading.
- **Disconnect and delete** removes that source's file and its entry at once; the next mixes run (within 8 minutes) and
  the next nightly ranking no longer use it. Removing a listener (Settings > Listeners) deletes their whole taste folder.
- Kept in the nightly backup like the rest of `digest/` (a delete also drops it from later backups; older backups age out
  with the usual keep count). Never sent to another listener, never shown on the admin dashboard beyond the
  "connected" names. The only outside requests are the profile reads to Last.fm, MAL and AnimeThemes, which show those
  services that this server looked up that user name. PRIVACY.md gets a "Taste sources" section saying all of this.

## How much it moves your lists

- The sources add one signal to `recommend.py`'s score, capped together: "A little" = at most 10% of a song's score,
  "More" = at most 20%, "Off" = 0. This is the same kind of share limit activity tags use.
- Discovery: outside picks from these sources fill at most a quarter of a listener's weekly trial songs, and only after
  their usual picks, as the Takeout fallback did before.
- Each song a source moved says why in its "Why this song" line ("you loved this on Last.fm", "opening of Frieren, which
  you're watching").
- Daily mixes keep their genre shares; a source can change which songs fill a mix, not which mixes exist.

## Build order (one PR each, tests first)

1. **42a** The framework and Last.fm: `taste_sources.py` (state, cap, delete), the You > Taste sources section, the admin
   switches, the recommend.py signal and its "why" text, PRIVACY.md.
2. **42b** Google Takeout upload: parser that keeps only matching music lines, size limit 50 MB, nothing written raw.
3. **42c** MyAnimeList + AnimeThemes: the MAL Client ID in Services and keys, the theme matching (high-confidence
   matches only, as before).

4. **42e** (added 17 Dec, built 18 Dec) Spotify listening history from Spotify's own data download, read like 42b.
   Spotify gives two downloads: "Account data" (`StreamingHistory_music_*.json`, the last year, arrives in about five
   days) and "Extended streaming history" (`Streaming_History_Audio_*.json`, every year, up to 30 days, and with IP
   address, device and country on every line). The page takes either, several files at once, and sends only artist,
   title, the number of plays of 30 seconds or more (Spotify's own "stream") and the last play, for songs only
   (podcasts and audiobooks dropped), from the last year. The year, not 90 days as for YouTube, is because the
   download covers a year and is often weeks old when it arrives.
   It weighs a play half as much as a YouTube watch (a year of plays, not 90 days of watches), and Discovery takes only
   songs played three times or more.

5. **42d** (added 17 Dec) ListenBrainz both ways. Step 1 (19 Dec): a fifth source, connected by public user name. It
   reads, with no key or token, the listener's loved songs, the last 90 days of listens (dated, so Sonomill's own plays
   that Navidrome passed on are left out, as for Last.fm) and the songs in the newest Weekly Jams, Weekly Exploration and
   Daily Jams that ListenBrainz made for them. ListenBrainz's statistics are not read: totals can't tell Sonomill's own
   plays apart, so they would feed back on themselves. Jams count like a top song (0.6), Exploration a little less
   (0.45); both may go to Discovery.
   "Send plays to ListenBrainz" is not built in Sonomill on purpose: Navidrome already scrobbles to ListenBrainz once a
   listener adds their token in its Personal settings, so the card says that, and Sonomill keeps no ListenBrainz token.
   Step 2 (19 Dec): a "Daily - ListenBrainz" list under Mixes with the songs of those playlists that are in the library
   (`sonomill/listening/lb_list.py`). daily-mixes.py writes it next to the listener's other Daily lists, in
   ListenBrainz's order with Daily Jams first, matched by artist and title like the score bonus, 100 songs at most. It
   reads only the listenbrainz.json step 1 keeps (no extra network), and Navidrome's database at most once per day and per
   ListenBrainz update. It goes away on disconnect, Taste sources Off, the admin's switch, or fewer than 5 songs here;
   before the first fetch finishes nothing changes.

Each needs a browser check at phone and desktop, light and dark **[PC]**.

## Questions for the owner

1. Is this the right first set (Last.fm, Takeout, MAL), and in that order?
2. Should these sources be allowed to add **new** songs through Discovery, or only reorder songs already in the library?
   (The plan above allows Discovery, capped at a quarter of the weekly trial songs.)
3. Is "A little = 10%, More = 20%" the right size?
