# Playlists from other music services (roadmap item 52)

18 Dec 2026, Spotify part redone 23 Dec 2026. Steps 1 (Deezer) and 2 (Spotify, through YouTube Music) are built; step 3 needs
the owner's answer below.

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
| Spotify | See "Spotify" below: its own interface needs a paying server owner and stops at five other people. | Nothing. A transfer service keeps a copy on YouTube Music. **Built (step 2).** |
| Tidal | Developer API with a client id and secret | The admin registers a Tidal developer app. Step 3. |
| Apple Music | Apple Music API with a developer token, which needs a paid Apple Developer account (99 USD a year) | Step 3, only if the owner wants to pay for it. |

## Spotify (researched again 23 Dec 2026)

Who it is for (owner, 23 Dec 2026): people who have never self-hosted, or barely. So the main way must work with no Spotify
Premium and no developer account, and stay inside Spotify's terms.

| Way | Playlists it reads | Setup, admin / listener | Stays in step | Cost | Terms |
|---|---|---|---|---|---|
| **A transfer service copies to YouTube Music, Sonomill reads the copy** (picked) | The listener's own; playlists other users made too, by link. Not Spotify's own | 0 / 4 steps, two sign-ins at the service | Yes: daily, weekly or monthly, then Sonomill's few minutes | Soundiiz free: 1 playlist, 200 songs a run. Paid: 20 playlists, 39 USD a year (TuneMyMusic: 24 USD) | The service holds its own access to Spotify. Spotify's policy lets a user move the metadata of their own playlists to another service (III.9). Sonomill never contacts Spotify |
| **Spotify's own data download, imported as a file** (fallback, its own PR) | Every playlist the listener made, all at once, any size | 0 / ask Spotify for "Account data", wait for the mail (days), choose the file | No, a snapshot; a newer file updates it | Free | The user's own copy of their data |
| Spotify's Web API, own app | Own and collaborative. Other people's playlists give only the name | About 6 (Premium, developer account, accept terms, make an app, redirect address over https, add each listener by mail address) / 1 sign-in, again every 6 months | Yes, every few minutes | Premium for the admin | Development ("Personal") tier: the owner plus five users an app. The business tier needs a registered, verified company. Policy III.5 forbids products "integrated with streams or any other content from another service", which finding each song on YouTube may be |
| A CSV from an export tool (TuneMyMusic, Exportify) | Own | 0 / 2 or 3 | No, a snapshot | Free (TuneMyMusic up to 500 songs) | The tool's own access |
| IFTTT, "new track added to a playlist" into a sheet | One playlist per rule | 0 / about 5 | New songs only, hourly on the free plan; removed songs stay (the trigger is checked, the sheet part isn't) | Free tier | IFTTT's own access |
| ListenBrainz's Spotify import | Own | 0 / 2, needs a ListenBrainz account | By hand (seen in its code changes, not tried) | Free | ListenBrainz's own access; few listeners have an account |
| Reading the web player or the embed page, a borrowed app key, session cookies | Any public | 0 / 1 | Yes, until Spotify changes the page | Free | **Forbidden** ("crawl" or "scrape", policy III.14). Not built |

What similar tools do: SoulSync offers an own Spotify app, a pasted link and a CSV import; ORBIT reads the embed page (100 songs
at most, and it broke when the page changed). The free ones that "just work" read pages Spotify forbids reading.

### The pick, and the case against it

A copy on YouTube Music needs nothing from the admin, no Premium, and uses the reader, the read guard and the downloads Sonomill
already has. Against it:

- **One playlist of 200 songs is little.** True for the free plan. It fits the one playlist most people live in; more costs
  24 to 39 USD a year. The file import has no such limit, but doesn't stay in step.
- **It leans on another company.** If Soundiiz changes its free plan or loses Spotify, the copies stop changing (songs
  already here stay). Nothing in the code is tied to it: any service that writes a YouTube playlist works.
- **Four steps outside Sonomill.** More than pasting a link, but none is technical, and a developer app has more. The step most
  likely to go wrong is the copy being private, so its card now says exactly that.
- **"Replace" rewrites the copy.** A read in the middle would be short; the read guard already holds a short read back until
  it repeats.

Not checked, because it needs real accounts: which visibility Soundiiz gives a new YouTube Music playlist, how often the free
sync may run (its pages say daily, weekly or monthly without saying which plan), and one full round trip.

### The Web API way, if the owner wants it as an extra

The owner is fine with offering it as an extra, but doubts that many self-hosters also pay for Premium. Not built: there is no
Premium account to try it with, a plain-http home server can't be a redirect address (https or 127.0.0.1 only), and III.5 above
is a real question. If it is wanted: Authorization Code with PKCE, scopes `playlist-read-private` and
`playlist-read-collaborative`, `GET /me/playlists` then `GET /playlists/{id}/items`, the refresh token kept with the other
listener secrets and dropped on Disconnect, a new sign-in after six months (`invalid_grant`), and Spotify's data kept out of the
taste models (III.14).

Sources, all read 23 Dec 2026: [access tiers](https://developer.spotify.com/documentation/web-api/concepts/access-tiers),
[February 2026 migration guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide),
[6-month sign-ins](https://developer.spotify.com/blog/2026-06-18-refresh-token-expiration),
[redirect addresses](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri),
[developer policy](https://developer.spotify.com/policy), [developer terms](https://developer.spotify.com/terms),
[Spotify's data download](https://support.spotify.com/us/article/understanding-your-data/),
[Soundiiz plans](https://soundiiz.com/pricing), [Soundiiz sync](https://soundiiz.com/auto-sync-playlist),
[Soundiiz limits by link](https://support.soundiiz.com/hc/en-us/articles/360010906319-Auto-Sync-from-Share-Link-URL-or-JSON-File),
[TuneMyMusic plans](https://www.tunemymusic.com/plans) and [help](https://www.tunemymusic.com/help).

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

1. **Spotify.** Answered 23 Dec 2026: sync it, with no Premium needed and nothing outside Spotify's terms. Still open: build the
   Web API way as an extra for servers whose admin has Premium?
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
