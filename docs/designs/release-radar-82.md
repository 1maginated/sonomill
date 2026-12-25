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

- **YouTube Music first, MusicBrainz second.** The songs come from YouTube Music, so a release that isn't there can't be got,
  and small artists are often missing from MusicBrainz. MusicBrainz (item 53's code) steps in for an artist when YouTube
  Music's pages change or don't show them.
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
  and a half.
- A dry run has 15 minutes (`--minutes` changes it) and says how long each artist took. It keeps who the artists are and what
  they released, nothing else, so the next dry run or the first real night goes on from there.

## Not checked yet

YouTube Music isn't reachable from the computer this was built on, so its answers are stand-ins in the tests, written after
ytmusicapi 1.12's own documentation. On a server: `python -m sonoweb.radar --dry-run` lists what it would add, and
changes no songs or playlists.
