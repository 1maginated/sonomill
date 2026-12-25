# Sonomill Bridge (Navidrome plugin, prototype 0.1.0)

A Navidrome 0.64+ plugin that sends **every player's** plays, pauses, positions, stops and skips to Sonomill, and can let Sonomill answer **similar-songs** requests, so Instant Mix, AutoPlay and Song Path in any Subsonic app use Sonomill's picks.

It replaces player-specific code such as polling `getNowPlaying`. AmpSonic, Feishin, Supersonic and the Navidrome web UI all go through the same Navidrome code path, so they all show up the same way.

MIT licence. Written in Go and built with TinyGo (about 400 KB `.ndp`).

**Status:** built and tested end to end against a real Navidrome 0.64.2 (Linux) in a cloud container, with a mock Sonomill receiver. It has not yet been run on the owner's Windows server or with the real Sonomill receiver.

## What it does

| Navidrome event | When it happens | What Sonomill receives (`listen_type`) |
|---|---|---|
| Playback report | A client calls OpenSubsonic `reportPlayback` (AmpSonic 1.29+, Feishin and others), **or** an older client calls `scrobble?submission=false`, which Navidrome turns into a "playing" report | `playback_report` with `state` (starting, playing, paused, stopped, expired), `position_ms`, `player_id`, `player_name` and `progress` |
| Now playing | The track starts or keeps playing | `playing_now` (ListenBrainz shape) |
| Scrobble | A completed play: `scrobble?submission=true`, or a `stopped` report at or past 50% (or 4 minutes) | `single` (ListenBrainz shape) with `listened_at` |
| *(worked out by the plugin)* | A player moves to another track, or stops | an `ended` block on the report: the track it left, the **exact position** it left at, `progress`, `skipped` (true below the skip threshold), and `reason` (`track_change` or `stopped`) |

If Sonomill is down, scrobbles return "retry later". Navidrome keeps them in its retry buffer and resends them with backoff, starting at 5 s and capped at 4 min. In the test, a scrobble sent while the receiver returned 503 arrived 5 s after the receiver came back. Now-playing events and reports are best effort and are not retried, because a resent position would already be out of date.

**Stretch goal (done):** the plugin is also a **MetadataAgent** (`getSimilarSongs`, `getSimilarSongs2`, by song, album or artist) and a **SonicSimilarity** provider (`getSonicSimilarTracks`, `findSonicPath`). Both ask `similar_url`. Songs can come back by Navidrome ID, which is an exact match, or by name and artist, which Navidrome matches against tags. If the answer is empty, Navidrome falls through to the next agent, such as Last.fm.

## Install

Sonomill can do steps 2 to 4 for you: **Settings > Navidrome > Connect** in the Admin tab (or `python -m sonomill.ops.bridge connect`).

1. Use Navidrome **0.64.0 or newer**. Plugins are on by default. Back up the database before upgrading from older than 0.64, because 0.64 changed IDs.
2. Copy `dist/sonomill.ndp` into the plugins folder (default `<DataFolder>/plugins`).
3. In Navidrome, go to **Settings → Plugins → Sonomill Bridge**. Set the **Sonomill event URL** and turn the plugin on.
4. Under the plugin's **users**, tick the listeners whose plays should go to Sonomill, or pick all users. Navidrome only sends events for users assigned to the plugin.
5. (Optional) To have Sonomill answer similar-songs requests:
   - set **Sonomill similar-songs URL**, and
   - put the plugin first in the agent list: `Agents = "sonomill,deezer,lastfm,listenbrainz"` in `navidrome.toml`, or `ND_AGENTS` in Docker. This is only needed for `getSimilarSongs`. Song Path and `getSonicSimilarTracks` use the plugin automatically.

The CLI does the same without the web UI (stop Navidrome first, then start it again):

```bash
navidrome plugin edit sonomill --all-users \
  --config '{"event_url":"http://127.0.0.1:8766/plugin","auth_token":"<contents of listen-receiver-plugin.token>"}'
navidrome plugin enable sonomill
```

### Settings

| Key | Default | Meaning |
|---|---|---|
| `event_url` | `http://receiver:8766/plugin` | Where events are POSTed (required). Sonomill's receiver takes them on `/plugin` only; `/` and `/listen` are its Web Scrobbler routes and refuse the plugin token. Docker: `http://receiver:8766/plugin`; Navidrome on the same computer: `http://127.0.0.1:8766/plugin` |
| `auth_token` | empty | Sent as `Authorization: Token <value>`, the same as ListenBrainz |
| `send_now_playing` | true | Send `playing_now` events |
| `send_scrobbles` | true | Send `single` events |
| `send_playback_reports` | true | Send `playback_report` events. Turn this off if `event_url` is a strict ListenBrainz server, which would reject this type |
| `skip_threshold_percent` | 50 | Leaving a track before this share of it sets `skipped: true` |
| `similar_url` | empty | Similar-songs endpoint. Sonomill's receiver serves it on `/similar` with the same token, for example `http://127.0.0.1:8766/similar`. Empty keeps Navidrome's normal behaviour |
| `timeout_ms` | 3000 | Per-request timeout (200 to 10000) |

## What Sonomill has to implement

### `POST event_url`

Answer with any 2xx code. The body is ListenBrainz `submit-listens` plus extra fields (example from the test run):

```json
{
  "listen_type": "playback_report",
  "source": "sonomill-navidrome-plugin",
  "plugin_version": "0.1.0",
  "user": "admin",
  "sent_at": 1795927917,
  "payload": [{
    "track_metadata": {
      "artist_name": "ArtistA", "track_name": "Song A2", "release_name": "AlbumOne",
      "additional_info": {
        "navidrome_id": "3YtIMJLilikC1WM11GdS3C", "duration_ms": 60030, "tracknumber": 2,
        "album_artist": "ArtistA", "artist_names": ["ArtistA"], "media_player": "AmpSonic",
        "recording_mbid": "…", "release_mbid": "…", "artist_mbids": ["…"],
        "submission_client": "sonomill-navidrome-plugin", "submission_client_version": "0.1.0"
      }
    }
  }],
  "playback": {
    "state": "starting", "position_ms": 0, "playback_rate": 1,
    "player_id": "42xTQPLeiQmQx4l3CZjWNQ", "player_name": "AmpSonic",
    "timestamp": 1795927917, "progress": 0
  },
  "ended": {
    "navidrome_id": "5ULd7X8lryMTQucGwu8gFJ", "title": "Song A1", "artist": "ArtistA",
    "position_ms": 12000, "duration_ms": 60030, "progress": 0.2,
    "skipped": true, "reason": "track_change",
    "player_id": "42xTQPLeiQmQx4l3CZjWNQ", "player_name": "AmpSonic"
  }
}
```

`single` events also carry `payload[0].listened_at`. `playing_now` events carry a `playback` block with the position but no player ID. Navidrome does not pass the player to the now-playing hook. A `playing_now` and a `playback_report` arrive for the same moment, so use the report when both are present.

### `POST similar_url`

Sonomill's receiver answers this on `/similar` (since 18 Dec 2026, `sonomill/audio/similar_service.py`). It picks by sound, with the same vectors and tempo filter as Sonomill's Radio, and only from the Navidrome library the seed song is in, so one listener's songs never reach another's Instant Mix. A song that has no vector yet gets the songs like its artist's others, like another version of it, or like the songs that share its genres. Until the vectors are loaded (a few seconds after the first request), and for a song nothing is known about, it answers with an empty list, so Navidrome asks its next agent. Navidrome also does that when an answer holds fewer songs than the player asked for, and then the player waits for seconds.

```json
{ "kind": "track", "count": 10, "user_hint": "admin",
  "seed": { "id": "5ULd7X8lryMTQucGwu8gFJ", "name": "Song A1", "artist": "ArtistA" },
  "source": "sonomill-navidrome-plugin" }
```

`kind` is `track`, `album`, `artist`, `sonic_similar` or `sonic_path` (for a path, `end` holds the target song). For an album or artist, `seed.id` is that album's or artist's ID. Navidrome may also ask per track of the album.

Answer:

```json
{ "songs": [ { "id": "1EuyR3c3i7CRDdzEtBrycC", "similarity": 0.9 },
             { "name": "Song B1", "artist": "ArtistB" } ] }
```

An empty list, 204 or 404 means "no opinion": Navidrome moves on to the next agent. Any other error is logged.

How good are the picks for you? `python -m sonomill.audio.similar_score` in the app folder answers from your own listening: where the songs you finished next, and the ones you skipped, stand in Instant Mix's order, beside a "most played first" order and chance. It only reads.

## Test

`testing/run_e2e.sh` downloads nothing. It makes five tagged sine-tone MP3s with ffmpeg, starts a real Navidrome with this plugin and `testing/mock_sonomill.py`, plays through start, pause, resume, skip, stop and scrobble, and calls the similarity endpoints:

```
NAVIDROME=/path/to/navidrome bash testing/run_e2e.sh
PASS all three event types arrive
PASS token header sent
PASS pause reported
PASS skip found on track change
PASS stop point exact
PASS getSimilarSongs answered by Sonomill
PASS getSonicSimilarTracks answered
```

Also checked by hand on Navidrome 0.64.2:
- all three capabilities load (`MetadataAgent Scrobbler SonicSimilarity`, 305 ms)
- `getSimilarSongs2`, album and artist seeds, and `findSonicPath` all work
- name-and-artist matching works
- the scrobble retry works

Build: `make` (TinyGo 0.40.1 + Go 1.25.4; plain Go also works and gives a 3.3 MB wasm).

## What the plugin sandbox allows, and what it does not

Checked against the Navidrome v0.64.2 source and docs (`plugins/README.md`, `host_netguard.go`, `core/agents`, `core/sonic`, `core/scrobbler`).

**Allowed**
- Receiving scrobble, now-playing and playback-report events for the users an admin assigns. Usernames only: passwords and emails are never exposed.
- Outbound HTTP through Navidrome's host HTTP service only. The default timeout is 10 s, redirects are re-checked up to 5 hops, and responses are capped at 10 MB.
- The plugin cache, KV store, private storage folder, scheduler, task queue, WebSocket client, library read access, Subsonic API calls as an assigned user, scrobble history, and matcher. Each needs its own permission in the manifest. This plugin uses only users, http and cache.
- Answering similar-songs and sonic-similarity requests, with songs given by Navidrome ID or by tags.

**Not allowed / limits**
- **No listening ports.** Sonomill cannot push to the plugin. The plugin only reacts to events or to a schedule.
- **No processes, Python, yt-dlp, ffmpeg or GPU.** The heavy work stays in Sonomill.
- **No general file system.** It gets only its own storage folder and read-only library files if granted.
- **Allowed hosts are fixed in the manifest.** A named host never reaches a private IP by itself, so the manifest lists `localhost`, `sonomill`, `host.docker.internal`, `*.local`, `*.lan`, `*.ts.net` and the private, Tailscale (100.64/10) and loopback ranges. **Public internet hosts are blocked on purpose.** An admin who needs another host name, or a public HTTPS Sonomill, must edit `manifest.json` and repack. An IP inside those ranges always works.
- **Similar-songs requests carry no username.** Navidrome does not tell agents who is asking. The plugin sends `user_hint` = the last user seen playing (cached 6 h). That is right on a one-listener server but can be wrong when two people play at once. Per-user Instant Mix therefore cannot be exact through this hook today.
- **Only one sonic-similarity provider is used.** Navidrome takes the first plugin with that capability. If the AudioMuse-AI plugin is also installed, the two clash. The plan is to run AudioMuse-AI as a separate service anyway, so Sonomill should call it itself and answer through this plugin.
- **Song Path and `getSonicSimilarTracks` work only with an OpenSubsonic-aware client.** Plain `getSimilarSongs` needs the plugin in `Agents`.
- **Offline and cached plays:** the plugin sees only what the client reports. AmpSonic's offline plays arrive later as scrobbles with their real `listened_at`, without pause or skip detail.
- **The token is stored in Navidrome's database as plain text**, like every plugin setting. Use a token made only for this receiver.

## Open items

- Check which call AmpSonic's Instant Mix and AutoPlay make (`getSimilarSongs`, `getSimilarSongs2` or `getSonicSimilarTracks`). A Navidrome debug log while tapping Instant Mix would show it.
- Once this is live, retire `nowplaying_poll.py` (players-listener skill). That also fixes the missing browser plays (#9).
