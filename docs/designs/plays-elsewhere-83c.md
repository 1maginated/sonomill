# What you play elsewhere (roadmap 83c)

25 Dec 2026. The owner asked whether plays on Spotify can count, so that the look back covers every place a listener plays music, and wants
them in the recommendations and the listening numbers too. Each listener links and removes their own, on their own page, without an admin.
Read this before changing `sonomill/listening/elsewhere.py` or `sonoweb/static/taste.js`.

## What the services allow (read 25 Dec 2026)

| Way in | What it gives | What it costs the listener |
|---|---|---|
| Spotify's API, one app for this server | The last 50 plays, asked for often | Out: the app's owner needs Premium and only a few named people may use it (see playlist-sync-52.md) |
| **ListenBrainz**, linked to Spotify | Every new play, with its time and length, public by user name | A free account, one permission. Since 20 July 2026 Spotify ends each link after six months; ListenBrainz emails a month and a week before |
| **Spotify's data download** | The last year ("Account data") or everything ("Extended streaming history") | Asking for it and waiting some days |
| **Google Takeout** | Everything watched on YouTube and YouTube Music, with times but no lengths. The only way to hear the phone app | Asking for it, often under an hour |
| **Web Scrobbler** (already built, roadmap 81) | Plays in a computer's browser, Spotify's web player included | Installing it |
| Apple Music's data download | Plays and times | Left out: nothing here to test it with, and reports say that its play list lacks the artist. Web Scrobbler and ListenBrainz cover it |

Sources: MetaBrainz's blog on Spotify's change (19 July 2026) and on importing files, ListenBrainz's API and JSON documentation and its public
code for the Spotify link, Spotify's "Understanding your data".

So the listener's card has two rows for Spotify, "what you played before" (the file) and "from now on" (ListenBrainz). Either works alone.

## One store

`elsewhere.py` keeps one file per source in the listener's own taste folder: artist, title, length, and when each play began. This year and
the two before it, at most 150,000 plays a source. Three readers share it:

- the look back and its story (`combine()`): put in when the page is opened, never written into the look back's own file, so removing a
  source takes its plays out of every month at once
- Your week on Home (`week()`)
- the taste behind the mixes and Discovery (`counts()`, `recent()`, read by `taste_sources.py`). Its cap stays: at most 10 or 20% of a song's score

What Web Scrobbler sent and no library song matched is read from its own file, so those plays count in the look back and the week too.

## One listen, one play

The same listen can arrive four ways. Sonomill's own plays count first, then the browser's, Spotify's file, ListenBrainz and YouTube's file. A
play is left out when the same song began within 10 minutes of one that counts already, the rule the digest and the look back use. They pair up
in order, one to one, so a song played four times in a row stays four plays. Two reports with the same second are one listen whatever they
call the song. Listens that Navidrome sent to ListenBrainz are never kept.

"The same song" is the first artist, the title without "feat." and "Remastered 2011", and the version: slowed, sped up, live and remixes are
songs of their own, as everywhere in Sonomill. A song that is in the library adds to its plays there.

## Numbers that needed a rule

- A play counts the song's whole length, as before. For a song that isn't in the library that is the longest it was played; where nobody
  reports a length (YouTube's file), the middle length of the listener's songs.
- In YouTube's file, something else opened within 30 seconds means that the first was skipped. Spotify's plays count from 30 seconds.
- Genres are shares of the plays whose genre is known. Songs outside the library have none and would only make every share smaller.
- Periods from before Sonomill open up when a file brings their plays.

## Private

- Only that listener sees their plays: the page takes the listener from the sign-in, and the admin's pages show Navidrome's plays as before.
- The file is read in the browser, straight from the .zip. Only artist, title, start and length are sent. IP addresses, devices, countries, podcasts,
  searches, other videos and Spotify's private sessions are never sent. The server checks what arrives again.
- ListenBrainz profiles are public there. The card says so before the listener makes one.
- "Remove and delete" deletes the file. A switch keeps the plays out of the week and look back without removing them; the level does that for mixes.

## When the Spotify link ends

ListenBrainz doesn't say whether the link is alive. When it brought 20 Spotify plays or more and then none for 14 days, the card and Your week
say since when, and how to link it again.

## Left out

- An own Spotify sign-in, for the reason in the table.
- Reading ListenBrainz's whole history at once: its documentation asks not to. The first read takes 10,000 listens, older ones follow by the hour.
- Asking for songs that are played elsewhere but missing here, straight from the look back. Discovery already picks from them.
