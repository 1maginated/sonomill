# Playlists from other music services (roadmap item 52)

18 Dec 2026. Step 1 is built; steps 2 and 3 need the owner's answers below.

## What it does

A listener pastes a playlist link from another service on the listener page (Home > My playlists > Add). Sonomill reads
only the playlist's track list (artist, song name, length), finds each song on YouTube Music the way the Find page does,
and from then on the playlist behaves like a YouTube playlist: the same read guard, the same downloads, the same
membership files, the same "Last read ... songs" line on the card. A song taken off the playlist leaves the listener's
list the same way too.

## What each service allows (checked 18 Dec 2026)

| Service | Reading a playlist's tracks | What Sonomill needs |
|---|---|---|
| Deezer | Public API, no key, no sign-in (`api.deezer.com/playlist/<id>/tracks`), 50 requests per 5 seconds | Nothing. **Built (step 1).** |
| Spotify | Since the February 2026 Web API change, `/playlists/{id}/tracks` is gone and `/playlists/{id}/items` returns tracks only for playlists the signed-in user owns or collaborates on. A server key alone reads nothing. | Each listener signs in to Spotify once (OAuth, "Authorization Code with PKCE"), and the admin registers a free Spotify app for the server. Step 2. |
| Tidal | Developer API with a client id and secret | The admin registers a Tidal developer app. Step 3. |
| Apple Music | Apple Music API with a developer token, which needs a paid Apple Developer account (99 USD a year) | Step 3, only if the owner wants to pay for it. |

Tools that read a Spotify playlist without a sign-in today do it by scraping Spotify's web player or embed page, which
Spotify's terms forbid. The roadmap says "within its terms", so Sonomill doesn't do that.

## How a song is matched (step 1)

`sonomill/ops/playlist_sync.py`:

- The search is "artist song", with "(feat. X)" and " - Remastered 2011" style tails taken off.
- A YouTube Music result counts only when every word of the song's name is in its title, one of the artist's words is in
  its artist or title, its length is within 10 seconds (10% for long songs), and it isn't a live, remix, sped-up, cover
  or other version that the playlist's own title didn't ask for. The closest one wins.
- Matches are cached per service track id in `D:\Music\sources\service-matches.json`, shared by every listener, so a song
  is searched once. A song with no good match is tried again after 7 days.
- One read searches at most 60 new songs (about a second each), so a 500-song playlist fills in over about 9 reads. Each
  read is accepted like a YouTube read, so the list grows as it fills.

The downloaded file carries YouTube's tags, cleaned the usual way (tagclean). Writing the service's own artist, title and
album into the file is a later step that fits with item 48 (song metadata).

## What step 1 sends where

Deezer sees the playlist's id. YouTube Music sees "artist song" for each new song (the same as a Find page search).
docs/PRIVACY.md lists both.

## Questions for the owner

1. **Spotify sign-in (step 2).** Each listener who wants a Spotify playlist signs in to Spotify once from the listener
   page; Sonomill keeps only a refresh token for reading playlists (scope `playlist-read-private`), and a "Disconnect"
   button deletes it. The admin creates a free app at developer.spotify.com and pastes its client id into Services &
   keys. Since Spotify's February 2026 developer update, an app in development mode needs the developer (the admin) to
   have Spotify Premium, allows one such app per developer and at most five signed-in users, so it suits a small home
   server only. Build it?
2. **Tidal and Apple Music (step 3).** Tidal needs a free developer app; Apple needs a paid developer account. Build
   Tidal only, both, or neither for now?
3. **Get started (44)** offers "Bring a playlist from Deezer" once the owner is happy with step 1 on the live server.

## Playlists from a file (23 Dec 2026)

For a listener who wants every Spotify playlist at once and can live without automatic updates. Spotify's "Account data"
download holds the playlists the listener made (`Playlist1.json`) and their Liked Songs (`YourLibrary.json`); any CSV with a
title and an artist column works too. The browser reads the file and sends only the song names (`sonoweb/playlistfile.py`,
`sonoweb/static/playlistfile.js`). Each playlist becomes a source with platform `file`: the same matcher, read guard and
downloads as a Deezer playlist. A newer file updates playlists with the same names. One sync run looks up at most 60 songs over
all of a listener's files. Spotify's file has no song lengths, so a match goes by name and artist alone.

Switch: `listener_dashboard.playlist_files`, on by default; nothing happens until a listener picks a file.
