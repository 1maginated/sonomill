# Privacy: what Sonomill sends, and to whom

Read this to know which outside services a Sonomill install talks to and what each one sees. Checked against the code
on 11 Dec 2026, wallpapers on 14 Dec 2026 (v0.2.0 plus the work after it).

**Short version.** Sonomill has no telemetry, no analytics and no account. It never contacts the project or its author;
the one thing it asks GitHub is the list of Sonomill releases, once a week, or every hour on the Beta channel (below).
Everything it learns about your listening stays on your server. It does talk to the services it uses to build your
library, and each of those sees your server's IP address and the song or artist names it is asked about.

## What runs by default

| Service | When | What it sees |
|---|---|---|
| YouTube, SoundCloud, Bandcamp (through yt-dlp, a separate program) | Every library sync, and the weekly discovery | The playlists you added and the songs being downloaded. Discovery opens the YouTube Mix of songs you played lately, so YouTube sees those song ids. Your cookies file, if you set one, goes to that site only. |
| MusicBrainz and Cover Art Archive | Tagging new songs, finding covers | Song titles, artist names and release ids |
| LRCLIB and lyrics.ovh | Finding lyrics | Song title and artist |
| Deezer and iTunes search | The weekly speed-tier job | Title words of slowed, sped-up and nightcore songs, to find the original's length. Since 11 Dec 2026 it also downloads the original's 30-second preview clip, measures it on your server and deletes it right away. |
| GitHub (`api.github.com`) | Once a week, or every hour on the Beta channel: the update check (since 14 Dec 2026) | Your server's IP address and that it asked for Sonomill's release list. Nothing about your library, listeners or settings is sent. |
| Deezer (`api.deezer.com`) and YouTube Music search | When a listener added a Deezer playlist (since 18 Dec 2026), at each read | Deezer sees the playlist's id. YouTube Music sees "artist song" for each song not looked up before, to find it there. |
| YouTube Music, then Deezer (`api.deezer.com`, since 28 Dec 2026) and MusicBrainz for artists it does not show | Release Radar (since 25 Dec 2026), at night, while it is on | The names of the artists listeners play most, and the pages of their new releases. YouTube Music also gets the video ids of up to three songs by each, Deezer the titles of up to three. Songs from a release that Deezer or MusicBrainz lists are then searched on YouTube, and each one found is opened there once to read its day. Not who plays them. |
| Apple's song lookup (`itunes.apple.com`) | When a listener pastes an Apple Music link, or a Shazam link with Apple's song number in it, in Find (since 24 Dec 2026) | The number of that one song and the link's country. Nothing about the listener. |
| MusicBrainz | When a listener pastes a Spotify song link in Find (since 24 Dec 2026) | That one link, to look up which song it is |
| Wikidata (`www.wikidata.org`) | When MusicBrainz doesn't know that pasted Spotify link (since 25 Dec 2026) | The id of that one song in the link, then the numbers of the Wikidata entries it finds, to read the song's name. Nothing about the listener. |
| YouTube Music search (SoundCloud's when YouTube is off) | When a listener searches in Find, or pastes a song's link there | The words, the song and artist a link stands for, or a YouTube link's video id. Pasted words around a link aren't sent anywhere, except the song and artist in "X by Y". |
| Shazam, TikTok | Never | Nothing. A pasted link is read, not opened. |
| Spotify | Never | Nothing. Sonomill doesn't contact Spotify. A listener who wants a Spotify playlist has a transfer service of their choice (Soundiiz, TuneMyMusic) copy it to YouTube Music, and Sonomill reads that copy like any YouTube playlist. The service sees the listener's Spotify and YouTube playlists under its own privacy policy; it learns nothing about your server. |
| Deezer (`api.deezer.com`) | The weekly discovery, only when YouTube Mixes left the week short (since 22 Dec 2026) | The names of up to ten artists you have most songs of, and of artists like them, to find songs by similar artists. No key, no user name, nothing about plays. Settings > Mixes and Discovery > Similar artists switches it off. |
| Deezer (`api.deezer.com` and its picture host), then YouTube | Photos of artists for the listener page (since 1 Jan 2027), at night, each artist again after a few months | Deezer: the names of the artists in your libraries and the titles of up to three of their songs, to tell two artists with one name apart. YouTube, for artists Deezer doesn't know: the video ids of up to three of their songs, and the page of the artist's own channel. Nothing about who plays them. The photos are kept on your server, so listeners' browsers ask neither. Settings > People > What people can do > "See photos of artists" switches it off and deletes them. |
| Wikipedia | The playlist box, when its knowledge setting is "wikipedia" (the default) | Artist or genre names from your request |

Every request to MusicBrainz, Cover Art Archive, LRCLIB and Wikipedia carries a contact in its User-Agent, because those
services ask for one. It is the contact you set under Admin > Settings > Services and keys, or the project's GitHub page
when you set none ([KEYS.md](KEYS.md)).

## Only when you set it up

| Service | What it sees |
|---|---|
| Last.fm (your API key, from an account with Last.fm Pro) | Names of artists Deezer doesn't know, to find similar artists for discovery |
| Last.fm, for a listener who connects it (since 15 Dec 2026) | The public Last.fm user name that listener typed, read with your API key about once a week. Nothing is posted to Last.fm. |
| MyAnimeList, for a listener who connects it (since 15 Dec 2026) | The public MyAnimeList user name that listener typed, with your MyAnimeList Client ID, about once a week. Nothing is posted to MyAnimeList. |
| AniList, for a listener who connects it (since 26 Dec 2026) | The public AniList user name that listener typed, about once a week, with no key. Nothing is posted to AniList. |
| ListenBrainz, for a listener who connects it (since 19 Dec 2026) | The public ListenBrainz user name that listener typed, about once a week, with no key or token. Nothing is posted to ListenBrainz. |
| AnimeThemes, for a listener who connects MyAnimeList or AniList | The MyAnimeList numbers of the shows that listener is watching or scored 8 or more, to look up their openings and endings. No key and no user name are sent. |
| AcoustID (your keys, since 18 Dec 2026) | When you run the sound check on songs whose tags are missing, or on the unnamed parts of your long mixes: the audio fingerprint and length of each song or part. No file name, tag or path. |
| Your backup storage (restic: a folder, rclone, SFTP, S3, B2) | Your library and settings, encrypted with a password made on your server ([BACKUPS.md](BACKUPS.md)) |
| ntfy, a Discord or Slack webhook, healthchecks.io or Uptime Kuma | The text of an alert (which job or check failed) or a bare check-in ping |
| Cloudflare Workers AI (your token, since 18 Dec 2026) | Only when Settings > Covers sends cover AI to the cloud service: each cover's thumbnail, shrunk to 496 px, and a fixed prompt. No title, file name or path. Cloudflare lists the model as zero data retention. |
| A hosted AI service (Settings > AI and Worker, or `SONO_AI_URL`) | Only for the jobs whose order lists it: the prompts of those AI features, which can include song titles and your playlist box text. Settings > AI and Worker shows what each job sends. Local LM Studio and Ollama keep this on your own machines. |
| Hugging Face, Ollama's model library, GitHub | Model downloads for the AI extras you switch on, and the fpcalc or restic program when you press Get it on Library > Recognise or System > Backups. The download says which file, nothing about your library. |
| Your own Lidarr (since 18 Dec 2026) | The MusicBrainz ids of the artists and albums you hand to it, with your Lidarr API key. Lidarr then does its own searching and downloading under its own settings. |

## What never leaves your server

- Plays, skips, stars and ratings, from Navidrome, the Sonomill Bridge plugin or the browser extension.
- Listener accounts, passwords and keys. Keys you paste in Settings are stored in `dashboard/keys.secrets.json`.
- Two-step sign-in (since 21 Dec 2026): each account's authenticator key, sealed with `two-step.key`, and hashes of its recovery codes, in `two-step.secrets.json` in Sonomill's home folder. The QR code is drawn in your browser; the key goes to no other site.
- Where two-step sign-in doesn't ask for a code again (since 26 Dec 2026): for each account, keyed hashes of the networks and browsers where a code worked, with the day each was added and last used, in `two-step-places.secrets.json`. No address or device name is in it. The browser holds a random secret in its own cookie. A place goes 30 days after its last sign-in (Settings > Sign-in and security), with a new password, or with Ask everywhere again under You.
- The taste profile, mixes and recommendations, which are built on your server from the data above.

- What each of a listener's devices played last, and its queue (since 1 Jan 2027), with the browser and system it says it is ("Chrome on Windows"). Kept for two weeks, shown only to that listener on their other devices. Only with the player on.

Each listener's plays stay in their own data: one listener's history never shapes another's mixes.

### Wallpapers kept on an account (since 14 Dec 2026)

A listener's look (theme, wallpaper, glass, text size, motion) and their own wallpaper pictures live in that browser
only, until they switch on **Keep my look on my account** under Look. Then the server keeps them, so they follow the
account to another browser or phone:

- Pictures are stored on your server only, in `digest/looks/`, one folder per account named by a one-way hash of the
  account id. Nothing is sent anywhere else.
- Every picture is re-encoded on the server as a new JPEG. Location (GPS), camera make and model, comments, the colour
  profile and every other piece of metadata are dropped; only the pixels are kept, shrunk to at most 2560 px wide
  (1440 x 3200 for the phone picture).
- Each account has a cap for its pictures, 4 MB by default, set in the Admin tab under Settings > People > What people can do (`listener_dashboard.wallpaper_mb`).
- Anyone who can open the server's files, such as the server's owner, can see these pictures. Listeners who don't want
  that can leave the switch off; their pictures then never leave their browser.
- Switching it off copies the pictures back to that browser and deletes the server's copy and folder right away. The
  owner can switch the feature off for everyone (`listener_dashboard.wallpaper_account`); listeners can still switch
  their own copy off and have it deleted.

### Your music apps (since 25 Dec 2026)

Under You > Your music apps a listener can send their own plays to **ListenBrainz** or **Last.fm**. Both are off until they
connect them. Navidrome sends the plays, not Sonomill: the artist, title, album and time of each song they play from then on.
Navidrome keeps the ListenBrainz token or the Last.fm permission until they press Disconnect; Sonomill keeps neither.

### Music you play elsewhere (since 15 Dec 2026; "Taste sources" until 25 Dec)

A listener can add what they play outside Sonomill under You > Music you play elsewhere. Sonomill leans their mixes toward it, and
since 25 Dec 2026 plays with a date also count in their week on Home and in their look back, unless they switch that off. Each is off until that listener connects it, and the owner can switch each off for everyone in the Admin tab under
Settings > People > What people can do (`listener_dashboard.taste_lastfm`, `listener_dashboard.taste_youtube`, `listener_dashboard.taste_mal`,
`listener_dashboard.taste_anilist`, `listener_dashboard.taste_spotify`, `listener_dashboard.taste_listenbrainz`).

- **Last.fm**: only public data is read, by the user name the listener typed: their top songs of the last six months,
  their loved songs and the last 90 days of scrobbles. No Last.fm password or sign-in is asked for or kept.
- **ListenBrainz** (since 19 Dec 2026): only public data is read, by the user name the listener typed: their loved
  songs, their listens (song, artist, length, when, and on which service), and the songs in the newest Weekly Jams, Weekly Exploration and Daily Jams that
  ListenBrainz made for them. No ListenBrainz token is asked for or kept, and nothing is posted to ListenBrainz. A
  listener who wants their plays on ListenBrainz connects it under You > Your music apps; Navidrome keeps the token and sends the plays.
- **YouTube history** (a Google Takeout export): the listener chooses the .zip or `watch-history.json` on the listener page. Their
  browser reads the file and sends only the lines that look like music (video title, channel and when). Searches, ads and other videos stay
  on their device. The server checks those lines again and keeps songs only. Nothing is sent to Google.
- **Playlists from a file** (since 23 Dec 2026; Spotify's own data download, or a CSV): the listener's browser reads the file and
  sends only the artist, title, album and length of the songs in the playlists they tick. Followers, collaborators, dates and
  the rest stay on their device. The names are kept on your server until the playlist is removed, which deletes them at once.
  Nothing is sent to Spotify; YouTube Music sees "artist song" for each song, to find it there. Admins can switch this off
  (`listener_dashboard.playlist_files`).
- **Spotify history** (since 18 Dec 2026; Spotify's own data download, "Account data" or "Extended streaming
  history"): the listener chooses the .zip or the StreamingHistory files on the listener page. Their browser reads them and sends only artist,
  song title, when each play of 30 seconds or more began and how long it played. IP addresses, devices, countries, podcasts, audiobooks and
  private sessions stay on their device. The server checks those lines again. Nothing is sent to Spotify.
- **MyAnimeList** and **AniList**: only the public anime list is read, by the user name the listener typed (no password or
  sign-in on either). Shows they are watching or scored 8 or more are looked up on AnimeThemes; Sonomill keeps only those shows'
  openings and endings (artist, title, show name, opening or ending, watching or the score). The rest of the list is not kept.
- What is kept is reduced to artist, title, length, counts and dates (this year and the two before it), in that listener's own state folder
  (`digest/users/<uid>/taste/`, the owner's in `digest/taste/`). It is never shown to another listener or on the admin's pages. The
  listener page shows them counts and times, and the songs in their own look back.
- Together the sources can move a song's score by at most 10% ("A little", the default) or 20% ("More"), or not at all
  ("Off"), and they may add a few new songs to Discovery, at most a quarter of that listener's weekly trial songs.
- **Remove and delete** removes everything kept from that source for that listener right away. When a listener is
  removed with `users-admin.py remove`, their taste folder is listed with what is left behind;
  `python taste_sources.py forget --uid <uid>` deletes it. It is in the nightly backup like the rest of `digest/`, and
  older backups age out with the usual keep count.

### Look back (since 25 Dec 2026)

So that a listener can look back at their month and year, the nightly digest keeps their plays with each song's title, artist,
length and genres in their own state folder (`digest/users/<uid>/lookback/plays.json`, the owner's in `digest/lookback/`).
Navidrome has the same plays, but forgets those of a song that is deleted.

- Only that listener can open their look back. The pictures they can save, of the page and of the
  story's cards, are drawn in their browser and aren't sent anywhere.
- A song they played that isn't in the library has no cover here. If it was played from a YouTube video, the server asks YouTube for
  that video's picture when they open their look back, and keeps it beside the file above. YouTube sees the server and the video's id.
- Anyone who can open the server's files, such as the server's owner, can read the file.
- A listener who unticks every kind under You > Preferences > Look back at has no look back, and no new plays are kept for it.
  The owner can switch it off for everyone (`listener_dashboard.lookback`). What was kept stays until the file is deleted by hand.
- What they play elsewhere (above) is put in when they open it and isn't kept in this file.

## The website

The project site (1maginated.github.io/sonomill) sets no cookies and has no analytics or trackers. GitHub Pages hosts it
and keeps its own server logs.

## Turning things off

Each scheduled job can be switched off in `schedule.json` (see the note at the top of `schedule.default.json`), and the
AI extras are off until you switch them on. To stop the preview clips, remove `--previews` from the speed-tiers step;
the tiers then come from song lengths only.

To stop the update check, switch it off under Admin > Settings > System > Updates, which writes `"updates": {"check": false}` in
`dashboard/config.json` (or set `SONO_UPDATE_CHECK=0`). Sonomill then never asks GitHub for new versions.
