# Item 78: one settings menu, with Navidrome's useful settings in it (plan, 23 Dec 2026)

The owner's ask (23 Dec): somebody who runs Sonomill should in theory never have to open Navidrome's dashboard. Bring
over as many of its valuable settings as possible, point to the right Navidrome page for the rest, and regroup
Sonomill's own settings first, because there are many and they aren't grouped the way people look for them.

Two rules came with it:

- **What any user would reach for first goes first**, not what the owner uses most. The structure follows iOS Settings
  and Android's settings.
- **The look stays Sonomill's.** iOS and Android are the reference for structure only: order, grouping, how things are
  named, search. The components, type, colours, icons and wording stay ours
  ([design-system/DESIGN.md](../../design-system/DESIGN.md)), with the current admin theme. Nothing here recolours
  anything or copies an Apple or Google control.

78a to 78n are built: the owner saw the menu on 24 Dec and said yes, and it is the Settings page now.

**Checked against:** Sonomill `main` at `57304c7`; Navidrome 0.65.0 (what our Docker file runs) and 0.66.0 (the newest
tag), read from their source. Nothing was tried against a running Navidrome; each step says what still has to be.

## The short version

1. Settings has 18 tabs, and its index lists 31 rows, 12 of them on other pages. At least 40 more settings have no screen
   at all and can only be changed by editing `config.json`.
2. The new menu has **15 rows in five groups**, each showing its current value, with a search that finds single settings.
3. Of Navidrome's own admin pages, all but one can be used from Sonomill. The exception is transcoding formats, which
   stays a link on purpose.
4. Navidrome's server settings can be **read** from Sonomill today. They can only be changed in its settings file, with a
   restart. 15 of them are worth that; the rest are shown, linked or left out.
5. The work is 14 pull requests (78a to 78n), after 0.4.0. The menu itself is done after the first three.

## 1. The proposed menu

```
[ Search settings ]

  Sonomill 0.4.0, up to date · Navidrome 0.65.0, answering        (opens System)
  Finish setting up: 3 steps left                                 (only while steps are left)

  GET LISTENING
    Music sources             2 playlists, YouTube signed in
    People                    4 people, requests need your OK
    Connections               Tailscale and home network

  YOUR MUSIC
    Library                   6,214 songs, last scan 2 min ago
    Covers                    Light, AI off
    Lyrics                    Found online, AI off
    Mixes and Discovery       5 daily mixes, Discovery on Mondays

  EVERY DAY
    Notifications             Phone alerts on
    Appearance                Dark, compact
    Sign-in and security      Two-step required for admins

  THIS SERVER
    Storage and backups       212 GB free, backed up 05:15
    AI and Worker             Standard models, Worker paused
    System                    Updates, start-up, schedule, time zone

  CONNECTED
    Navidrome                 Plugin connected
    Services and keys         6 set, 1 not working
```

The values are examples. The groups are short on purpose: 3, 4, 3, 3 and 2 rows, 15 in all.

### Why this order: the iOS or Android pattern behind each group

| Group | Follows | What we take |
| --- | --- | --- |
| Search | Both put search in the settings app itself. Android's results show the setting's name, its value and where it lives | A field at the top that finds single settings, not only pages |
| The Sonomill row, and Finish setting up | iOS: the account row on top. Android: "About phone" and system updates | One row says what runs here and whether it's healthy. The setup row goes away once setup is done |
| **Get listening** | iOS: Wi-Fi, Bluetooth and Cellular come right after the account. Android: Network & internet, then Connected devices | The first group is what must work before anything else does. For a phone that's a signal; for a music server it's music coming in, people with an account, and a way to reach it |
| **Your music** | iOS: the block of features with a row each (Camera, Siri, Wallpaper). Android: Apps, Sound & vibration, Display | One row per thing people can name. "Covers" keeps its own row, since the owner once had to search for it |
| **Every day** | iOS: Notifications, Sounds and Focus together, then Face ID and Privacy & Security. Android: Notifications, Display, Security & privacy | How it bothers you, how it looks and who gets in |
| **This server** | Android: Storage, Back up, Battery and System together, below the everyday rows | The machine comes after the music |
| **Connected** | iOS: Apps, one row at the very bottom, holding every other app's settings | Other services get one page each behind one row, so they can't crowd the menu |

### What else we borrow

From [Android's settings guidelines](https://source.android.com/docs/core/settings/settings-guidelines),
[Android's app settings guide](https://developer.android.com/design/ui/mobile/guides/patterns/settings) and
[Apple's Human Interface Guidelines](https://developer.apple.com/design/human-interface-guidelines/settings):

- **At most 10 to 15 rows on one screen** (Android). We have 18 tabs today. The new menu uses the whole allowance, so a
  new feature joins an existing page and doesn't add a row.
- **Rows show the current value**, not a description (Android). Most questions end on the menu, without a tap.
- **Often-used settings at the top** of every page, not only of the menu (Android).
- **"Advanced" folds rarely used settings away**, only when it hides at least three, and names what is inside (Android).
- **Options for one task stay beside that task** (Apple). The queues people work through (requests, cover review, file
  check) stay on their own pages.
- **One setting can have several doors but only one home** (Android gives a setting its own screen with an entry from
  each place people look). We never build the same switch twice.
- **Plain names, no filler verbs** such as "manage" or "configure", and the row's name is the page's title (Android).
- **Fewer settings are better** (Apple). A setting nobody should need gets a good default and goes under Advanced.

The order of iOS's rows is from [Apple's iPhone guide](https://support.apple.com/en-al/guide/iphone/find-settings-iph079e1fe9d/27/ios/27)
and [9to5Mac on iOS 18](https://9to5mac.com/2024/09/18/ios-18-settings-whats-new/), and Android's groups are from
[9to5Google](https://9to5google.com/2024/09/12/android-15-settings-redesign/).

**What we don't know:** Sonomill collects no usage data, so "what a user reaches for first" is a judgement built on those
two menus, not a measurement. Step 78b has a small check: ask two or three people to find eight things (add a playlist, reset
somebody's password, get in from outside, stop a phone alert, change the wallpaper, free up space, see a backup, turn
on two-step) and count the first taps that go wrong. A row that two people miss gets moved or renamed.

### Settings or page? One rule

- **A choice that stays** (a switch, a limit, a schedule) lives in Settings.
- **A list you work through** (songs to check, covers to approve, requests waiting) stays on Library, Listeners or System.
- Each of those pages gets one link to its settings, and each settings page links back to its list.

## 2. Sonomill's settings today, and where each one goes

### The 18 Settings tabs

| Today | New place |
| --- | --- |
| All settings | Gone: the menu itself replaces it |
| Get started | "Finish setting up" at the top while steps are left; afterwards System > Setup guide |
| Appearance: theme, density, text size, start page, Today sections, status colour, glass, refraction, lens, reflection, wallpaper, wallpaper colours | Appearance. Theme, wallpaper and text size first; the four glass sliders under Advanced |
| Server config: time zone | System > Time zone |
| Server config: the `config.json` editor | System > Advanced > Configuration file |
| Covers: on or off, style, fill, official album art, AI outpaint (where, model, edges, live action, a night, cloud a day, quiet hours, hold for review) | Covers. The AI part is one block that opens when AI is on |
| Worker: pause, computer type, busy rule and wait, active hours, mains power, fullscreen, unload, limits, programs, pairing | AI and Worker > Worker |
| Schedule: job times | System > Schedule |
| Schedule: automations | System > Schedule > Automations |
| Storage & backups: folders, free-space levels, nightly backup, covers, music, how many to keep, readable check | Storage and backups |
| Lyrics: transcribe, engine, where it runs, vocals, note, lengths, time a night, retry, hours, models, lyrics in recommendations and their weight | Lyrics. Engine details under Advanced |
| Connections: how people reach the server, public address, path, listen on, port, connection test, fast song path (switch, host name, Caddy folder and port) | Connections. Path, listen on, port and the fast path's details under Advanced |
| Connections: who can open the Admin tab, always allowed addresses, wrong passwords allowed, stay signed in, trusted proxies | Sign-in and security |
| Alerts: on or off, usual level, reminders, level per check, test | Notifications |
| Services & keys: phone alerts (ntfy), webhook, check-in address | Notifications, beside the alerts they carry |
| Services & keys: backup location and password | Storage and backups |
| Services & keys: YouTube, SoundCloud and Bandcamp cookies | Music sources |
| Services & keys: Lidarr address and key | Services and keys > Lidarr, linked from Music sources |
| Services & keys: MusicBrainz contact, Last.fm, MyAnimeList, both AcoustID keys, hosted AI, FreeLLMAPI, Cloudflare | Services and keys, one row per service with its test |
| Updates: check, channel, install by itself, window, minor updates | System > Updates |
| Startup | System > Start with this computer |
| Navidrome plugin | Navidrome > Sonomill plugin |
| AI models: preset, order of services, hosted service, per job | AI and Worker > Models |
| About this dashboard | System > About |
| Data sources | System > Advanced > Data sources |

### Settings that live on other pages

| Today | New place |
| --- | --- |
| Listeners > a person's card: name, active, playlists, what they get, budgets, password, listen token, remove | People > the person |
| Listeners > Add someone | People > Add someone |
| Listeners > Requests, Limits: who can request, a day, a week, albums, an hour, storage cap, longest song, sources, nightly songs, trusted, blocked people and words | People > Song requests. The waiting list stays on Listeners > Requests |
| Listeners > Requests, New listeners: Starter Mix source and size, songs to try, popular row | People > New people |
| Listeners > Requests, My music: own playlists and how many, Discovery a week, own password and its rules, wallpaper, the five taste sources | People > What people can do |
| Listeners > Collections | People > Shared collections |
| Listeners > Access: multi-user, keep my music separate, gentle start, hide titles | People |
| Listeners > Access: two-step (yours and required for admins), logins that may never sign in, allowed devices | Sign-in and security |
| Listeners > Access: fast song path's outside port | Connections |
| Library > Tagging: write tags into your own songs | Library > Your own files |
| Library > Tagging: slowed and sped-up versions | Mixes and Discovery > Slowed and sped-up |
| Library > Tidy names | Stays on Library (a preview you work through), linked from Library > Your own files |
| Library > Following: follow by itself, whole discography, Lidarr on or off | Music sources > Following and Lidarr. The artist list stays on Library |
| Library > Activity tags | Stays on Library, linked from Mixes and Discovery |
| Library > Playlist box: on or off and its service | Mixes and Discovery. The box stays on Library |
| Library > File check, Recognise, Cover review, Talk | Stay: lists to work through |
| System > Machines: restart Sonomill | Stays, and also System > Restart |
| System > Machines: laptop on or off | Stays, linked from AI and Worker |
| System > Backups, Logs, Jobs, Health | Stay: they show state. Linked from Storage and backups, and System |
| System > Ask: the Ask box and its model | The box stays; its settings go to AI and Worker > Ask box |

### Settings with no screen today (`config.json` only)

Found by checking each key in `config.example.json` against the dashboard's panels, screens and setting modules.

| Keys | New place |
| --- | --- |
| `sources.soundcloud`, `sources.bandcamp`, `sources.bandcamp_purchases`, `sources.bandcamp_format`, `sources.audio_format` | Music sources, as plain switches and choices |
| `sources.soundcloud_allow_streams`, `sources.bandcamp_allow_streams`, `sources.youtube_fallback`, `sources.musicbrainz_match`, `sources.auto_promote`, `sources.auto_promote_hours`, `sources.quarantine`, `sources.promote_to`, `sources.bandcampsync`, `clean_tags` | Music sources > Advanced |
| `mixes.auto_genre_mixes`, `video_mixes.default`, `taste.enabled`, `taste.rotation_playlist` | Mixes and Discovery |
| `discovery.similar_artists`, `sources.soundcloud_discovery`, `sources.bandcamp_discovery`, `sources.discovery_youtube_mix` | Mixes and Discovery > Where Discovery looks |
| `discovery.listening_test` | Mixes and Discovery > Listening test |
| `taste.recommend_weight`, `taste.radio_weight` | Mixes and Discovery, one choice: Familiar, Balanced or Adventurous |
| `taste.short_half_life_days`, `taste.long_half_life_days`, `taste.short_weight`, `taste.cluster_similarity`, `taste.new_track_similarity` | No screen. Tuning values; they stay in the configuration file |
| `players.*` (switches for particular player apps) | Mixes and Discovery > Advanced: only the ones that still matter with the plugin connected |
| `health_services` | Notifications > Other services to watch |
| `assistant.wake`, `assistant.wake_idle_min`, `cover_vision_model`, `local_models.*`, `lm_link_device` | AI and Worker > Advanced |
| `admin_web.recheck_minutes` | Sign-in and security > Advanced |
| `nav`, `music`, `nd_data`, `ai`, `tailscale_ip`, `laptop_ip`, `main_playlist` | No editor. Shown under Storage and backups or System > About; a wrong folder here breaks the server |

## 3. Navidrome's settings: bring over, link or leave out

### How each kind can be changed

- **Its admin pages** (users, libraries, players, radios, share links, missing files, plugins) work through the same
  interface its own website uses. Sonomill already signs in there with its service account (`sonomill/accounts`,
  `sonomill/ops/bridge.py`) to make accounts, set passwords and connect the plugin.
- **Its server settings** can be read by an admin at `/api/config/` (with the slash). That answer depends on Navidrome's `DevUIShowConfig`,
  which is on by default in 0.65.0 and 0.66.0. No address changes them: they come from environment variables or its
  settings file, and are read once, when it starts.
- **A useful detail for Docker:** Navidrome's image also reads `navidrome.toml` in its data folder. So on a server where
  Sonomill can write there, a setting needs one file and a plain restart, not an edited Docker file. An environment
  variable wins over the file, though. Our `docker-compose.yml` sets nine, and two of them (the scan schedule and
  sharing) are in the list below, so 78m has to move those two into the file first.
- **Each person's own settings** (their Last.fm link, their players' keys) belong to that person's sign-in. They go on the
  listener page, not in the Admin tab, which keeps the rule that the listener page holds no admin rights
  ([forgot-password-27.md](forgot-password-27.md)).

### Its pages

| Navidrome page | Decision | Where, and why |
| --- | --- | --- |
| Users: username, name, email, admin, password, library access, last seen, add, delete | **Bring over** | People. Passwords, access and accounts exist already; name, email and admin are new. The last admin and Sonomill's service account are locked |
| Users: scrobble filter | **Link** | Written as code (JSON). Few people need it, and a form for it would be a project of its own |
| Libraries: name, path, default for new users, song counts, last scan, quick and full scan | **Bring over** | Library. Folders Sonomill made for a listener are shown but locked, since moving one breaks that person's music |
| Libraries: how songs and albums are told apart (PID) | **Link** | One wrong value makes every song look new |
| Libraries: add or delete | **Bring over** add; **link** delete | Deleting drops that library's songs from everyone's app |
| Missing files: list, remove one or all | **Bring over** | Library > File check, where broken songs already are |
| Players: name, top bitrate, format, send plays to other services, last seen, remove | **Bring over**, without renaming | People > the person > Apps and devices. A lower bitrate for one phone is the setting that saves mobile data. Navidrome gives an app its own name back each time it is used, so a new name wouldn't stay |
| Players: hide real file paths | **Leave out** | Technical, and off is right |
| Players: API keys (a password for one app) | **Bring over** | Listener page > You. Navidrome only lets the owner of an account make one |
| Radio stations: name, stream, home page | **Bring over** | Music sources > Radio stations |
| Share links: list, note, expiry, download allowed, remove | **Bring over** | People > Share links, only while sharing is on. Our Docker file switches it off on purpose, and that stays the default. While it is off the card says so, and where the line to change is |
| Plugins: on or off, which people and libraries, errors, look for new ones | **Bring over** | Navidrome > Plugins |
| Plugins: each plugin's own form, and 0.66's sign-in, network and storage permissions | **Link** | Every plugin brings its own form. The Sonomill plugin needs none, because Connect fills it in |
| Transcoding formats | **Link** | Each format is a command that runs on the server. Navidrome ships the editor switched off for that reason, and Sonomill shouldn't open it. We read the list, so the player screen can offer the names |
| Personal: Last.fm and ListenBrainz on or off | **Bring over**, late | Listener page > You > Send my plays, below the everyday things: most people have neither account. ListenBrainz is a token to paste. Last.fm opens its own page and comes back to Navidrome's address, so it needs that address to be right |
| Personal: theme, language, date format, first page, desktop notifications, volume levelling | **Leave out** | They only change Navidrome's own website, which this item is meant to make unnecessary |
| Jellyfin quick connect: approve a code | **Bring over** | Listener page > You, only while Jellyfin apps are allowed |
| About: version, uptime, settings list, copy as a file | **Bring over** | Navidrome > Server settings, as a list you can search |
| Playlists, albums, artists, songs, queue, refresh one album's details | **Not in this item** | That's browsing and playing, which the player decision covers |

The version decides what is shown. A field that 0.65 doesn't have stays hidden until the server runs a version that does.

### Its server settings

156 settings in 0.66.0, plus 33 developer ones (0.65.0 has four fewer). **Bring over** means it can be changed in
Sonomill (step 78m). **Show** means its value is in the list under Navidrome > Server settings, with the exact line to
add to change it by hand. **Needed** is Show plus a warning when the value breaks something in Sonomill.

**Bring over (15)**

| Setting | Where |
| --- | --- |
| `Scanner.Schedule`, `Scanner.ScanOnStartup` | Library > Scanning |
| `Scanner.PurgeMissing` | Library > Scanning, "Forget songs that are gone" |
| `EnableDownloads` | People > What people can do |
| `EnableSharing`, `DefaultShareExpiration`, `DefaultDownloadableShare` | People > Share links |
| `LastFM.Enabled`, `LastFM.ApiKey`, `LastFM.Secret` | Services and keys > Last.fm. Listeners can't send plays to Last.fm without them |
| `ListenBrainz.Enabled` | Services and keys > ListenBrainz |
| `Agents` | Mixes and Discovery, "Instant Mix uses Sonomill's picks". Today the plugin page only prints the line to add |
| `Jellyfin.Enabled`, `Jellyfin.QuickConnect` | Connections, "Let Jellyfin apps connect": more phone and TV apps for the same library |
| `EnableInsightsCollector` | System > Privacy. Navidrome sends anonymous usage numbers unless it's off |

**Needed (7)**

| Setting | What stops working |
| --- | --- |
| `Plugins.Enabled` | The Sonomill plugin |
| `AutoImportPlaylists`, `PlaylistsPath` | The playlists and mixes Sonomill writes never appear |
| `EnableUserEditing` | Listeners can't change their own password |
| `EnableNowPlaying` | Plays from apps that only report "now playing" |
| `Scanner.Enabled` | New songs never show up |
| `DevUIShowConfig` | This list |

**Show**

| Kind | Settings |
| --- | --- |
| Address and sign-in. A wrong value can lock everyone out, so there is no switch | `Address`, `Port`, `BaseURL`, `BasePath`, `BaseHost`, `BaseScheme`, `TLSCert`, `TLSKey`, `ShareURL`, `SessionTimeout`, `AuthRequestLimit`, `AuthWindowLength`, `ExtAuth.TrustedSources`, `ExtAuth.UserHeader`, `ExtAuth.LogoutURL`, `ClientIPHeader`, `AutoCreateUsers`, `HTTPHeaders.FrameOptions` |
| Folders and backups. Sonomill's own backup covers Navidrome's data | `MusicFolder`, `DataFolder`, `CacheFolder`, `Backup.Path`, `Backup.Schedule`, `Backup.Count`, `TranscodingCacheSize`, `ImageCacheSize` |
| Which picture or lyrics win | `CoverArtPriority`, `ArtistArtPriority`, `ArtistImageFolder`, `DiscArtPriority`, `LyricsPriority`, `EnableMediaFileCoverArt`, `EnableM3UExternalAlbumArt`, `EnableArtworkUpload` |
| How the scanner reads files | `Scanner.WatcherWait`, `Scanner.ArtistJoiner`, `Scanner.ArtistSplitExceptions`, `Scanner.FollowSymlinks`, `Scanner.IgnoreDotFolders`, `Scanner.RespectNoMedia`, `PID.Track`, `PID.Album`, `Tags` |
| How apps list music | `RecentlyAddedBy`, `AlbumPlayCountMode`, `PreferSortTags`, `EnableNaturalSorting`, `IgnoredArticles`, `IndexGroups`, `Search.Backend`, `Search.FullString`, `DefaultPlaylistPublicVisibility`, `SmartPlaylistRefreshDelay`, `EnableScrobbleHistory` |
| Streaming | `EnableTranscodingConfig`, `Transcoding.MaxConcurrent`, `Transcoding.MaxConcurrentPerUser`, `Transcoding.EnableCancellation`, `AutoTranscodeDownload`, `DefaultDownsamplingFormat`, `EnableReplayGain` |
| Outside services | `EnableExternalServices`, `Deezer.Enabled`, `Deezer.Language`, `LastFM.Language`, `LastFM.ScrobbleFirstArtistOnly`, `LastFM.MinScrobbleDuration`, `ListenBrainz.BaseURL`, `ListenBrainz.ArtistAlgorithm`, `ListenBrainz.TrackAlgorithm`, `Jellyfin.ServerName`, `Jellyfin.ExposedPublicUsers`, `Jellyfin.AutoDiscovery` |
| App quirks | `Subsonic.AppendSubtitle`, `Subsonic.AppendAlbumVersion`, `Subsonic.ArtistParticipations`, `Subsonic.DefaultReportRealPath`, `Subsonic.EnableAverageRating`, `Subsonic.LegacyClients`, `Subsonic.MinimalClients`, `EnableReportRealPaths` |
| Playing through the server's own speakers | `Jukebox.Enabled`, `Jukebox.Devices`, `Jukebox.Default`, `Jukebox.AdminOnly` |
| Troubleshooting | `LogLevel` (debug writes sign-in tokens into the log, so no switch), `LogFile`, `EnableLogRedacting`, `Plugins.Folder`, `Plugins.LogLevel`, `Plugins.AutoReload`, `Prometheus.Enabled` |

**Leave out**

| Why | Settings |
| --- | --- |
| Only the look of Navidrome's own website | `UILoginBackgroundURL`, `UIWelcomeMessage`, `HidePasswordLogin`, `MaxSidebarPlaylists`, `DefaultTheme`, `DefaultLanguage`, `DefaultUIVolume`, `UISearchDebounceMs`, `UICoverArtSize`, `UIAppendRemixers`, `UIPlaybackReportInterval`, `EnableCoverAnimation`, `EnableGravatar`, `EnableFavourites`, `EnableStarRating`, `GATrackingID` |
| Never touched by Sonomill: changing it makes every stored password unreadable | `PasswordEncryptionKey` |
| Internals with a good default | `UnixSocketPerm`, `EnforceNonRootUser`, `DbPath`, `EnableScheduledDBAnalyze`, `EnableArtworkPrecache`, `Matcher.PreferStarred`, `Matcher.FuzzyThreshold`, `FFmpegPath`, `MPVPath`, `MPVCmdTemplate`, `CoverArtQuality`, `EnableWebPEncoding`, `MaxImageUploadSize`, `MaxImageSize`, `Plugins.CacheSize`, `Plugins.MaxTaskDuration`, `Prometheus.MetricsPath`, `Prometheus.Password`, `Scanner.Extractor`, `Inspect.Enabled`, `Inspect.MaxRequests`, `Inspect.BacklogLimit`, `Inspect.BacklogTimeout`, `Jellyfin.MaxConcurrentStreams` |
| Old names Navidrome is dropping | `Scanner.GenreSeparators`, `Scanner.GroupAlbumReleases` |
| Developer switches (33, one of them listed as Needed) | Every other setting whose name starts with `Dev` |

### Changing a server setting from Sonomill (78m)

Built on 25 Dec as below, with these differences from the plan. All 15 are on one card, Settings > Navidrome > Change Navidrome's
settings, because each save restarts Navidrome and one card means one restart; the other pages link to it. Before anything is
written, Sonomill checks that Navidrome answers and that its file holds nothing Navidrome hasn't read yet. A change that is cut
off (no power, a restarted dashboard) is put back when the dashboard starts. The three that our `docker-compose.yml` sets stay
there, since what stands there wins, and got a line each in `.env`; the page gives that line. Restarting a Windows or Linux
service needs rights Sonomill doesn't have, so there the page gives the line as well.

A bad settings file stops Navidrome from starting, and a restart stops everyone's music. So one change works like this:

1. Show the old and new value, who is listening now, and that the music stops for a moment. Ask.
2. Save a copy of `navidrome.toml`, write the one setting and nothing else, and restart Navidrome.
3. Wait for it to answer, then read the setting back.
4. If it doesn't answer or the value didn't change, put the copy back, restart, and say what happened. When an
   environment variable is the reason, name it.
5. Tell the owner by phone alert when it was done from anywhere but the server PC, like the other guarded settings.

Where Sonomill can't write the file or can't restart Navidrome (Sonomill inside Docker sees that folder read-only; a
Windows service needs administrator rights), the page shows the exact line, a Copy button and where it goes.

## 4. Links into Navidrome

For everything marked Link, the row says what it is and what to do, for example **"Transcoding formats. Change these in
Navidrome"**, with an arrow that says it opens another site.

- Navidrome's pages have their own addresses: `<address>/app/#/transcoding`, `/app/#/library`, `/app/#/plugin/<id>/show`,
  `/app/#/user`.
- **The address is the hard part.** Sonomill knows how *it* reaches Navidrome (`navidrome_url`), and that can be
  `http://navidrome:4533`, which only works inside Docker. A new setting, Navidrome > Address, holds the one people's
  browsers use. It's filled in from what we know (the public address and path, else this computer or the Tailscale
  address with Navidrome's port and `BasePath`) and can be corrected.
- The server can't test whether a browser reaches that address, so each link shows the address, with "Wrong address?"
  beside it.
- Navidrome asks for its own sign-in the first time. The row says so.

## 5. What I'd push back on

- **Not every Navidrome setting is worth it.** Of 189 server settings, 15 are. Copying all of them would rebuild the problem
  this item is meant to fix.
- **Transcoding stays in Navidrome**, because that form runs commands on the server.
- **The server settings come last** (78m). It's the riskiest step and the one with the least daily use. Until then the list
  shows every value and the line to change it.
- **"Never open Navidrome" also needs a way to browse and play.** That part is the player decision, not this item.

## 6. The steps

One pull request each, in this order, from `main` after the one before it is merged. After 0.4.0, and after #416 and
#417, which change some of these screens. Every step: unittest, phone (375 px) and desktop, light and dark.

| Step | What | Done when |
| --- | --- | --- |
| **78a** (built 24 Dec) | Search finds single settings. One list of every setting: name, other words people use for it ("password", "wifi", "thumbnail"), where it is, how to read its value. The command bar uses it | "Lidarr", "two-step" and "time zone" each land on the control. A test fails when a setting has no entry |
| **78b** (built 24 Dec, the owner said yes) | The new menu as a preview beside today's Settings, with live values. Nothing moves; rows open today's screens | **The owner has seen it and said yes**, and the eight-things check is done |
| **78c** (built 24 Dec) | The switch: the new menu is Settings. Its rows replace the 18 tabs, and All settings goes | Every old address still opens the right place (tested), and nothing is more than two taps from the menu |
| **78d** (built 24 Dec) | People, and Sign-in and security: limits, access and two-step gathered from Listeners and Connections | Listeners > Requests is only the waiting list, and each setting has one home |
| **78e** (built 24 Dec) | Music sources: SoundCloud, Bandcamp, sound format and the sign-ins get a screen | No everyday source setting needs `config.json` |
| **78f** (built 24 Dec) | Mixes and Discovery, and the last `config.json`-only settings | Only paths and tuning values are left in the file |
| **78g** (built 24 Dec; the links still need a look on a real server) | The Navidrome page: address, links, server settings list, the Needed warnings | Every Link row opens the right page on Docker, on a sub-path and through Tailscale **[PC]** |
| **78h** (built 24 Dec; still to be tried on a real Navidrome; moving a library stayed a link) | Library: Navidrome's libraries, scan now, missing files | A scan can be started and followed, and listener folders are locked |
| **78i** (built 24 Dec; still needs a look on a real server) | People: name, email, admin, and each person's apps and devices | A phone's bitrate can be changed, and the last admin can't be removed |
| **78j** (built 25 Dec, [listener-apps-78j.md](listener-apps-78j.md)) | Listener page > You: my apps and their keys, Jellyfin code, and for the few who use them, sending plays to Last.fm or ListenBrainz. Asks for the password again, as changing it does, since the page keeps no Navidrome session | Linking and unlinking work on a real account **[PC]** |
| **78k** (built 25 Dec; a real search still has to be tried) | Radio stations, and share links while sharing is on | Add, change and remove work, and sharing stays off by default |
| **78l** (built 25 Dec; a plugin somebody really uses still has to be tried) | Navidrome's other plugins: on or off, who for, errors | A broken plugin shows its error in Sonomill |
| **78m** (built 25 Dec; one change on the owner's server is still to be tried) | Change the 15 server settings from Sonomill, as in section 3 | A deliberately bad value is rolled back by itself **[PC]** |
| **78n** (names built 24 Dec, website pictures 25 Dec; the eight-things check is open) | Get started, docs, screenshots and the website follow the new menu; the eight-things check again | A new admin finishes setup without opening Navidrome, apart from making its first account |

**Good places to stop:** after 78c the menu is fixed. After 78i, an admin hardly needs Navidrome's dashboard. 78j to 78m
can each wait or be dropped without breaking anything.

Making Navidrome's very first account stays in Navidrome: until that exists, Sonomill has nothing to sign in with.
