# Send album requests to Lidarr (roadmap 54)

For people who already run Lidarr. Sonomill keeps doing what it does well (playlists, tags, lyrics, covers, mixes,
per-listener libraries); Lidarr gets whole albums through the indexers and download clients its owner set up.
Sonomill never adds Soulseek, torrents or Usenet itself (item 57); this item only hands a request to a Lidarr the
owner already runs.

## What others do

- **Overseerr / Jellyseerr** (films and shows): listeners ask, an admin approves, the request goes to Radarr or Sonarr
  by id, and the request page shows the state Radarr reports back. The good part to copy: the request lives in one
  place, and the download tool stays the owner's choice.
- **Lidarr itself**: add an artist with a "monitor" choice (all, future, missing, none) and search now or later.
  Adding one album for an artist it doesn't have means adding the artist with nothing else wanted.
- **Ombi** sends music requests to Lidarr too. The trap to avoid: adding the artist with "monitor all" to get one
  album wants their whole discography. Step 1 adds the artist with "monitor none" for an album request.

## Step 1 (built 18 Dec)

`sonomill/ops/lidarr.py`, with the address and API key in Settings > Services & keys (`SONO_LIDARR_URL`,
`SONO_LIDARR_API_KEY`):

- `status`: version and root folders, to check the connection.
- `add-artist <mbid>`: new artist in the first root folder with that folder's default profiles. Only future albums are
  wanted unless `--all`; nothing is searched unless `--search`. An artist Lidarr already has is left alone.
- `request-album <release-group mbid>`: wants that one album and searches for it now. If Lidarr has the album but
  doesn't want it, it is switched to wanted. If Lidarr doesn't have the artist, the artist is added with no other album
  wanted.

The request shapes follow Lidarr's v1 API as the starr client library documents it, not a running Lidarr: a check
against a real one is part of step 2 **[PC]**.

## Step 2 (built 19 Dec)

Built on the Following page rather than Settings, because that is where the albums are: once Lidarr's address and key
are set, Library > Following shows "Get albums with Lidarr" (config.json `lidarr_albums`, off by default). With it on,
each new release has **Get with Lidarr** (`request_album`), and the list shows Lidarr's state for each album sent to it
(wanted, downloading, partly or fully in the library), read from Lidarr's album statistics and queue at most once a
minute. Sonomill's request queue asks for songs, not albums, so it doesn't change. Following an artist does not add them
to Lidarr yet: Lidarr would then get every new album by itself, which is a bigger choice for the owner (step 3).

### The plan as written before building

- A switch in Settings, "Albums go to Lidarr", off by default and only shown once the Lidarr key is set.
- With it on, an album request in the request queue goes to `request_album`, and following an artist (53) can add
  them to Lidarr with "future" instead of Sonomill's own new-release check.
- The request shows Lidarr's state (wanted, downloading, imported), read from Lidarr's queue and history.
- Lidarr's music folder has to be one Navidrome reads, so the albums show up in the library. Get started (44) says so
  when the switch is turned on.

## Questions for the owner

None yet. Whether an admin must approve listener requests before they reach Lidarr follows the request queue's own
approval setting.
