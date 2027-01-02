# Sonomill listener page (v1, 30 Nov 2026)

The page every listener signs in to with their **Navidrome login**. Navidrome admins (and the owner) are Sonomill admins.
Design: `reports/New user onboarding and song search.md` in the project files.

## What it does

- **First login onboarding** (about 2 minutes, every step skippable): pick genres the server actually has (genres with
  fewer than 20 songs are hidden), then artists (search adds artists the server doesn't have yet), then an optional public Last.fm or ListenBrainz name
  (the same ones as Music you play elsewhere on the You page), then about 12 keep-or-skip
  30-second previews. Finishing writes a **Starter Mix** list (50 songs, at most 3 per artist) and files a few starter
  requests for outside artists. Picks become taste-layer events that fade with a 14-day half-life, so real listening takes
  over within two to three weeks. "Clear them" (You > Your starting picks) deletes only those events.
  Add `?preview=welcome` to the page's address to walk through it with sample data (`static/preview.js`): no sign-in, and
  nothing reaches the server.
- **Search**: "On this server" first (Navidrome's own search as the listener, so only their library), then "Get it" from
  YouTube Music (ytmusicapi; yt-dlp search if it is missing) and SoundCloud (yt-dlp). Results the listener already has are
  folded into "On this server". "Artist's top 10" requests an artist's top songs at once.
- **Requests**: one queue for the whole server (three people asking for one song make one download), the "On the way" list
  with a status per song, and an admin Requests tab (approve or deny, request log, limits). Ready songs land in the
  person's **Requested** playlist and get a heart the next time they open the page.
- **Player** (off until an admin switches it on, then each listener is asked once and can change it under You): `static/playing.js` is always loaded,
  `player.js`, `playerlook.js`, `playerqueue.js`, `playerwords.js`, `playerview.js`, `playerelsewhere.js` and `player.css` only for a listener who plays music here. `playweb.py` sends songs and counts plays,
  `stationweb.py` picks the next ones (`sonomill/mixes/station.py`), `wordsweb.py` has the words of a song, `handoffweb.py` the queue on another device, `homerows.py` fills Home's rows (`static/rows.js`, `static/rows.css`). Plan: `docs/designs/browser-player-79.md`.
- **Hearts**: any button with `data-love="<song id>"` loves that song, and `static/love.js` keeps all of them alike. Only loving wears a heart; what steers
  the station or the mixes never does.
- **The page's layout**: Home, Find, Library and You, with the listener's playlists, in a side list on computers and a tab bar on
  phones (`static/shell.js`, `static/shell.css`). Library's own pages: On the way, New songs to try, Where your music comes from,
  Describe a playlist, and one for each list. Its Songs, Artists and Albums come from `shelf.py` (`static/shelf.js`). The table of what is
  where is in the same plan.
- **Nightly "growing your library"** (`grow.py`, run from run-digest.ps1): a few songs a night per listener who finished
  onboarding (8 in their first 14 days, then 5), from their top artists, into a **New for you** playlist.

## Running it

    python -m sonoweb.server                 # http://127.0.0.1:4541/ (the download worker runs in the same process)
    python -m sonoweb.reqqueue status        # queue counts, storage, recent log
    python sonoweb\grow.py --dry-run         # what tonight's growth step would request

`contrib/windows/Register-SonowebTask.ps1` registers it to start at logon, like the dashboard. It binds to 127.0.0.1 by
default. To reach it from phones, publish it behind HTTPS (for example a Caddy route next to Navidrome) or over Tailscale,
and set `listener_web.host` / `public_url`.

## Switches and limits (dashboard\config.json)

`listener_web` (enabled, host, port, session_hours, keep_days, two_step_days, login_fails_per_10min), `onboarding` (enabled, pool, previews,
starter_size, half_life_days, weights, starter allowance) and `requests` (who: off / approval / trusted, per_day 25,
per_week 150, bulk_per_day 1, per_hour_server 60, one_at_a_time, storage_cap_gb 50, max_minutes 15, searches_per_min 30,
youtube_music, soundcloud, grow_*). Admins can change the common ones on the page (Requests > Limits).
`listener_dashboard` also holds the password switches (10 Dec 2026): `password_change` (on), `password_min_length` (8)
and `password_tries_per_10min` (5), editable in the Admin tab under Settings > People > What people can do. The page calls
Navidrome's own user API with the listener's current password, so Navidrome's `EnableUserEditing` must stay on (default). See
`docs/public/config.example.json`.

`onboarding.pool`: `"shared"` (owner's choice, 30 Nov 2026) offers genres, artists and Starter Mix songs from every library
on the server; only the songs in someone's mix are linked into their library. `"own"` keeps each listener to their own
library (a new listener then starts from YouTube Music picks).

## Where things live

| Piece | File |
|---|---|
| Switches and limits | `sonoweb/settings.py` |
| Navidrome sign-in, Subsonic as the listener | `sonoweb/ndclient.py` |
| What the server holds (snapshot + Sonomill genres) | `sonoweb/catalog.py` |
| Onboarding, Starter Mix, taste events | `sonoweb/onboarding.py` (read by `taste.py onboarding_events`) |
| Search | `sonoweb/songsearch.py`; a pasted link: `sonoweb/songlink.py` |
| Queue, quotas, worker, lists | `sonoweb/reqqueue.py` (SQLite `digest\requests\requests.db`) |
| Nightly growth | `sonoweb/grow.py` |
| Photos of artists (Deezer, then the artist's own YouTube channel) | `sonoweb/photos.py` |
| Release Radar (new songs by the artists each listener plays) | `sonoweb/radar.py`, docs/designs/release-radar-82.md |
| HTTP server and page | `sonoweb/server.py`, `sonoweb/static/` |
| Owner dashboard card (Lab) | `dashboard/panels/song_requests.py` |
| Tests | `tests/test_sonoweb.py` |

## Safety

Session cookie HttpOnly + SameSite=Strict (+ Secure behind HTTPS); every POST needs the header `X-Sonomill: 1`; a
request names a result this server returned to that session, never a URL; previews only for songs offered to that
session; sign-in failures limited per address on top of Navidrome's limiter; the password is never stored (only the
Subsonic salt + token Navidrome hands back, in memory). The page loads nothing from outside (no online thumbnails), so
nothing but the search words leaves the server. Downloads use only the sources Sonomill already has (yt-dlp for YouTube
and SoundCloud); no Deezer/Qobuz/Tidal token ripping and no Soulseek.

## Not in v1

In-player search through a Subsonic proxy (v2, a switch, off by default). Album requests (only "artist's top 10").
MusicBrainz clean-up of search results before download (downloads still go through the normal tagging nights).
A "Popular on this server" row (popular songs only shape the onboarding order for now).

## Home tab: the listener's own dashboard (30 Nov 2026, roadmap #17)

The first page a listener sees after signing in. `sonoweb/mydash.py` (data) + `static/home.js` (page), routes in `server.py`:

    GET  /api/home                -> stats, taste, mixes, discovery, sources, prefs (each part on its own; a broken file shows "unavailable" on that card only)
    POST /api/home/prefs          {discovery, discovery_per_week, onboarding_pool}
    POST /api/home/source/add     {platform: youtube|spotify|soundcloud|bandcamp|deezer, link, name}
    POST /api/home/source/remove  {id}

- Stats come from the listener's own nightly digest (`users.state_dir(uid)/digest.json`, browser plays included), taste from `taste-profile.json` ("New in your rotation" = burst clusters), Discovery from `discovery/trial-mix.tsv` and `state.json`, mixes from their own Navidrome playlists (getPlaylists also returns other people's public lists; those are dropped by owner).
- Isolation: the uid always comes from the session; a uid in the URL or body is ignored. Playlist links are never sent back. Tests: `tests/test_mydash.py`.
- Preferences: Discovery on/off and songs a week go to users.json (read by Discovery each Monday; the owner's record is read-only here); the onboarding pool choice goes to `listener-prefs.json` in their state folder and `onboarding.pool()` reads it.
- SoundCloud and Bandcamp links are saved, but `sources.py` only reads YouTube today, so they show "Saved" until per-listener SoundCloud/Bandcamp sync exists (extsources.py).
- Switches in `dashboard\config.json` "listener_dashboard": enabled, self_sources, max_sources (6), discovery_max_per_week (20).
