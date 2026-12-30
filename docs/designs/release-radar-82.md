# Release Radar (roadmap 82)

25 Dec 2026. Read this before changing `sonoweb/radar.py`. The owner, 23 Dec: "a playlist called like Release Radar that
maybe encapsulates all the new songs by artists that you listen to". It can be switched off, since the songs take storage.

## What others do, and where Sonomill can do better

Spotify's own forum has long threads on its Release Radar. Three complaints stand out:

| Complaint there | Here |
|---|---|
| Songs by another artist with the same name | The name alone never decides. Sonomill asks who made a song the listener already has; failing that, a same-named artist counts only if one of their songs is in the listener's library. Otherwise the artist is left out and named on the page. |
| At most 30 songs | 30 to start with; each listener picks 5 to 100. |
| Songs disappear | A song stays four weeks (a setting). A heart, two plays or a playlist of their own keeps it. |

Self-hosted tools such as Explo make discovery lists; Lidarr follows artists you add by hand. Neither was tried here.

## How it works

The top of `sonoweb/radar.py` has the steps. The choices behind them:

- **YouTube Music first, then Deezer, then MusicBrainz.** YouTube Music gives the songs themselves, so it comes first. But it
  isn't offered in every country, and a server elsewhere is shown no releases at all (see "Measured" below). Deezer's public
  catalogue needs no key and lists small artists that MusicBrainz often misses. MusicBrainz (item 53's code) steps in for an
  artist Deezer can't tell. Songs from Deezer or MusicBrainz are looked up on YouTube by name, artist and length.
- **Deezer has the same rule for namesakes**: an artist counts only when Deezer has a song of theirs that the listener has too.
- **"New" is the day the song came out**, and its album's own year has to match, so an old record that reaches YouTube now
  isn't news.
- **Through the request queue**, so its hourly limit, storage cap and blocked words hold. Release Radar songs use up none of
  the person's requests and aren't shown as theirs. "Nightly new songs wait for your OK" covers them too.
- **No heart by itself.** Requested songs get one; here the heart is how a listener keeps a song.
- **Leaving is careful.** Nothing leaves when Navidrome's plays can't be read. A file goes only when nobody else asked for it
  and no playlist or source on the server has it. It waits 30 days in `radar-removed` in the music folder, then it's deleted.

## Off until switched on

The owner, 25 Dec 2026: "Default off but ensure its an option easily accessible and known to people installing it". So a new
or updated install fetches nothing. The switch and the limits are one card on Settings > Mixes and Discovery, Get started
has an optional step that says what it does, how much space it can take and that unkept songs are deleted, and What's new
tells people who update. Switched on, every listener gets theirs and can switch it off for themselves. Switched off again,
songs nobody kept leave the next night.

## Limits (Settings > Mixes and Discovery)

Songs (30), weeks (4), new songs a night per person (8), songs from one album (3), storage for everybody's
Release Radar together (3 GB). At most 40 artists per listener, those they play most, with at least two songs heard.

## Time

A night has 7 minutes for look-ups, and one can take seconds. On the first real server (25 Dec 2026) all of it went on
finding out who 12 artists are, so nothing was read and no song found. Real nights had the same fault: every artist not yet
known was looked up before any release was read. Now:

- An artist is read right after they are found, the most played first, one listener after the other.
- Artists known from before come first, with at most 60 % of the time while others still have to be found.
- What is left goes on the next night. An artist nobody could look up goes behind the others.
- MusicBrainz isn't asked any more that night after two calls in a row without an answer: each of those waits for up to a minute
  and a half. One that only says it is busy answers at once, so it gets six. Deezer gets two.
- YouTube Music isn't asked any more that night after five artists in a row whose pages show no releases.
- A release whose songs aren't on YouTube yet is looked for again each night until 10 days after it came out.
- A dry run has 15 minutes (`--minutes` changes it) and says how long each artist took. It keeps who the artists are and what
  they released, nothing else, so the next dry run or the first real night goes on from there.

## Measured on the first real server (28 Dec 2026)

Two dry runs, 66 and 64 artists that couldn't be looked up, no songs. What the services really answered:

- **YouTube Music**, signed out, for two well-known artists, with and without `location=US`: the artist is found, but the page is an
  ordinary channel page (`musicVisualHeaderRenderer` with only a "Playlists" row), so ytmusicapi's `get_artist` raises a KeyError.
  There is no album id or video id anywhere in the answer, the page of all releases says "No results found", and a search for
  albums or songs finds nothing. So reading the page another way would not help. The server's country is not on
  [Google's list](https://support.google.com/youtubemusic/answer/6313540) of places with YouTube Music.
- **MusicBrainz** refused 6 of 8 calls sent well apart, at once, with "currently busy" and `Retry-After: 1`.

## How old a song is (30 Dec 2026)

A dry run on that server offered 12 songs. Three of them had been on YouTube since 2022 and 2024: only the album that collects them
was new on Deezer. So a release's day no longer speaks for its songs (`is_new` in `sonoweb/radar.py`):

- **The video's day**, from YouTube Music where it is offered, else from YouTube with yt-dlp. Before the last weeks: old.
- **The year in the recording code (ISRC)** that Deezer gives with an album's songs. Two years back or more: old, also when the album
  put the song on YouTube again under a new day. Last year's code is fine with a new video.
- **Neither**: not added, and looked at again for ten days.

Up to three more songs of the release are looked at when the first ones are old. Albums on YouTube Music are read the same way.

## Not checked yet

YouTube Music and Deezer aren't reachable from the computer this was built on, so their answers are stand-ins in the tests,
written after ytmusicapi 1.12's own documentation and Deezer's. On a server: `python -m sonoweb.radar --dry-run` lists what it would add, and
changes no songs or playlists.
