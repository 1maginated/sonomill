# Changelog

What changed in each Sonomill release, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and versions follow [Semantic Versioning](https://semver.org/). How to cut a release: [docs/RELEASING.md](docs/RELEASING.md).

Since 15 Dec 2026 a PR adds its line as a new file in [changelog.d/](changelog.d/README.md), not here, so open PRs stop
conflicting; the files are folded in when a release is prepared. Write it for installers, not for developers:
"Covers: AI-grown edges no longer show a white border", not "fix cover_ai.py pad bug".

## [Unreleased]

## [0.5.0] - 2026-12-30

**What's new, in short**

- **Your year in music.** Every listener can look back at a month, half a year, a year or all time: hours, top songs and
  artists, and what changed. In December the year plays as a story on Home, and its cards can be saved as pictures.
- **Settings is one menu.** 15 rows in five groups, everyday ones first, each with its value beside its name. The search finds
  single settings by words like "wifi" or "dark mode". Old addresses still work.
- **Navidrome from Sonomill.** Libraries, songs whose file is gone, people and their apps, radio stations, share links, other
  plugins and 15 of Navidrome's own settings. If Navidrome doesn't come back after a change, the old settings are put back.
- **Easier ways to add a song.** Paste a link from YouTube, Spotify, Apple Music or Shazam in Find, pick single songs from an
  album, or save a song to one YouTube playlist and it arrives. On Android, share a song straight to Sonomill (needs an
  `https://` address).
- **Plays from elsewhere count.** Listeners can add what they play on Spotify, YouTube and other apps, by themselves and only
  for themselves. A public AniList can steer the mixes too.
- **Release Radar** (off until you switch it on): a playlist of new songs by the artists each person plays.
- **Better copies by themselves** (off until you switch it on): when an album arrives, it takes the place of the YouTube copy,
  and plays, likes and playlists stay. Every swap has an Undo.
- **Better Instant Mix and Discovery.** Instant Mix looks at genre too, and no longer needs up to 15 seconds for some songs.
  Songs you replay on YouTube take at most half of a week's Discovery picks, so new ones always have places.
- **Sound data on any computer** (off until you switch it on): Radio, similar songs and the lists made from your taste work
  without a graphics card, with a 118 MB model.
- **Better AI covers.** Fewer of them show a seam, though one still can. Several computers can paint at the same time, and one
  list shows every changed cover with an Undo.
- **Backups without a command line.** "Get it" fetches the backup program after asking.
- **Signing in.** A two-step code only from somewhere new, and a forgotten password no longer hides the sign-in form.

**Before you update**

- 44 old script files leave the app folder. Schedules and `sonomill script <name>.py` keep working. Only a Windows task or a
  script of your own that starts or imports one of them has to change. 0.4.0 can't check this before it updates; afterwards
  System > Health names such a Windows task and what to use instead, and later updates wait when they find one. See "Removed" below.
- Docker: download the new `docker-compose.yml` too ([how](https://github.com/1maginated/sonomill/blob/main/docs/UPDATING.md)), then run
  `docker compose pull` and `docker compose up -d`.
- Windows with scheduled tasks: phone alerts need a task of their own. Run `contrib\windows\Register-HealthAlertsTask.ps1` once.
- Two-step sign-in asks for a code only when both the browser and the network are new. For a code every time, set "Remember
  where a two-step code worked for" to 0 in Settings > Sign-in and security.
- Sonomill now keeps each listener's plays for the look back, on your server only. Listeners choose under You > Preferences
  what they want to look back at, and an admin can switch it off for everyone under Settings > People > What people can do.

**Good to know**

- New and not yet tried by us against the real service: Lidarr, covers painted by a cloud service, AniList, Spotify playlists
  that arrive through a copy on YouTube Music, and Spotify's and Google's own data downloads. Installing the listener page
  and sharing a song from an Android phone hasn't been tried on a real phone.
- Better copies by themselves: on a real library we have only looked at the preview, not at a swap. The preview changes nothing.
- Release Radar can miss an artist when Deezer and MusicBrainz can't tell which one is meant, and an older song can still slip
  in. Look at `python -m sonoweb.radar --dry-run` before you switch it on.

**Everything that changed**

### Added

- Find: an album opens to show its songs, and you can request only the ones you want or the whole album. Songs you already
  have are marked and left out. Under On the way, an album opens too and shows how far each song is. An admin sees which
  songs were asked for before approving.
- Listener page: connect your public AniList under **You > Music you play elsewhere**, by your user name. The openings and endings of
  the shows you're watching or scored 8 or more lean your mixes and Discovery, as with MyAnimeList. It needs no key, so it works
  on every server. An admin can switch it off under Settings > People.
- Library > File check: better copies by themselves, off until you switch it on. When an album arrives, its version takes the
  place of the YouTube copy Sonomill added before, and plays, likes, playlists, tags and cover stay. Sonomill first compares the
  sound of both files from start to end, so a clean version, another edit or a new take is left alone, and it lists what it isn't
  sure about for you. It shows what it would do before you switch it on, swaps up to 10 songs a night (5 to 50), never changes
  your own files, and has an Undo for each song and for a whole night.
- `python -m sonomill.covers.ai trial --out FOLDER` paints 20 covers into a folder of your choice, with before and after
  pictures, so you can see what new cover settings do before anything in your library changes.
- Cover review: **In songs** lists every cover Sonomill put into a song: painted by AI, cropped, filled, official art, or
  found with "Find a cover". Each card shows the picture before and the one now, with **Undo**, and **Use it again** after
  that. Filter by kind, or search for a song or artist. Crops, fills and official art made before this update weren't
  recorded: those a Redo replaced are listed as "Changed earlier", the others can't be. A picture you put in yourself
  since is never overwritten.
- Settings > Covers: with "Hold AI covers for review" off, new songs keep getting AI covers. Before, switching it off
  stopped them, because Sonomill can't tell a photo from a drawing. Real people can get odd faces; Undo puts the old
  cover back. The switch stays on until you change it, and a cover where Sonomill finds a line always waits. It doesn't find
  every line.
- Cover review: AI covers painted before you switched the hold off stay where they are. **Use the good ones** looks at
  each of them again for lines, says how many it holds back, and asks before it writes the rest.
- Covers painted by another program into the covers folder's `out` folder go into the songs by themselves too when the
  hold is off, if they were made after that and Sonomill finds no line in them.
- AI covers can be painted by several places at the same time. Settings > Covers > AI outpaint has "Paint here too, at the
  same time": this computer, another computer and the cloud service share one queue, and no cover is painted twice. Each
  place can have its own hours, a slow or busy one doesn't hold up the others, and the page shows what each is doing and
  how long a cover takes there. Nothing changes until you tick a second place.
- "Wait while this computer is busy" (off at first) starts no new AI cover on this computer while its processor or memory
  is nearly full or its ComfyUI has other work.
- Backups without a command line: when restic, the program that makes the backups, isn't on your computer, Get started,
  System > Backups and Settings > Storage and backups now have a Get it button. It says what it downloads (about 14 MB from
  the restic project on GitHub) and asks first. A restic you already have is used and never replaced.
- System > Backups has a Back up now button when no backup has run yet or the last one failed.
- Instant Mix: `python -m sonomill.audio.similar_score` scores the similar-song picks on your own listening, beside "most
  played first" and chance. It only reads; the picks themselves stay as they were.
- Listener page: **You > Your music apps** shows which apps play as you and lets you limit the sound quality of each, to save
  mobile data. You can also give one app its own password and take it away later, let in an app made for Jellyfin with its
  6-digit code (while the server allows those apps), and send your plays to ListenBrainz or Last.fm. Nobody needs to open
  Navidrome's own website for these any more. It asks for your password first and closes again after 10 minutes.
- Settings > Mixes and Discovery > Blind listening test, off by default: hear new songs from your own YouTube Mixes and from
  Sonomill without knowing which is which, and find out whether Sonomill's picks can stand next to YouTube's. Up to three
  sittings of about 40 minutes. Nothing goes into your library, and the songs are deleted at the end.
- Your year as a story: every December a banner on top of Home plays the listener's year as a run of moving cards. It shows
  hours, the fullest month, days with music, the time of day, new songs, what changed, the artist and the song they played
  most (with a guess first), and their top five. It ends on the look back page. Every step is a tap, a swipe or a key.
- Nine of the cards can be saved as a picture. On a phone that opens the share menu, so it can go to the photos.
- Admins switch the story on or off and pick its first and last day under Settings > People > What people can do. The look
  back page can play it at any time of the year.
- Look back: every listener can look back at their year, each half year and each month on the listener page. It shows hours,
  top songs and artists, what led each month, what they played more and less of, when they listened, new songs that stuck,
  and days worth remembering. A card on Home says when one is ready, and all of December for the year so far.
- Look back: a button saves the 50 most played songs as a playlist, and another saves a picture to share.
- Sonomill now keeps each listener's plays every night, so a song that is deleted later still counts in their year. It starts
  with the plays Navidrome still has. Listeners choose under You > Preferences what they want to look back at, and admins can
  switch it off for everyone under Settings > People > What people can do.
- System > Health says when a scheduled job on your computer needs a file that is gone, which file, and what to use instead.
  Such a job can fail every night and still report success. `python -m sonomill.ops.lost_files` shows the full paths.
- Updates: a version that removes a file one of your own scheduled jobs uses isn't installed by itself. You get one message,
  and Settings > System > Updates names the job. **Install anyway** goes ahead.
- Settings > Navidrome: change 15 of Navidrome's own settings from Sonomill, among them downloads in apps, share links, Jellyfin
  apps, how often it looks for songs, and the Last.fm key. Navidrome restarts once for each save. If it doesn't come back, Sonomill
  puts the old settings back by itself and says why. This works where Sonomill runs beside Navidrome's Docker container;
  everywhere else the page gives you the exact lines to paste.
- Docker: `SONO_ND_SCANNER_SCHEDULE` and `SONO_ND_ENABLESHARING` in `.env` set how often Navidrome looks through the whole
  folder and whether people can make share links. Nothing changes until you set them.
- Settings > Navidrome lists Navidrome's other plugins: switch one on or off, pick who and which libraries it is for, see what it may do
  before it runs, and read why one doesn't start. Navidrome can also look for new ones from there.
- Tasks: a server whose jobs run from Windows Task Scheduler can watch scheduled tasks of its own next to Sonomill's. List their
  names under `watch_tasks` in `config.json` (Settings > System, Configuration file).
- Find: paste a song's link from YouTube, Spotify, Apple Music or Shazam, or the words those apps share with it, and get
  that song, ready to request. When a link doesn't say which song it is (TikTok, a playlist, a Short), the page says what to
  do instead. Spotify is never contacted; docs/PRIVACY.md lists who is asked about a link.
- Listeners > People: each person's card shows the apps and devices they play with. Set a limit on the sound quality for one phone
  to save mobile data, pick a sound format, or take an old app off the list. You can also change their name and email, and make
  somebody an admin or take that right away. Navidrome accounts that aren't set up in Sonomill have a card of their own.
- You > Music you play elsewhere (was Taste sources): every listener can add what they play on Spotify, YouTube and other apps, by
  themselves and only for themselves. The plays now count in Your week, the look back and Discovery as well as in the mixes, one
  listen counted once however it reached Sonomill. Each way has three plain steps, and removing it deletes everything from it.
- Spotify's and Google's downloads can be chosen as the .zip they come in, on a phone too. The browser reads it and sends only songs, times
  and lengths. A file added before this version keeps steering the mixes; choose it again and its plays get dates.
- New Spotify plays arrive through ListenBrainz a few times a day. When the link between the two ends, which Spotify does every six
  months, the page says so and how to link it again.
- Look back: where you played, and songs you play outside your library.
- Daily - Radio: `python -m sonomill.mixes.radio_score` tells from your own listening whether Radio would pick better songs if
  shared genres counted, as they do in Instant Mix. It only reads. Radio itself hasn't changed yet.
- Settings > Music sources has your radio stations: find one by name, kind of music or country (it asks radio-browser.info, a free
  public list), or add one by its address. Sonomill listens to a stream before it saves it, so a dead one doesn't end up in everyone's app.
- Settings > People shows the share links people made in Navidrome: who made each one, until when it plays and how often it was opened,
  with a way to change or remove it. Sharing itself stays off until you switch it on in Navidrome.
- Release Radar, off until you switch it on in Settings > Mixes and Discovery: each listener gets a playlist of new songs
  by the artists they play, in any music app, filled every night. It downloads songs, up to 3 GB for everybody together
  unless you change that. A song stays four weeks; a heart, two plays or a playlist of their own keeps it, and the rest are
  deleted 30 days later. It goes by who made the songs a listener already has, so an artist with the same name doesn't slip
  in. Where YouTube Music isn't offered, it asks Deezer's public catalogue, which needs no key.
  `python -m sonoweb.radar --dry-run` shows what it would add first. Listeners can switch theirs off, choose its size or leave an artist out. New installs find it as an optional step in
  Get started.
- Settings that were only in `config.json` have a place in the dashboard. People: how many nightly new songs somebody gets in
  their first days, and whether nightly new songs wait for your OK. AI models: the Ask box, and the models for cover review and
  the playlist box. Covers: the address of ComfyUI on another computer. Alerts: other services that System, Health looks after.
- Settings > Library: make Navidrome look for new songs now, or read every file again, and see it happen; rename its libraries, choose
  whether new accounts get one, and add another folder. Library > File check lists songs whose file is gone, and can make Navidrome
  forget them.
- Settings > Mixes and Discovery: how many genre mixes each person gets, where long YouTube mixes go, whether Sonomill learns
  from what people play and how close the picks stay to it (Familiar, Balanced or Adventurous), where Discovery looks for new
  songs, and how plays are noticed. These were only in `config.json`.
- Settings > Music sources: YouTube, SoundCloud and Bandcamp each on a card with their switches and sign-in, and what happens to
  a new SoundCloud or Bandcamp song: its audio format, and whether it joins the library by itself. A button downloads the
  albums you bought on Bandcamp. These were only in `config.json`, and the sign-ins were under Services and keys.
- Settings > Navidrome: links that open the right page of Navidrome, how Navidrome itself is set up as a list you can search with
  the line that changes each setting, and a warning when one of them stops something in Sonomill, such as playlist files being
  ignored. The Sonomill plugin is on the same page now, and old links to its own page still work.
- Admin: the search (Ctrl K) finds single settings by the words you'd use, such as "wifi", "2fa" or "dark mode". Each result
  shows the setting's value and where it is, and opens the page on that control.
- Listener page: on an Android phone you can install it as an app (**You > Sonomill on this phone**). Sonomill is then in the Share
  menu: share a song from YouTube, Spotify, Apple Music or Shazam, and it is ready in Find. Nothing is asked for until you press
  the button there. Needs an `https://` address, and Chrome, Edge or Samsung Internet.
- Instant Mix: `python -m sonomill.audio.similar_score` also tries nine extra reasons for a similar song, one at a time, on
  your own listening: shared genres, slowed with slowed, sung with sung, what you play or skip together, songs you skip a
  lot, one version of a song, no hour-long video mixes, and a limit per artist and per album. It says which ones help. All
  of them are off, so the picks stay as they were.
- Sound data for every install: Settings > AI and Worker > "Sound data" lets Sonomill work out how your songs sound, on the
  processor, with a 118 MB model. It is off at first. Once it is on, Radio, "New in your rotation", the lists made from your
  taste, Sonomill's picks in Instant Mix, activity tags that find more songs and Discovery's sound check work on any
  install, not only on one with its own PyTorch.
- A look back plays as a story for a month, a half year and all time too, not only the year. A month is a short one with a
  calendar of covers, one for each day. All time starts with the first song and shows a bar for every year.
- When a month or half year is over, its card on Home has "Play it". The look back page plays any of them at any time.
- Look back has "All time" beside Year, Six months and Month, with a list of the years and a playlist of the top songs.
- Admins can keep the story to the year alone under Settings > People > What people can do.
- The story has a card for where the music was played, for listeners who added plays from Spotify, YouTube or other apps. Songs without a
  cover get their place in the top five as a number.
- Listener page: save a song in the YouTube app and it arrives in your library. **You > Your source playlists** has the three steps:
  make one playlist, set it to Unlisted, paste its link. A playlist that is still private is told at once, and so are Watch
  later and Liked videos, which YouTube never shares. A link to a song opened inside a playlist works too.

### Changed

- Signing in as an admin on a new install opens Admin > Settings > Get started. Before, you landed on your own empty music
  pages and had to find **Admin** first. Once Sonomill has added a song, or you finish or postpone the guide, signing in
  opens your music pages as before.
- Opening the admin address (`/sonomill/admin/`) while signed out takes you back there after you sign in.
- System > Health: the memory alert names the AI model that fills the memory. While a scheduled job is using that model it is only
  a note; it stays a warning when the model sits idle or something else fills the memory.
- System > Health: when the fast song path is down but songs still play through Tailscale Funnel, that is a warning now, not a
  problem, so "problems only" alerts stay quiet about it.
- Discovery: songs you replayed on YouTube now take at most half of a week's picks, so there are always places for songs you
  don't know yet. New songs start from each of your tastes instead of only your most played songs, songs that several YouTube
  Mixes agree on come first, and a song you have already played in the browser or on a connected service no longer counts as
  new.
- Discovery: `python -m sonomill.discovery.replay_check` tells whether its picks would have found the songs you started
  playing in the last weeks. It changes nothing.
- Instant Mix also looks at genre: among songs that sound alike, those that share genres with the song you started from come
  first. On a real library this put the songs people played next a little higher. Songs without a genre are treated as before.
- Library, with no songs in it yet: the page says what to do next (the setup step that's left, or Sync now) and links to
  the jobs. Before, it showed a row of zeros and "n/a" and empty charts.
- Settings > Connections: changing the listener page's own port says when the public address still points at the old one, and that
  the port your router shows doesn't go there.
- Library's sections are grouped by what you come to do: To check, Add and make, and Tidy up. Its first section is now
  called Overview (it was Tagging). On a phone, one button under the title opens the same list, so nothing has to be found
  by scrolling sideways.
- Navidrome's page moved from Library to System, next to Machines. System and Listeners are in a new order, with what you
  need most first. Old links still open the right page.
- A number shows beside Library > Cover review and Listeners > Requests when something waits for you.
- Sonomill's own Windows scripts (`run-digest.ps1`, `run-discovery.ps1`, `boot-check.ps1`) start the modules in `sonomill/`
  instead of the old script files in the app folder. Most of those files leave with this version (see Removed). If a Windows task or script of your
  own runs one by its path, such as `python digest.py`, change it to `python -m sonomill.listening.digest` in the app folder;
  `sonomill/moved.py` lists every old name with its module. Schedules and `sonomill script <name>.py` keep working as they are.
- For an old copy of a Sonomill script in a music folder: copy `contrib/windows/old-name.py` over it, under the old name
  (docs/UPDATING.md).
- Headings in the admin's menus and lists are written normally ("To check") instead of in capitals, and the groups inside
  Library stand apart: a line above each one, and its pages stepped in under its heading.
- The README is half as long: what you get, a quick start with two downloaded files instead of a copy of the repository, and
  links to the rest. The full feature list moved to `docs/FEATURES.md`.
- **Settings is one menu now**: 15 rows in five groups, with the everyday ones first and what each is set to beside its name,
  instead of 18 tabs. Open a row for its settings; each one takes you straight to its switch, with a way back above it. Old
  addresses and bookmarks still work, and the search finds the old names too.
- Settings > People holds what counts for everyone: song requests, what people can do on the listener page, what new people
  get, and multi-user. Listeners > Requests is only the list of requests now. A new install can set its limits before the
  first request.
- Settings > Sign-in and security gathers two-step sign-in, who can open the Admin tab, the sign-in rules, your devices and
  the security checklist. Listeners > Access is gone; its old address opens this page.
- Settings > Connections shows the fast song path's outside port and its live check beside its other settings.
- Find: a pasted Spotify link that MusicBrainz doesn't list is now looked up in Wikidata too, so more of them give the song.
  When a link still doesn't say which song it is, "Type the song's name" empties the box for you. Spotify is still never
  contacted; docs/PRIVACY.md says what Wikidata sees.
- Two-step sign-in asks for a code only when both the browser and the network are new for the account, not at every
  sign-in. A place is remembered once a code worked there with "Don't ask for a code here next time" ticked, and until 30
  days after its last sign-in. A new password forgets them all, and so does **Ask everywhere again** under You.
  Settings > Sign-in and security sets the number of days; 0 asks for a code every time, as before.

### Removed

- 44 old script files left the app folder: `activity_tags`, `brain`, `brain_radio`, `cover_ai`, `curator`,
  `curator_apply`, `daily-mixes`, `deps-check`, `digest`, `diskguard`, `embed-opening`, `embed-songs`, `extsources`,
  `flow`, `freshness`, `funnelstat`, `gap-notice`, `gym-classify`, `health_alerts`, `lmroom`, `lyrics-align`,
  `lyrics-embed`, `lyrics-second`, `lyrics-transcribe`, `mix-detect`, `mixlist`, `mixplan`, `mixrefresh`,
  `model-compare`, `models`, `nowplaying-capture`, `prune-removed`, `radio`, `repair-bad-audio`, `replaygain-scan`,
  `runlog`, `shared_collections`, `songkey`, `sync`, `talkclass`, `taste`, `tempo_tags`, `worker_settings` and
  `ytlistens`. Schedules and `sonomill script <name>.py` keep working with every old name. Only a Windows task or script
  of your own that starts or imports one of these files has to change: use `python -m <module>` in the app folder, with
  the module from `sonomill/moved.py`. `python -m sonomill.ops.lost_files` names such jobs. For an old copy in a music
  folder, see "Old copies of Sonomill's scripts" in docs/UPDATING.md.

### Fixed

- Songs requested from an album in Find now arrive as that album, in its order. Each one had its own title as the album, so
  Navidrome showed them apart. Songs that are already in the library stay as they are.
- AI covers: a channel's logo in the lower black bar of a video no longer has to keep that bar in the cover. When Sonomill
  recognises the logo, both bars are cut off before the AI paints. It still misses a bar now and then. A title or a caption in a bar stays. Covers painted
  before stay as they are until you paint them again.
- Library > Cover review: every cover now names its song and artist, on the card and in the large view. It showed only the kind
  of picture and an id. Covers whose song isn't in your library any more are hidden, and no new ones are painted for
  such songs. Nothing is deleted: when the song comes back, so does its cover.
- AI covers: fewer blurred bars with a hard line where the picture starts, though a line can still show now and then. The AI was shown the picture lying on a
  blurred copy of itself and often kept that copy. It now starts from plain grey. Every cover is looked at after it is
  painted: a small difference in tone, a thin grey line and a band across a plain sky are evened out, a cover where it finds a
  line is painted once more, and if the line is still found, the cover waits under Library > Cover review.
- AI covers: a thumbnail that is a sharp picture on its own blurred, enlarged copy is cut to the sharp picture first, so the
  AI continues the art and not the blur. When that picture is almost square, it becomes the cover as it is, without AI.
  A title or logo outside the sharp picture, or across its edge, keeps the whole thumbnail.
- AI covers: lettering close to the edge of the thumbnail is no longer repainted, where the text detector is installed. It is
  put back over the painted cover too, because the painted colours ran into letters right at the edge.
- AI covers: cutting a blank white or black margin off a thumbnail no longer takes lettering with it. A title or a figure on
  plain white or black stays whole; only a margin around a real picture goes.
- Cover review: "Run checks" looks for a seam exactly where the picture ends, and for blur left beside it. Before, it
  looked 24 pixels away and missed most of them. The next run checks every waiting cover again.
- AI covers: when the computer that paints went to sleep or ComfyUI closed during the night, every cover left for
  that night counted as a failed try, and after three such nights Sonomill gave up on them. Now they stay in the queue. Two cover runs
  at the same time no longer paint the same song.
- Discovery: a song isn't picked twice in one week any more when a second upload has the song's name between bars, as in "Edit |
  Song name (Super Slowed) | Series". Such an upload of a song you already have isn't offered either.
- Health alerts on the Admin pages say a listener's name instead of "u2". Phone alerts, the event log on disk and the Ask box
  still get the id only.
- Library > Overview no longer says "0 songs" or "No songs yet" when all your music sits outside Sonomill's own folder: it shows
  how many songs Navidrome has.
- An empty chart says "No data yet" instead of drawing an axis with "1, 1", and the Covers page and "Your week" use plain words.
- Dashboard on a phone: long page names such as "Sign-in and security" take two short lines instead of three tall ones.
- System > Navidrome counts every song Navidrome has, in every format, not only the MP3 files in Sonomill's folder.
- Listening on a new install says that it fills in once there are plays, instead of "Unavailable" on every card.
- Messages and checks use the names you see on the pages, and say what to press or run on every kind of install.
- Instant Mix: some songs took up to 15 seconds and could turn up in their own mix. Sonomill sent Navidrome too few songs for
  them, because it counted songs whose file is gone or had no sound data for the song, and Navidrome then asked Deezer and
  Last.fm. Every answer is full now.
- The listener page after a look in a real browser: Top genres uses the genres in your own files when Sonomill hasn't given a song any (it said "(no genre)"), and Navidrome's "[Unknown Album]" and "[Unknown Artist]" no longer show: Home names the song you played last. The picked answer to "Long YouTube mixes" can be read again, long artist names keep their play count on one line, and Preferences and Appearance sit side by side on a PC.
- The guides, the website and Sonomill's own messages name the Settings rows as they are called now, and "Add someone" points to
  Settings > Library instead of Navidrome when a library would be shown to every new account.
- Settings > Navidrome shows Navidrome's own server settings again. It asked at the wrong address, got nothing, and then advised
  a change in Navidrome that wasn't needed. With the list there, it also says when share links are off in Navidrome.
- An admin is no longer signed out of the Admin tab when Navidrome happens to restart while Sonomill checks their rights.
- Health, "old script copies": the warning now clears when you replace an old copy with `contrib/windows/old-name.py`, as
  docs/UPDATING.md says. It kept naming the replacement as an old copy. An old copy of `lyrics-transcribe.py`, which the
  check missed, is now named.
- MusicBrainz: when it is busy it is asked a few more times, a second or two apart. This helps Library > Following, tagging
  and Release Radar.
- Forgot password: the sign-in form stays usable while a reset waits for an admin. It used to be hidden, so a password the
  admin had set in the meantime couldn't be typed.
- Forgot password: when an admin gives someone a new password, the reset that person had asked for is closed, and their
  sign-in page tells them to use the new one.
- Forgot password: a request for a mistyped or blocked username now shows on Listeners > People. Nobody was told before, and
  the listener waited for nothing. The person asking still can't tell which usernames exist.
- Forgot password: the Password resets card says when the phone alert didn't go through or no phone alerts are set up, and
  searching the dashboard for "reset password" goes to the waiting request first.
- Updates: restarting the listen receiver and the Now Playing poll on Windows also ends the old program when stopping its task
  leaves it running, however the task starts it. The update only calls it restarted once the old one is gone and the new one
  stays up.
- Discovery: a song you turned down stays away when another upload of it turns up, also when its name is in Russian,
  Korean, Thai, Arabic or another alphabet. Sonomill skipped those letters before, so it couldn't see that two uploads
  were the same song, and it could take two songs by one artist for one.
- Plays in the browser go to the right song for names in those alphabets, and for names in fancy small capitals.
- Settings: Save works on the first click after typing in a box on Connections, Covers, Lyrics and Worker. It took two clicks
  before, because the form was drawn again at that moment.
- Settings > Schedule on a server whose jobs are started by Windows scheduled tasks: each job now shows its Windows task, with the
  time that task really runs. It used to show the times of Sonomill's own scheduler, which mean nothing there. Home no
  longer says that this scheduler isn't running, since that is normal on such a server.
- Listeners > Add someone: on a new install nobody could be added without a command line, because Sonomill needs an admin account of
  its own in Navidrome. **Make it for me** beside that check now makes it, asks first, and keeps its password on your server only.
- The dashboard's header says "the listener page" when you came in through it, and no longer "tailnet device".
- Settings on a wide screen: the menu in the middle now stays on screen and scrolls by itself, so the row you picked stays in
  sight and its page always opens at the top. Going back finds each page where you left it, and on a phone the row you came from.
  The settings no longer repeat the name of their own screen under every line, or a heading that says the same as the one setting
  under it. The "My music" button no longer covers the end of a page on a phone.
- Admin dashboard on a phone: the picked group in Cover review is always fully in sight, "updated 24 s ago" beside a card's title
  isn't cut off, and Restart Sonomill has room under the text above it.
- Settings and Library show different numbers of songs when listeners have libraries of their own: Settings counts every library in
  Navidrome, Library > Overview only yours. Both now say so.
- Discovery's sound check no longer gives up because the computer is busy at that one moment. When another Sonomill job is
  running or memory is short, it waits up to 6 minutes for each listener and tries again. If it still can't listen, the
  Discovery line under Safety on the Home page says that the new songs were ranked without it, and why. Before, it only
  said that every step had gone well.
- The lists made from your taste work with fewer than 200 songs, and wait quietly while sound data is still being made.
- Updates: with Windows scheduled tasks, an update now also restarts the listen receiver and the Now Playing poll. They used to
  keep running the version from before it, so Instant Mix kept its old, slower answers until the computer was restarted. The
  first update to this version does it within 15 minutes. If the receiver doesn't answer afterwards, the update goes back by
  itself. Restart Sonomill restarts them too.
- Listen receiver: on Linux it starts again at once after a restart. It used to wait up to a minute, and browser plays sent
  in that time were lost.
- Welcome steps: when an admin has to OK requests, a new listener reads that their first songs wait for that. Before, the page said they
  were on the way.
- Find: a song without an album no longer shows Navidrome's "[Unknown Album]".
- Covers: the dark side of a picture isn't taken for a black bar any more. In a portrait lit from one side, the unlit part was
  cut away with some of the face. A black picture between two black bars usually still loses the bars, and so does a wide film whose
  lower bar holds a logo.
- Phone alerts on a server that runs Sonomill with Windows scheduled tasks: nothing started the job that sends them. Run
  `contrib\windows\Register-HealthAlertsTask.ps1` once to add it. Health and Settings > Notifications now say so when alerts are set
  up and that job doesn't run.
- Settings > Schedule: "Next run" is in the server's time, like the rest of the page. It was moved into your browser's time zone, so a
  job set for 03:30 could say 11:30 PM.
- Docker and Linux: System > Machines no longer asks for a Windows PowerShell command, and an install without Tailscale says so in
  words instead of "could not read tailscale funnel status (FileNotFoundError)".
- A new Docker install no longer says "the Sonomill scheduler has no status file (not running?)" in red for its first five minutes, and
  System > Jobs counts jobs that haven't run yet apart from failed ones.

## [0.4.0] - 2026-12-24

**What's new, in short**

- **Bring the music you already have.** A guide and setup steps for an existing library. Sonomill writes tags into your own
  songs only if you switch that on, and Library > Tidy names can rename them from their tags, with a preview and an undo.
- **Fix your library from one page.** Library > File check finds duplicates, broken files and songs with no cover or genre,
  and offers a fix for each. Library > Recognise names untitled songs by their sound (needs a free AcoustID key).
- **Follow artists.** New releases show up in Library > Following. Get them with one button or by themselves, and fill in
  the rest of a discography. Listeners can ask for whole albums.
- **Shared collections.** Give chosen listeners a folder of your music, and decide whether it reaches their mixes.
- **Better Daily mixes.** Refresh one on the spot, and use FLAC, Ogg, Opus and M4A songs as well as MP3s. Discovery picks have
  Play, Keep and Not for me on the listener page.
- **Songs played on YouTube count.** Each listener finds the steps on their own page, for the free Web Scrobbler add-on.
- **Playlists from a file.** Listeners can upload Spotify's own data download, or a CSV, and get their playlists and Liked
  Songs that way.
- **Easier to start and stop.** On Windows with pipx, Sonomill starts when you sign in, without a window, and gets a desktop
  icon. Restart and Stop are the first thing on System > Machines.
- **A shorter Docker install.** Download two files, set your folders and start: no git and no build.
- **Two-step sign-in** for any account, and admins can be required to use it.
- **Choose your AI.** Put local and hosted services in the order you want, each with a test.
- **Automations.** "When this artist's songs arrive, add them to this playlist", in Settings > Schedule.
- **Updates.** A Beta channel, and progress while an update installs.

**Before you update**

- Songs that Sonomill didn't add are no longer tagged unless you switch it on: Library > Tagging, "Write tags into songs
  Sonomill didn't add".
- Docker: run `docker compose up -d` in the folder with `docker-compose.yml` after the update, not only a restart, so that
  Navidrome gets its new settings.
- Weekly Discovery now ends a song's trial on every install. The first check can move several old trial songs out of the library
  at once, to `trial-removed` in your music folder. Press Keep on the ones you want first.
- The old /review page and the Project page are gone. Use Library > Cover review.
- 45 old script files are gone from the app folder. Their names still work in your schedule and with `sonomill script`. If a
  task or script of your own runs one by its path, see "Removed" below.

**Good to know**

- Radio, Brain playlists, Sonomill's own picks in Instant Mix, "More like this" and activity tags that find more songs need
  sound data of your songs. A new install can't make that yet, and the pages say so. Daily mixes and Discovery work without it.
- New and not yet tried by us against the real service: Lidarr, covers painted by a cloud service, Spotify playlists
  that arrive through a copy on YouTube Music, and playlists from Spotify's own data download.

**Everything that changed**

### Added

- An admin page that was open while Sonomill updated now shows "Updated to <version>. Reload" in its title bar, so it no longer keeps running the old page code (it showed the old Pair a Worker command after 0.3.1-beta.12).
- Settings > AI models lists every AI service Sonomill can use (this PC's LM Studio or Ollama, the Worker laptop, a hosted service such as Google AI Studio or OpenRouter, a FreeLLMAPI gateway), each with a Test, a default order, and the service each job tries first. A hosted service gets a daily limit and stops for the day when its key is refused or used up. The Hosted AI key's Test now calls the listed hosted service, and the key is only ever sent there. Jobs start using the order in the next steps; nothing changes until you change the list.
- Automations can give new songs one of your activity tags, for example "when songs by this artist arrive, tag them Study".
  "Take the tag off" on the rule undoes the last time, and only where Sonomill added it. (roadmap 41f)
- Automations: make your own "when this happens, do that" rules in Settings > Schedule. When new songs arrive (any, or only some artist, genre or whole albums) or a job fails or finishes, Sonomill can add the songs to a playlist, send a phone alert, or start a sync or a backup. (roadmap 41f)
- Settings > Storage & backups lets you choose the drive and folder your backups go to. It used to send you to Services & keys to type it.
- Settings > Updates shows more while an update installs: the step it is on, since when, how long it took last time, and how
  far the backup is. When a step takes much longer than usual, it says so.
- Updates: a Beta channel that follows each change. After every change to Sonomill whose tests pass, a Beta comes out,
  and a server on Beta with "Install by itself" on installs the newest one in its update window, with the usual backup,
  health check and rollback. On Beta the server looks for one every hour, and a Beta it will install by itself gets no
  popup or "is out" message, only "Sonomill updated to ..." afterwards. Stable servers never see a Beta.
- Library > Health: "Same song in two files" now lists each file's quality (for example FLAC, lossless or MP3, 128 kbps) and says which copy is clearly the better one, so a quality upgrade is easy to spot. Nothing changes by itself (roadmap 55 step 1).
- Library > File check: "Use the better copy" on a song you have in two files, when one is clearly better. The better copy
  takes the other one's place with its plays, likes, playlists, tags and cover kept, and Undo puts the old file back. The
  better file itself stays where it is, so an album stays whole. Songs Sonomill added stay MP3, at 320 kbps.
- Instant Mix, AutoPlay and Song Path in any player can now use Sonomill's picks: set the Sonomill Bridge plugin's similar-songs URL to the receiver's `/similar` address. Sonomill answers by sound, from the same library the song is in.
- Listener page: You > Count what you play on YouTube gives each listener the steps for the free Web Scrobbler add-on and
  their own two details, says where their address works, and shows the last song Sonomill heard. The last screen of a new
  listener's first sign-in points there, and Settings > Get started has a step for it.
- The listener page takes browser plays itself, at `/listen/` below its own address, so a browser that opens the page can
  also send its plays. Addresses that were already set up keep working.
- Library > Following: "Fill in a discography" shows the artist's albums and gets only the ones you tick, and Songs opens an
  album so you can pick single songs. "Get it" on a new release lists its songs the same way. With Lidarr on, albums go whole.
- Settings > Covers: cover AI can run on a hosted service with your own key, for a PC with no graphics card. Pick
  "Cloud service" under Where it runs, or keep ComfyUI first and tick "Use the cloud service when ComfyUI is down".
  The first service is Cloudflare Workers AI (its account ID and token go in Settings > Services & keys); only each
  cover's thumbnail and a fixed prompt are sent. Sonomill stops at "Most cloud covers a day" (70 by default, under
  Cloudflare's free daily allowance), and a refused token or a used-up allowance stops it for the night.
- Listeners > Collections: each shared collection now has a Mixes choice (never, only what they play, or like their own music), and you can set it differently for one person. Never stays the default.
- Listeners > Collections: each shared collection has a Playlist switch (off by default) that adds one playlist of the whole collection to the library of everyone who has it, and you can turn it on or off for one person.
- Library > File check: "Find covers" looks up every song on the No cover list at once, with one cover per album, and "Use the covers found" adds them after you've looked through the pictures, with one Undo for all. Handy for a library you brought along with its art missing. (roadmap 48h)
- Discovery on the listener page's Mixes tab now does something: each pick on trial has Play, Keep and Not for me, with the days left on its trial and Undo on the toast. Keep holds the song for good; Not for me takes it out of the listener's lists within about 10 minutes, and the next week's picks take both into account (kept songs seed more like them, a dropped song's seed gives fewer picks and its artist is held back for 8 weeks). The weekly judge settles each choice. The card also sits further from Your mixes and spans the page (roadmap 68).
- The listener page has four new built-in wallpapers drawn in Sonomill's own style: Orbit (a tilted ring round a sun disc) in ink and paper, and Groove (a record's grooves under a halftone sun) in kiln red and rose. They come first in the wallpaper picker. The picker shows small copies, so opening it loads less.
- On phones, the guides' menu now wraps onto a second row instead of hiding links off the side.
- Follow an artist: `python -m sonomill.ops.follow add NAME` follows an artist by their MusicBrainz id, and `check` lists their new albums, EPs and singles since the day you followed them (roadmap 53 step 1). Nothing downloads yet.
- Library > Following: "Get new releases by themselves" for each followed artist (off by default). After each check, that
artist's new releases that are out and not in the library arrive without a press, through Lidarr when "Get albums with
Lidarr" is on and the request queue otherwise, a few a night (roadmap 53 step 4a).
- Library > Following: "Fill in a discography" for a followed artist. Sonomill counts their studio albums on MusicBrainz, says how many seem to be in your library already, and asks before it gets the rest, through Lidarr when "Get albums with Lidarr" is on and the request queue otherwise (roadmap 53 step 4b).
- Library > Following: "Get it" on a new release that is out. Sonomill reads the release's track list from MusicBrainz, finds each song on YouTube Music (the right length, not a live or remix version) and puts it in the song request queue as your request, so the album arrives one song at a time in your Requested playlist, inside the server's request limits. The row then says how many songs were requested. With "Get albums with Lidarr" on, the Lidarr button shows instead.
- Library > Following: follow artists by name (MusicBrainz lists namesakes to pick from), see their new albums, EPs and singles with Clear and Clear all, and Check now. The nightly run checks by itself and does nothing while no one is followed.
- The genre tagger now keeps a record of the Genre values each file had before it writes (`genre-changes.jsonl`), and `python genre-tagger.py --undo` puts them back: everything, one run (`--run`), or chosen songs. A file whose Genre changed again since is left alone.
- Docker images on GHCR: every release and every Beta now gets a ready-made image at ghcr.io/1maginated/sonomill (tags: the version, latest, beta). Set SONO_IMAGE in .env to pull it instead of building (INSTALL.md).
- Library > File check: **Download again** on a broken song Sonomill downloaded from YouTube (silent, unreadable or with no length). After asking, it puts the song on the nightly repair pass's list with three fresh tries and starts the pass for that song at once; the pass swaps in a fresh copy only once it plays, and keeps the old file in the bad-audio-quarantine folder. The page shows when the copy is downloading, waiting, done or given up, with Try again after a give-up. SoundCloud and Bandcamp songs and files Sonomill didn't add now show "replace the file" instead, since they can't be fetched by a YouTube id.
- Library > File check: **Find a cover** on a song with no picture. It looks the song's Title and Artist up on MusicBrainz (the same strict match the source downloads use) and takes the release's front cover from the Cover Art Archive, without changing the song; the row then shows the picture and the release it came from. **Use this cover** asks first, then writes it into the file (MP3, FLAC and M4A), and **Recent covers** has an Undo that takes it out again while the file still carries that picture. Songs Sonomill didn't add need Library > Tagging's "Write tags into songs Sonomill didn't add" switch first.
- Library > File check: songs with no genre have "Try the genre again", which asks first and puts the song back on the next nightly genre pass. Before, the genre pass never looked at a song a second time.
- Library > File check can now fix copies of the same audio: pick the copy to keep and, after a question, the others move out of the library to a duplicates quarantine next to it. Recent fixes on the same page puts them back with Undo. Sonomill's own songs never move, and each file is checked again before it does.
- Health checks: a warning when the music folder or a Windows task still uses an old copy of a Sonomill script, which updates
  never reach. docs/UPDATING.md says what to do for each file.
- Health checks: a warning when listeners' taste sources (Last.fm, ListenBrainz, MyAnimeList) are not being read.
- Settings > Services and keys now tests each key against its own service: a row shows Works only after a test reached the service, Not working with the service's own reason when it refused, and Saved, not tested otherwise. Keys in the wrong shape (an app name pasted as a MyAnimeList Client ID, for example) are caught before saving. Phone alerts and the webhook get a Send a test alert button.
- Library > File check: a new page with the library health counts and lists, Scan now, and Ignore or Show again per item. It only reads your music.
- New library health report: one list of copies of the same audio, the same song in two files, broken files, songs with no cover and songs with no genre, each with a suggested fix. It only reads the library; the page and the fixes come next.
- Lidarr connection (roadmap 54, step 1): for people who already run Lidarr, `python -m sonomill.ops.lidarr` adds an
  artist or asks Lidarr to get one album by its MusicBrainz id. Its address and API key go in Settings > Services &
  keys. Nothing in Sonomill sends anything to Lidarr on its own yet.
- Library > Following: if you run Lidarr and added its address and key, turn on "Get albums with Lidarr" to send a followed artist's new release to Lidarr with one button. The list then shows whether Lidarr wants it, is downloading it or has it in your library.
- Mixes: a listener who connected ListenBrainz under You > Taste sources gets a "Daily - ListenBrainz" list with the
  songs of their ListenBrainz Daily Jams, Weekly Jams and Weekly Exploration that are in their library. It goes away
  when they disconnect ListenBrainz or set Taste sources to Off.
- Listeners can connect ListenBrainz under You > Taste sources by their public user name: their loved songs, recent listens and the newest Weekly Jams, Weekly Exploration and Daily Jams now shape their mixes and Discovery. To send plays to ListenBrainz, they add their token in Navidrome's Personal settings; Sonomill keeps no token.
- Get started, `sonomill setup` and `sonomill run` now tell you about the listener page (mixes, search, requests) and link to it.
- Library > Recognise: "Songs inside your mixes" listens to the parts of a long YouTube mix that have no name, such as "Track 3" or a mix without chapters, and names the songs by their sound. They then count toward your taste and can come up in Discovery, like the chapters that have names. It needs fpcalc and your AcoustID keys, and changes no song. (roadmap 48i step 4)
- The mix report now reads chapter marks in every format: a long file with two or more chapters is treated as a mix, ahead of title words, length and silence gaps. Like every mix, it's then kept out of Daily mixes, Radio and the curated playlists by default.
- Listener page: "Refresh now" on a Daily mix swaps today's songs for new ones, up to 3 times a day per listener. The
  new list is ready within about 10 minutes. Radio and Discovery keep their own daily lists.
- A long YouTube mix you play now counts toward the songs in it: Sonomill matches the mix's chapters to songs in your library, and the ones you heard steer your Daily mixes, Radio and recommendations. Songs you keep hearing in mixes and don't have yet can turn up in Discovery on their own (at most five a week). Podcasts and other talk with chapters never count. (roadmap 48i step 3)
- Daily Mixes now include FLAC, Ogg, Opus and M4A songs, using the genres already in their tags (nothing is written to those files), and a song's synced lyrics are found next to it. MP3s are picked exactly as before.
- Settings > Navidrome plugin: one Connect puts the Sonomill Bridge plugin into Navidrome, points it at Sonomill's receiver with its own token and switches it on, through Navidrome's admin interface (Navidrome 0.64 or newer, no restart). It keeps any plugin setting you chose and the listeners you ticked, replaces an older copy of the plugin, and asks first. Get started lists it as a later step, and `python -m sonomill.ops.bridge status|connect` does the same from a shell. With Docker, copy the plugin file into Navidrome's plugins folder first; the page says where.
- Listener page: first login now offers an optional "Bring your listening history" step after the artists. A listener can
  add a public Last.fm or ListenBrainz name there, so their first mixes start from what they already play. YouTube and
  Spotify history files can still be added later on the You page.
- Listeners can add a public Deezer playlist on the listener page. Sonomill reads its track list, finds each song on YouTube
  Music and keeps the playlist in step like a YouTube playlist. Spotify, Tidal and Apple Music links get a clear reason
  they aren't read yet (roadmap item 52, step 1).
- Preview what new people see. Settings > Get started has **Preview as a new admin**, which walks through the setup steps of a brand-new install, and a link to a new listener's first sign-in (also on Listeners > People). Both use made-up answers and sample music. Nothing is saved, sent or started.
- Library > Recognise shows the two things it needs until both are there. "Get it" fetches the small fpcalc program from
  Chromaprint's official release, checks it and keeps it in Sonomill's own folder, so there is nothing to install by hand.
- Library > Recognise: songs with a missing or placeholder title or artist, recognised by their sound, next to what the file says now. Tick the right ones and Write tags (it asks first) to set their title, artist and album; each write can be undone, and Dismiss keeps a wrong match off the list.
- Every release now has `docker-compose.yml` and `env.example` attached, set up for the ready-made Docker image. A new
  Docker install needs only those two files: no git, no copy of the repository and no build.
- Rename preview (roadmap 48g step 1): `python -m sonomill.ops.rename_plan` lists where each song Sonomill didn't add
  would go if it were renamed from its tags (`{albumartist}/{album}/{disc}{track} {title}` by default), with clashes,
  songs missing a title or artist, and paths too long for Windows left where they are. It only writes
  digest/rename-preview.json and .md; no file moves yet.
- Find can request any album: Albums looks it up on MusicBrainz (albums and EPs), leaves out the ones you already have, and a request waits for an admin's OK like a song. It uses your one album or top 10 request of the day. Once approved, its songs arrive one at a time in Requested. Admins can switch Whole albums off in the request limits.
- System > Machines has a Restart Sonomill button. It asks first, then restarts the dashboard and the listener page through whatever started them: Sonomill's own scheduler (`sonomill run`) within a minute, or the Sonomill Updater for Windows scheduled tasks (at once) and Docker (within 15 minutes). A sync or nightly job that's running keeps going, and the card says how to restart by hand where neither can (roadmap 64).
- Settings > All settings now lists the switches that live on other pages: writing tags into your own songs, Tidy file
  names, File check, Following and Lidarr, and Shared collections.
- Get started has a later step, Get albums with Lidarr, for admins who already run Lidarr: it says where to add Lidarr's address and key and opens Library > Following, where the switch is.
- Get started now shows whether your second computer (the Worker) is connected, switched off or not reachable, next to its "Later" line, using the same check as Home.
- Listeners > Collections: share a music folder you already have with chosen listeners. Sonomill links it into its own Navidrome library and gives that library only to the people you switch on; new listeners get it only if you say so. Their mixes, Discovery and radio keep to their own music, and the listener isolation check accepts exactly those grants (roadmap 48d, first step).
- `python -m sonomill.tags.soundid scan` recognises songs with missing or placeholder tags by their sound (Chromaprint
  and AcoustID) and lists the artist, title and album it suggests. It writes nothing into songs yet. Needs `fpcalc` and
  a free AcoustID key under Settings > Services & keys (roadmap item 48e, step 1).
- Spotify history as a taste source: under You > Taste sources a listener can choose the StreamingHistory files from Spotify's own data download (Account data or Extended streaming history). Their browser sends only artist, title, play count and last play for songs of the last year, and their mixes and Discovery lean toward what they play there (roadmap 42e). The admin can switch it off under Listeners > Requests > My music.
- Spotify playlists: You > Your source playlists has a Spotify choice with four steps. A free transfer service copies your
  playlist to YouTube Music and keeps the copy up to date, and Sonomill follows it. No Spotify Premium and no key. The free
  plan covers one playlist of up to 200 songs; playlists Spotify makes, like Discover Weekly, can't be copied.
- **Settings > Startup**: says how Sonomill starts on this computer and, for a pipx install, has a **Start Sonomill with this PC** switch (it asks first, then sets up the same Windows scheduled task or systemd user service as `sonomill service install`, or removes it). Docker and the original server's own scheduled tasks already start Sonomill, so the page only says so for them. Get started has a matching "Start with this PC" step, and INSTALL.md now opens with how Sonomill starts on each system.
- Stop Sonomill: a button beside Restart on System > Machines, and `sonomill stop`. `sonomill start` starts it again without a window.
- **Windows:** a Sonomill icon on the desktop and in the Start menu, from Settings > Startup or `sonomill shortcuts install`. It opens the dashboard, and starts Sonomill first if it's off.
- Taste sources: a listener can connect their public Last.fm profile under You > Taste sources. Their top, loved and
  recent songs there nudge their mixes a little (up to 10% of a song's score) or more (20%), and may add a few new
  songs to Discovery. "Disconnect and delete" removes everything read at once. The owner can switch it off in the
  Admin tab under Listeners > Requests > My music.
- Taste sources: a listener can connect their public MyAnimeList anime list under You > Taste sources. The openings and
  endings of shows they're watching or scored 8 or more (looked up on AnimeThemes) nudge their mixes and can become
  Discovery picks. It needs a free MyAnimeList Client ID, which the admin adds under Settings > Services and keys; the
  owner can switch it off in the Admin tab under Listeners > Requests > My music.
- Taste sources: a listener can add their YouTube and YouTube Music history from a Google Takeout export
  (watch-history.json) under You > Taste sources. Their browser picks out the music from the last 90 days and sends only
  that; songs they watch often nudge their mixes and can become Discovery picks. A newer upload replaces the last one,
  and "Disconnect and delete" removes it. The owner can switch it off in the Admin tab under Listeners > Requests > My music.
- Get started: a new recommended step, "Tidy file names", sits right after "Songs you already have" and opens Library >
  Tidy names. It only asks for a look when you have songs of your own and let Sonomill write into them; otherwise it
  is done and your file names stay as they are.
- Library > Tidy names: rename the songs you brought with you into Album artist / Album / track Title folders from their tags, after a preview. It asks first, needs "Songs you already have" on, keeps each song's plays, tags and mixes, and Undo last rename puts every name back.
- Listeners > Access: see who has two-step sign-in on, and turn it off for someone who lost their phone and recovery
  codes. "Require it for admins" (off by default) opens the Admin tab only for admins who have it on; the others are sent
  to the card that turns it on.
- Two-step sign-in for the listener page: on the You page, any account can turn on a code from an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password, Aegis and the like) after the password, with ten one-time recovery codes for a lost phone. It covers this page and the Admin tab; the music apps keep using the password. An admin can turn it off for a listener who lost their phone with `python -m sonoweb.twostep off USERNAME` (roadmap 56).
- The Worker computer now reports which Worker files it runs. Settings > Worker and System > Machines say whether they match the server's ("Up to date") or the Worker should be updated by running install.ps1 again ("Update recommended"). A Worker installed before this change shows "Update recommended" until it is reinstalled once; it keeps working meanwhile.
- Library > Tagging: new switch "Write tags into songs Sonomill didn't add", off by default. While it is off, the genre tagger, ReplayGain, tempo tags and activity tags write only into songs in Sonomill's own folders and leave the rest of your music as it is. Undo still works on anything written before.
- Get started: new recommended step "Songs you already have" to make that choice.
- Long YouTube mixes (one video with many songs in it) get a "YouTube mixes" playlist of their own. Each listener picks once on their Home page where these mixes go: in that list only (the default), in the list and in their Daily mixes, or nowhere. They can change it later in Preferences. The default for listeners who haven't picked is `video_mixes.default` in config.json.
- Guides on the website: using Sonomill with a library you already have, backing up Navidrome, daily mixes, genre tags, synced
  lyrics and Navidrome for a family.
- Listeners can add playlists from a file: Spotify's own data download (all the playlists you made and your Liked Songs at once)
  or a CSV with title and artist columns. The browser reads the file and sends only the song names. A newer file updates the
  playlists with the same names. Admins can switch it off under Settings, "Listeners can add playlists from a file".

### Changed

- Only one screen is called Access now: Settings > Access and devices is renamed About this dashboard (old links still work), and Logins that may never sign in here moved from Settings > Connections to Listeners > Access, next to the other sign-in settings. It still asks before saving and still alerts the owner when changed from elsewhere.
- Library > Talk now lists every song on the server, including songs only other listeners hold (marked "in a listener's library"), and they can be corrected there too. Listeners see a line on their You page saying the server's admins can see their song titles. The old count-only view is a switch under Listeners > Access: "Hide listeners' song titles from admins" (off by default).
- The Ask box follows Settings > AI models: put a hosted service first in the Ask box row and it answers, with this PC's model as the fallback inside the same time limit. A refused or used-up key stops that service until tomorrow with one alert. With this PC first, nothing changes.
- The playlist box follows Settings > AI models: put a hosted service (for example Gemini) first in the Playlist box row and the box asks it, with the box's own models as the fallback. A refused or used-up key stops that service until tomorrow with one alert, and the next one answers the same request. Without a cloud service in the box's row, nothing changes.
- Listeners > People: "Show listen token" is now "Count their YouTube plays", and it says when a listener's browser can't
  reach your server yet.
- Cover checks follow Settings > AI models: put a hosted vision model (for example Gemini) in the Cover checks row and it judges the flagged AI covers, with this PC's vision model as the fallback. Its verdict is still checked against the CPU check, a refused or used-up key stops it until tomorrow with one alert, and covers left over wait for the next run. Without a cloud service in the row, nothing changes.
- Library > Health is now called File check, so it isn't confused with System > Health.
- Listener page: Find says that you can get albums there, in its title, its search box and the button at the top, when album requests are on.
- Genre tagging follows its order in Settings > AI models: it asks the first service, and when a hosted key is refused, used up or rate limited it stops that service until midnight UTC, sends one alert, and the next service (usually this PC) tags the same song, so the night doesn't fail. With nothing changed in the list it uses this PC's model exactly as before.
- Settings > AI models: a hosted AI service's address, model and key are entered together, and Save tests them. Services and
  keys says when the key has no address yet, with a link to add it.
- First sign-in and You > Taste sources: ListenBrainz comes first, and Last.fm is offered only where the server can read it
  (Last.fm wants a paid Pro subscription on the server's key since December 2026).
- Listener page, light mode: the white wash over your wallpaper is now only as strong as the picture needs, so a bright picture keeps its colours (a dark one still gets enough to keep the text readable), and the page titles have a tight halo instead of a wide pale glow. "Remove your picture" and "Remove the phone picture" now line up under their boxes.
- Playlist names follow Settings > AI models: put a hosted service or FreeLLMAPI in the Playlist names row and it names your mixes, with this PC's model (when already loaded) as the fallback. A refused or used-up key stops that service until tomorrow with one alert. Other listeners' mixes are still named only on this PC, and the row now says exactly what is sent (top artists, genres, tempo range and why, never song titles).
- Radio, Brain playlists, Recommendations and activity tags now say when they have no sound data of your songs to work with,
  which is the case on a new install. Daily mixes don't need it. "More like this" and Taste sources on the listener page say
  that they can't steer the mixes yet on such a server.
- Discovery on the listener page: songs you said "Not for me" to are now listed on the card, each with Take back, until the weekly check, whose day it names. Before, Undo was there for a few seconds only.
- Pressing Keep, Not for me or Undo on a Discovery pick no longer closes the "Show all" list or moves the page.
- Your own playlists are all treated the same now. The sync reads every one you add, takes new songs from each in turn, and shows each as its own playlist under its own name, so none has to be the "main" one. If one can't be read, it keeps its songs and the others carry on. An install that already shows a first playlist keeps that name. (The original Windows server's own scheduled tasks still read its first two playlists the old way.)
- Health > old script copies: a copy that differs from Sonomill's own script in one to three lines, like a model name, is
  mentioned as your own change and no longer warned about. A copy that misses an update still is.
- The listener page's Dusk, Fern and Night city wallpapers are new drawings in the same colours, made to sit beside Orbit and Groove: the sun going down in steps over a lined sea, a great fern frond against the light, and a city's streets and river from a plane at night. If you had picked one of them, you get its new version.
- ReplayGain now evens out the loudness of FLAC, Ogg, Opus and M4A songs too, not only MP3s. A silent or unreadable song Sonomill can't download again is noted once and left alone.
- Settings uses the width of a wide screen: short sections sit side by side, controls line up on the right of their words, and pages such as Schedule and Services & keys need much less scrolling. Phones keep one column.
- Settings > Schedule: the times no longer get cut off.
- Weekly discovery finds similar artists through Deezer's public catalogue, with no key and no account, so every install has it. Since 1 December 2026 Last.fm only answers a key whose owner pays for Last.fm Pro; with such a key it is still asked about artists Deezer doesn't know. `similar_artists` under `discovery` in config.json switches it off.
- Settings > Services & keys says plainly when Last.fm refuses a key for lacking Pro, and the setup guides no longer call a Last.fm key free. Sending plays to Last.fm from Navidrome is not affected.
- Songs now have one key across Sonomill for every audio format (songkey.py, roadmap 48a). Every MP3 keeps the key it
  had, so no plays, likes or mixes move. A FLAC, Ogg, Opus or M4A file named by a YouTube, SoundCloud or Bandcamp id
  uses that id, and any other file is known by its place in the library, so two "01 Intro.flac" files in different
  album folders are two songs.
- Dashboard: "Slowed and sped-up versions" moved from Library > Activity tags to Library > Tagging, because Sonomill makes
  these tags itself and nobody seeds them. Its switch saves at once, and the rest sits under Options.
- Settings > Updates: on a server switched from Beta back to Stable, the page now says it stays on its Beta until the
  matching release (for example 0.3.1 after 0.3.1-beta.4) comes out, then updates as usual.
- The genre, activity and tempo tag jobs now read and write tags through one module that knows MP3, FLAC, Ogg, Opus
  and M4A (roadmap 48b). MP3s are tagged exactly as before; the jobs still only list MP3 files until 48a.
- The genre tagger, activity tags and tempo tags now tag FLAC, Ogg, Opus and M4A songs too, not only MP3s. Songs Sonomill didn't add still follow the Library > Tagging switch.
- The artist, album and genre-lookup tag writers now follow the Library > Tagging switch too: while it's off, songs Sonomill didn't add are left alone and the plan lists them as skipped.
- The Genre, Artist and Album tag writers (genre-tagger, genre-api-apply, gym-classify, artist-evidence, artist-new, artist-tagger, albums-apply, tagclean) moved into `sonomill/tags/`. The nightly jobs, task-wrapper.ps1 and `python genre-tagger.py` run as before.
- Updates: Install now starts the update at once on Windows instead of at the updater's next 15-minute run, and
  Settings > Updates shows "queued, starts by" a time and then "Installing" until it finishes, checking again by itself
  while the dashboard restarts. The update popup stays away while an install is on its way.
- Song vectors (used by similar songs and the mixes) now cover FLAC, Ogg, Opus and M4A songs and the rest of your library, not only Sonomill's own MP3s. Sonomill's own songs are done first.
- Cleanup: Sonomill's code moved from loose scripts into the `sonomill/` package. The old script names keep working in your
  schedule and with `sonomill script`.
- Installing with Docker now starts from two files you download from the newest release, with the ready-made image: no git
  and no build. Building the image yourself is still there for ARM machines and for changing the code. INSTALL.md,
  docs/UPDATING.md and the website show the new steps, and how to update and go back.
- System > Machines: Restart Sonomill and Stop Sonomill are the first thing on the page, on a phone too.
- System > Machines: a server without a Worker shows one line about it, with a link to set one up. Before, it showed two
  cards, and one of them said the laptop was switched off.
- Listener page, You: your playlists come first, then Preferences, Appearance, counting YouTube plays, Taste sources and
  Password. Before, the wallpaper pickers filled the first screens on a phone and your playlists came after them.
- Listener page, You: "Redo my starting picks" and "Reset my starting taste" are now "Pick again" and "Clear them" on a
  card of their own, away from Sign out. Clearing them asks first.

### Removed

- The old cover review is gone: the /review page, the Review and apply card on Library > Covers, and the tools behind them
  (covers-apply.py, covers_checker.py, covers_checker_score.py, covers_precheck.py). Review and write covers in Library >
  Cover review. Files the old page left in the covers folder (its decisions, approved lists, thumbnail cache, backups and
  logs) are not touched.
- The Project page and its Lab tab are gone from the admin dashboard. They held the original server's own experiments and showed nothing on a new install. Old Project and Lab links open Home, and a dashboard panel that names no page is listed in Settings > Data sources.
- Cleanup: 45 old script files are gone from the app folder. Each was a few lines that passed on to the real code in `sonomill/`, and nothing in Sonomill started them any more. Their names still work in your schedule and with `sonomill script`, for example `sonomill script set-nd-login.py`. If a script or Windows task of your own runs one of them by its path, use `python -m` with the new name instead, from the app folder (`python -m sonomill.accounts.set_login`). [sonomill/moved.py](sonomill/moved.py) lists every old name with its new one.
- The guides and messages name commands that work without those files.

### Fixed

- Library > Recognise keeps working in 2027: from 1 January AcoustID answers only when your own user key is sent next to the application key. Settings > Services & keys has a new "AcoustID user key" row (free, one page to copy it from), the Recognise page says when it's missing, and a refused key now stops a scan at once with AcoustID's reason.
- Adding someone on a new install: multi-user can be switched on without Tailscale, the welcome steps now open for a listener added with Add someone, and a listener the admin added reads that multi-user is off instead of "isn't set up as a Sonomill listener".
- Messages that named set-nd-login.ps1, which isn't part of Sonomill, now say python set-nd-login.py --service. INSTALL.md says the service login is needed before adding listeners, and the "default for new users" refusal says it is Navidrome's own default and where to switch it off.
- Listeners > People no longer says "No Navidrome account" for up to five minutes after an account is linked or made.
- Settings > Lyrics now names each song with AI lyrics by its title and artist (it showed only the file name, which for Sonomill's own songs is a YouTube id), and has a Show lyrics button to read them before you keep or remove them.
- AI models: a hosted service that says "too many requests" for the minute gets a short break and is used again after it.
  It used to be stopped for the rest of the day, and only a used-up daily allowance does that now. While it rests, the
  next service in the order answers; when there is no other, genre tagging and cover checks wait for it.
- Ask box: when the model doesn't answer, the note says why in plain words instead of an error's code name.
- Alerts now record whether each message actually reached ntfy, the webhook or the check-in address. Settings > Alerts shows when the last one went through or that it failed (and why), Health warns while the last send has failed, and Get started reopens its Phone alerts step until a message gets through again. Before, the dashboard only knew that an address was set.
- Settings > Alerts: the level menus are as wide as their longest choice, so "Usual (warnings and problems)" no longer gets cut off.
- "All my music" now includes a song you kept from Discovery when the only playlist it is in is your Gym playlist. It was left out because the list only looked for Gym songs in the main music folder.
- Automations: a rule for a genre now also works for YouTube songs, which arrive as "Music" and get their real genre that
  night. It looks at a new song again for three days, and takes each song once. (roadmap 41f)
- The Navidrome plugin page's Connect now saves a working address for the listen receiver. It used to add the receiver's port twice (http://[100.64.0.19:8766]:8766), so the plugin's plays and similar-song asks would not have reached Sonomill.
- Listening: a song playing in the browser (Web Scrobbler) now shows under Now playing and Recently listened as soon
  as it starts, instead of only once the listen is sent about halfway through.
- Covers the Worker laptop painted now reach Library > Cover review. The server's older cover runner saves its finished covers in the covers folder's `out` folder, but Cover review only read `ai-out`, so they stayed "waiting". Opening Cover review (and each night's cover job) now brings any such cover for a song still waiting in the queue into review, copied to `ai-out` with the original left in place. A song queued again with Redo still gets a new picture, and a cover already decided is left alone. `python -m sonomill.covers.ai adopt` does the same by hand (roadmap 62).
- AI covers work without a graphics card. Sonomill gave up on a cover after 15 minutes, which a processor often needs longer than; a ComfyUI that runs on the processor now gets up to 3 hours a cover. A cover that takes too long is also stopped in ComfyUI, so it no longer holds up the next one. The hardware table says that a card is optional.
- Listener page: lists named "Daily - ..." now show under Daily mixes, with "More like this" and "Less like this",
  instead of under your other playlists, and they no longer appear in "Add to".
- Discovery: a trial song whose file was cleaned up is now marked as kept when your library has the same song from another video. It was marked "isn't in your library" and blocked for a year. A preview of the weekly check now says the same as the real one.
- Listener page: a Discovery pick you play there counts as a listen, once you heard half of it or 4 minutes. Navidrome was never told, so the weekly check could drop a song that you had only played on this page.
- Discovery: a song's trial now ends on every install. The weekly check only wrote a report unless a file from the first
  server's setup was there, so picks stayed on trial for good, 20 more each week, and Keep and Not for me did nothing. Now
  a pick you keep, star or play on several days joins your library after its trial (14 days). One you turned down, or
  hardly played, moves out of the library to the `trial-removed` folder in your music folder, where you can still get it
  back. The first check after this update can move several at once, so press Keep on the ones you want first.
- An empty file `digest/discovery/judge-report-only.flag` in Sonomill's home folder makes the check only report again.
- Discovery's weekly check counts songs you replay on YouTube (with Web Scrobbler) while they are on trial. It only knew Navidrome's plays, so such a song counted as never played, was removed, and wasn't picked again for a year.
- Library > File check shows when the library was last scanned as a date and time, not a long number.
- A new install can read a public playlist without Firefox. When yt-dlp can't read the browser's cookies (no Firefox profile, or one it can't open), the read and the download try once more without cookies, and Get started's First sync step says so, with where to set cookies for private playlists.
- Get started's First sync step now says why the last sync stopped, instead of only "No songs downloaded yet".
- Library > Following: when MusicBrainz is too busy to answer, Find says so and offers Try again, instead of claiming the
  artist doesn't exist. Find also looks at the other names an artist goes by, and at close spellings.
- System > Health on a new install: Docker that is installed but closed is no longer a warning when nothing here runs in it. Once
  Sonomill has seen a container on this server, it warns as before.
- The dashboard no longer reports itself as down when it runs on another port (`DASH_PORT`).
- AI services: when a hosted service asks for a short break and refuses once more after it, genre tagging and the cover checks now wait a second time instead of giving the service up for that run.
- AI services: a used-up free allowance now reads as "today's allowance is used up", with the service's own number when it gives one, not as "too many requests". Google's is asked again when its own day starts (midnight Pacific time) instead of staying stopped for most of the next day.
- Settings > AI models: a Test that gets an answer now ends a "Stopped for today", for example after you entered a new key.
- Hosted AI (Gemini and others): the playlist box, the Ask box and the cover checks work again. They sent a setting Google
  refuses, and the second try let the model think until it had no room left to answer.
- Hosted AI: when a hosted service is busy, the next service in your order answers that request, and the busy one is
  asked again for the next. A cover that got no answer from any of them is checked on the next run instead of being
  marked unsure.
- Settings > AI models: Test now also asks the model a very short question, so a model the service lists but no longer
  answers with is found there. The suggested model is `gemini-3.5-flash-lite`: Google closed the 2.5 models to accounts
  that never used them.
- Library > File check: the question before "Try the genre again" was titled "Put them back?"; each fix's question now has its own title and button.
- Songs you play in the browser (Web Scrobbler) now show on your Home page too: as Playing now while they play, and as the last song you played when they're newer than your last album in Navidrome. Before, only the admin dashboard showed them.
- The listener page's Home opens without waiting for Sonomill to copy Navidrome's database: it reads the copy it has and makes a fresh one in the background. On Windows this could add up to 10 seconds to every load when another program held the old copy open. Home now also tells the browser how long each card took (Server-Timing in the Network tab), and a load over 2 seconds is written to the listener page's log with each card's time.
- The listener page's Home opens at once, whatever is slow. Counting your downloaded songs no longer asks the disk about each
  song, and a card that waits for Navidrome shows its last copy (or a placeholder) and fills in by itself.
- On the Tailscale address, a direct path that doesn't answer no longer adds 2 seconds to every load.
- Home on the listener page asks Navidrome for your mixes and what's playing at the same time as it reads the other cards, not one after the other. When Navidrome is down or slow, Home waits once instead of twice.
- Library > Recognise: a match that disagrees with what the file already says (another title, another artist) or that
  AcoustID also knows under another title is marked "Listen first", with the reason, and Tick all leaves it out. A song called
  "505" was offered as "Red Right Hand" as if that were sure.
- Library: the ReplayGain and genre verdict numbers count only songs that are in your library, so they no longer go over 100%.
- Home: with no listening streak it said "0 days since your last listen"; the number is the streak, and it says so now.
- Windows servers that still use sync.ps1: "Last read" on the main and Gym playlists moves on with every read, not only when
  a song downloads.
- The pipx install guide now works from a clean Windows: it installs Git, says when to open a new PowerShell, shows how to run Navidrome without Docker and with which folders, and hands over to Get started. The README, the website and what `sonomill setup` prints say the same.
- **Docker:** Navidrome asks Sonomill for Instant Mix songs first. It was never told to, and nothing said so. Sonomill's picks need sound data, which a new install can't make yet, so there Navidrome's other sources still answer. After the update, run `docker compose up -d --no-deps navidrome` once in the folder that holds `docker-compose.yml`; a restart isn't enough.
- Settings > Navidrome plugin says whether Navidrome really asks Sonomill for Instant Mix, and when it last did.
- Video mixes: a long mix that only a listener has in their library is now found too. It stays out of their Daily mixes unless they
  want it there, shows in their "YouTube mixes" list, and its chapters count toward the songs in it. Before, only the owner's
  library was checked. (roadmap 48i)
- Listeners get their own library when Navidrome runs without Docker. Sonomill used to ask Navidrome for a library at /listeners/<id>, a folder that only exists inside the Docker setup, so Add someone and Set up their library failed (HTTP 400) and the new listener saw no music. Sonomill now reads how your Navidrome names its libraries; config.json "navidrome_paths" can set them by hand.
- Library > Following: Find says at once that it is asking MusicBrainz, and says so when MusicBrainz is busy. It also waits
  less between tries and shows the answer as soon as it arrives.
- File check says when its last scan is from an older Sonomill, so you know that Scan now adds the better copy of a song you have twice.
- Connect Navidrome says before you press that it replaces an older Sonomill plugin as well as saving the address.
- A Worker's language model through LM Studio's LM Link works whatever the Worker computer is called. Sonomill looked for one
  fixed name, so it only worked on the original server. With more than one linked computer, set `lm_link_device` in config.json.
- Two notes on System (server power, brain slate) name this install's own folder and command.
- Find a cover (Library > File check) and the source downloads' MusicBrainz check now match songs with a featured artist in the title, such as "Wish feat. Trippie Redd" by Diplo: the featured part is left out of the search and the title compare, since MusicBrainz keeps it in the artist credit. Title, artist, length and score must still all agree.
- Long mixes in formats other than MP3 (FLAC, M4A, Opus) are now kept out of single-song lists too, as MP3 mixes already were.
- Mixes: the Discovery card is as wide as Your mixes above it, instead of half the page with an empty space beside it.
- Dashboard: no sideways scrollbar under the side menu when its list is long.
- Nightly digest: the lyrics steps share the time left in the night, so the Library Digest finishes inside its 60-minute task limit instead of being stopped. Lyrics matching now saves as it goes and stops at a budget, so a stopped run no longer loses its work, and it runs before lyrics writing. Lyrics writing takes a `--cap` from the nightly run. The slowed and sped-up tags script no longer prints an escape warning into the log.
- New installs: the nightly job no longer fails every night once somebody has played a song. The listening digest is made
  without the sound part, and the lists that need sound data wait.
- The listening reports and the playlist names no longer say or assume Trinidad time on everybody's server. They use the time
  zone in Settings > Server.
- Listener page, Home: a playlist's status ("Not read yet. The main playlist sync reads it every 8 minutes.") no longer runs off
  its card on a phone. It sits under the playlist's name and wraps.
- Dashboard: notes with a bold word or a link in them read as one sentence again, where a phone showed them as narrow
  columns.
- Dashboard: a card further down the page no longer says "The server is slow to answer" for the time before you scrolled to it.
- Listeners > Add someone lists the settings of the app your welcome message is written for (`players.onboarding_player` in
  config.json), where it always said AmpSonic. Settings > Connections and Listeners > Access name the ports this install
  really uses, and the fast song path's steps no longer assume one brand of router.
- Welcome steps: the last step mentions the Starter Mix only when one was made, Search for songs opens Find, and going back from Artists keeps the genres you picked.
- Suggested artists on a small server leave out YouTube's automatic "Topic" channels, channels named after a genre, and near duplicates.
- Get started: "This is me" says the account comes from Navidrome, Backups has a Back up now button, and "I've kept the password" shows only once a backup password exists.
- Home no longer shows the setup card again after "Don't show this again": an action's result can't be replaced by a refresh that started before it.
- Windows: the Sonomill Backup and Morning Check tasks keep working after Sonomill's own upkeep scripts moved into
  sonomill/ops/. backup.py, morning-check.py, runlog.py and health_alerts.py stay in the app folder as a few lines that
  run the new modules, until the tasks are registered again from contrib/windows/.
- pipx and Docker installs: adding a listener, approving a password reset and adding a playlist on My music work again.
  Since the betas of 22 December these stopped with an error there, because the code looked for a moved file in the wrong
  folder. Installs run from a git checkout were not affected.
- pipx and Docker installs: Settings > Get started opens. It said "no such panel", because the file for this page was left out of the package.
- pipx and Docker installs: an installed Beta now says which Beta it is. It called itself 0.3.0 and offered the update it already had.
- A playlist that can't be read now says why on its card, for example that it's still private on YouTube, instead of
  "Waiting for the first read" for good.
- Skips reported by the Sonomill Bridge plugin with their exact stop point now reach your taste profile. They were being dropped when the file was read.
- Admin dashboard: small grey text such as "updated 4 s ago" is dark enough to read in light mode. Error text on the listener page and in Services & keys is lighter in dark mode.
- Listeners > People on a phone: a source's name and its last read stay on one line of text instead of being squeezed into narrow columns. The settings list and the brain playlists table had the same problem.
- The listen receiver now reads a request's body before it turns the request down, so Web Scrobbler and the player plugin get the "invalid token" or "not found" reply on Windows instead of a dropped connection.
- Library > Recognise: Scan now works again while only the AcoustID user key is missing. AcoustID asks for that key from 1 January 2027; until then a scan runs without it.
- Settings > Covers > Redo now repaints songs that already had an AI cover. Before, their earlier "done" state kept them out of the AI queue, so the Worker painted nothing after a redo.
- Rename preview: a layout other than the default is now used (it was ignored before).
- Library > Tidy names: a renamed song stays in playlist files (.m3u, .m3u8) in your library. Navidrome used to drop it
  from them.
- ReplayGain's nightly pass stopped with "'str' object has no attribute 'exists'" since the audio jobs moved into sonomill/audio. It now finds the repair step again, so measuring, repairing and writing loudness tags run as before.
- Password reset: a listener's waiting "Forgot password?" request now also shows as a dashboard alert (the bell, Health and the search), linked to Listeners > People, even when no phone alerts are set up.
- `sonomill setup` now says to install and start Navidrome, and where to get it, before it says to open it.
- pipx shows the Beta you have (0.3.1b54 for beta 54) and names the change after `pipx upgrade sonomill`. It used to say 0.3.0 and "unchanged" for every Beta; the upgrade itself did work.
- `sonomill run` says when Sonomill is running and which page to open, or why the dashboard could not start. It used to print its list of jobs and then nothing.
- When YouTube asks to "confirm you're not a bot", no song is given up on any more. The run stops, Sonomill waits longer between tries (30 minutes, then up to 6 hours), and Get started, Listeners and Health say what is going on. Songs given up on before get one more try.
- Get started shows songs that are downloading and songs that couldn't be downloaded, with the reason. It used to say only "No songs downloaded yet".
- Get started offers "I got the test" for phone alerts only after a test was sent, and can send that test itself.
- Listeners shows the right time for the last login on computers where Navidrome keeps times in the local time zone.
- A new install no longer looks for Firefox's cookies. YouTube cookies are off until you set them in Services & keys, and Discovery and the genre tagger now use that setting too.
- Get started counts "First sync" as done only once the sync brought a song. A file copied in by hand used to be enough.
- The listener page counts new songs within a minute on a small library, says how old the count is, and no longer shows a song that was paused long ago as "Playing now".
- Stopping Sonomill while a job runs is no longer shown as a failed job, and a job that did fail shows once on Health, in plain words.
- Health no longer says "Data at risk" about Navidrome's database when Sonomill's own backup holds it. That backup now copies today's database when Navidrome's own nightly copies have stopped, not the last copy Navidrome made.
- Windows: when another program holds a settings or state file for a moment (a sync app, a virus scan), Sonomill waits and
  saves again instead of failing. This is now the same for every file it keeps.
- Discovery: a weekly check that stopped after moving a song, but before recording it, is put right by the next check. The
  song no longer stays "on trial" with its file gone.
- Discovery: a trial whose file you cleaned up yourself now ends when its two weeks are over, as kept when your library has
  the song in another folder and as removed when it doesn't. It used to stay on trial for good.
- Playlist sync: a Discovery song you added to your playlist is recorded once, instead of again on every sync.
- Get started: add your first playlist right on the page instead of on Listeners > People, so adding it no longer takes you out of the steps. Screens opened from Get started show a Back to Get started button.
- Any of your playlists now completes the playlist step. Your first playlist is synced by the regular sync whichever button added it, and further playlists download on a single-listener server too (they used to wait until multi-user was switched on).
- First sync's Start it now shows once a playlist is saved, and saving a link for a playlist that has none no longer asks to replace it.
- Get started: an admin who brings their own music library can now finish setup. When the music folder already holds
  songs Sonomill didn't add, "Your first playlist" is optional and can be skipped, and the guide opens by itself on such
  a fresh install instead of staying closed.
- The listener page no longer calls a right password wrong. Signing in with the account Sonomill's own jobs use, or a blocked one, now says that this account can't sign in here. When Navidrome's own limit on sign-ins is reached, the page says to wait half a minute, not that the music server is down.
- Listeners > Sources shows how many songs your main playlist and Gym list hold and when the main sync last read them, instead of only saying who reads them.
- A better copy put in place on Library > File check, a song renamed by Tidy names, and the Undo of either now reach listeners' own libraries and shared collections right away. Listeners kept the old file until the next library sync, up to 8 minutes later, and a song whose name changed stayed in their library under both names.
- `--help` on artist-evidence.py, artist-new.py and tagclean.py prints what the script does. Before, the first two ignored it and did their work, and the tests ran them that way.
- Taste sources: songs in your library are now recognised by their own artist and title. Songs downloaded from YouTube were
  compared by their video title, so many of the songs you play on ListenBrainz, Last.fm or Spotify didn't count.
- Taste sources: on a phone, the text beside a connect or upload box keeps its width instead of shrinking to a few letters
  a line. The page counts different songs instead of plays, and says for every source when it is read again.
- You > Taste sources says when Last.fm, ListenBrainz and MyAnimeList were last read. A source that was never read, or whose weekly read hasn't come, now says so and asks you to tell the admin; before, the page kept saying "in the next few minutes".
- A taste source that couldn't be read is tried again after 10 minutes, then after longer waits up to a day, instead of a week later. What was read before keeps counting, and the page says what went wrong in plain words (no such user, a private profile, a key the service refuses, a Last.fm key without Pro, a service that is down) and when the next try is. An empty answer from ListenBrainz is no longer an error.
- Listener page: a request that is too big, such as a very large picture, gets its answer ("Too much data") instead of a dropped
  connection.
- Signing in on the listener page no longer asks for a two-step code on accounts that don't have two-step sign-in. The page now asks for a code only when the server says the password was right and a code step follows.
- Settings > Updates finds new versions again. Sonomill read only the first million bytes of GitHub's release list, and the notes
  of 30 Betas had grown past that, so every check failed with "GitHub did not answer". Beta notes now list only what is
  new since the Beta before.
- A failed update check says what really went wrong and when it tries again, and the page no longer claims you have the newest
  version then. Beta tries again after an hour instead of six, and the updater retries inside its install window. Checks
  that fail for two days show on System > Health.
- On the Stable channel, a release is also found when more than 30 Betas came out after it.
- Settings > Updates: after an update of a plain git checkout, the page now says that the old version still runs and that Sonomill needs a restart. It said only "is installed".
- The updater looks for the listener page on the port and address you set, not only on 4541, so a page that doesn't come back after an update is noticed there too.
- The updater's own files (`update-run.json` and two more) no longer show up in `git status`.
- Listener page: your own wallpaper is shown as it is. A white wash of up to 52% used to lie over it, while the built-in ones had 0 to 21%. Now only the words straight on a wallpaper get a small backing, as strong as that picture needs, and dark mode dims every picture the same, and less than before.
- **pipx on Windows:** "Start with this PC" no longer stops after 3 days, and also works on battery. Those are Windows' defaults for a scheduled task, and Sonomill now sets its own. A task from an older version is repaired the next time you run `sonomill upgrade` or `sonomill run`; if Windows refuses, Settings > Startup and Get started say what to do.
- "Start with this PC" on Windows runs without a console window. Closing that window used to stop Sonomill. If Sonomill ever stops with an error, it now starts again by itself.
- Listener page, light mode: headings that sit straight on a dark wallpaper, like "Made for you" and "Mixes", are easy to read now. They turn white, and the picture keeps its own colours instead of getting a grey wash. On a bright picture they stay dark. It works for the built-in wallpapers and your own picture, and a phone goes by the part of the picture it shows.
- Dark mode: a bright wallpaper is dimmed a little more, so the light headings on it read too.
- Small grey text on the cards is darker when a wallpaper is on.
- With the laptop off, the dashboard log no longer gets the same "could not unload" line twice a minute, and Sonomill stops trying after 7 days without an answer.
- Settings > Worker > Pair a Worker now shows the install command with this server's address filled in, instead of `<this server>:4540`, so it can be pasted as it is.
- A Worker can now pair through the Sonomill page's own address (such as `https://your-pc.your-tailnet.ts.net/sonomill`), so pairing works when the dashboard only listens on the server PC. When the installer can't reach the server, it says so and what to check, instead of "The operation has timed out".
- The Worker window (Start menu, Sonomill Worker) on a Worker paired with the page address now asks that same address, and its Open Settings button opens the Admin tab there.
- Pairing a Worker with a bare server address such as `your-pc.your-tailnet.ts.net:4540` no longer just times out when the dashboard listens on the server PC only: the installer tries the Sonomill page's https address (`https://<host>/sonomill`) next, keeps it for the Worker window, and stops at once when Sonomill itself answers (a wrong or used code).
- Reinstalling the Worker on a computer that already runs one no longer stops at "TCP port 8189 is unavailable": the installer finds what holds the port, stops it when it is an older Sonomill Worker (from any folder), and otherwise names the program and its process number.
- After pairing a Worker, the server's Worker check still went to the address in `covers-gate.json` from before pairing, so it said "laptop agent not reachable (URLError)" while the Worker ran fine, and Settings > Worker kept showing the old Worker's version. The check now uses the paired address (`config.json` `laptop_ip` and `laptop_agent_port`, the one the Worker controls already use), read again on every check, so a new pairing counts without a restart.
- Settings > Worker said the Worker runs "Sonomill 0.3.0" on a Beta server even when its files were the server's own. When the files match, it now shows the server's version (such as 0.3.1-beta.13); a Worker installed from a download only knows the last release's number, because a Beta is just a tag.
- pipx and Docker installs come with the two helpers yt-dlp needs for YouTube (its scripts and deno, which runs them; about 100 MB). Without them it found fewer formats and could fail on playlists read with a login. `sonomill doctor` lists deno.

### Security

- Services and keys: when an admin changes or removes the phone alert topic, the alert webhook or the heartbeat address
  from anywhere but the server PC, the phone that was getting alerts gets one last alert saying who changed it. The
  value itself is never in the alert.
- Settings > Connections: changing who can open the Admin tab, the logins that may never sign in, or the trusted proxies
  from anywhere but the server PC now sends the owner the same phone alert as changing them in Server config does.
- The owner now gets a phone alert when someone switches off backups, keeps fewer backups, switches off the storage
  guard, or turns on "Write tags into songs Sonomill didn't add", from anywhere but the server PC. Turning things back on
  sends nothing.
- Taste sources: matching a listener's Last.fm, YouTube or MyAnimeList songs against the library no longer slows down on
  names made of thousands of spaces or brackets (code scanning alert 82). Normal names match exactly as before.

## [0.3.0] - 2026-12-15

Before you update: if you run Sonomill from a git checkout and `git pull` stops on `password-resets.json` or
`update-check.json`, follow "If git stops on `password-resets.json` or `update-check.json`" in
[docs/UPDATING.md](docs/UPDATING.md). `python updater.py` handles it by itself.

### Added

- Look: "Keep my look on my account" keeps a listener's theme, wallpaper and own pictures on the server, so they
  follow the account to another browser or phone. It is off until the listener switches it on. You can also pick a
  different picture for your phone, and the wallpaper's colours now tint the glass edges, the focus ring and the
  cards. Pictures are re-encoded with no location or camera details, and each account gets 4 MB (Admin tab, Listeners > Requests > My music).
- Worker: a small **Sonomill Worker** window in the Start menu of the Worker computer shows whether the server may send
  it jobs, pauses it for an hour or until you resume, and opens Settings > Worker. Re-run the installer with `-Server`
  to get it.
- Settings > Storage and backups: see where music, Sonomill's data and the backups live with the free space left, set
  the free space at which the storage guard warns, holds jobs and lets them run again, and choose what goes into the
  nightly backup and how many daily, weekly and monthly backups are kept. Every change asks first.
- Settings > Worker: "Free its memory" sets how many unused minutes pass before the Worker unloads Sonomill's
  ComfyUI and LM Studio models (15 by default, 0 for only when it pauses), without editing config.json.
- Listener page: "More like this" and "Less like this" on the mixes Sonomill makes for you. Your next mixes lean
  that way for a few weeks, then your listening takes over again. Tap the same button again to take it back.
- Listener page: tap a mix to see its songs, add any of them to your own playlists, or keep a copy of the whole mix
  as a playlist of your own that Sonomill's next run won't replace. Where Navidrome shares the page's address, an
  "Open in Navidrome" button opens the mix there.
- Settings > AI models: a light preset for computers with 8 GB of RAM or few cores. It uses one small model (Qwen3.5
  2B) for genre tagging, the playlist box and the Ask box, and turns cover AI off. The page reads your memory, cores
  and graphics card and suggests a preset; playlist answers are weaker on the light models, and switching back to
  Standard restores what you had. `python model_presets.py` does the same from a terminal.
- Settings > Connections: choose how people reach your server (this computer, home network, Tailscale, Tailscale
  Funnel or your own domain), follow that route's steps, and edit the public address, the Admin tab's reach and
  sign-in limits without editing files. "Check my connection" says whether your internet provider uses CGNAT, and
  "Test public address" checks that your link answers. The fast song path can now be switched off and pointed at your
  own host name and Caddy folder.
- Settings > Alerts: pick which problems reach your phone, one check at a time (warnings and problems, problems
  only, or off), how often a lasting problem is repeated, and a "Send a test" button. The page also walks you
  through setting up the free ntfy app. The "drive nearly full" message follows its own row there.
- Pair a Worker with a code: Settings > Worker shows a one-time code, and `worker/install.ps1 -Server <dashboard
  address>` asks for it, sets up the token, this computer's address and port, the firewall rule for the server only (when
  run as administrator) and ComfyUI when it is in its usual folder. Copying the token file by hand still works.
- Settings > Schedule: switch each timed job on or off and choose how often it runs (every few minutes or hours, daily,
  or on chosen days) and at what time, with its next run and usual time shown. Saves to `schedule.json` after a
  confirm; heavy jobs such as the nightly digest, AI covers and the backup can't be set within 20 minutes of each other.
- "Forgot password?" on the listener sign-in page. The listener asks for a reset, an admin gets an alert and approves
  it with one tap on Listeners > People, and the listener picks a new password on the same browser, within 24 hours.
  Nobody has to pass a password around. If they're signed in somewhere else, that device asks "Did you ask to reset
  your password?", and No cancels the request. Requests expire after 7 days. Admin accounts can't be reset this way.
  The `listener_dashboard.password_reset` setting turns it off.
- Songs found under "On this server" on the Find page (and in genre lists) have an "Add to" button: put the song in
  your liked songs, one of your own playlists, or a new playlist. It uses your own music server login. Lists Sonomill
  makes for you (Daily mixes, Discovery and the like) aren't offered, because their next run would replace them.

- Updates install from the dashboard: Admin > Settings > Updates has Install, and can install updates by themselves in a
  maintenance window you pick (patch updates on Stable, minor ones too if you allow them, test versions on Beta). A
  separate updater does the work every 15 minutes: it backs up first, checks that the dashboard and listener page come
  back, goes back to the old version by itself if they don't, and messages you either way. Set it up once with
  `contrib/windows/Register-UpdaterTask.ps1` (Windows) or a cron line ([docs/UPDATING.md](docs/UPDATING.md)).
- Sonomill now tells you when a newer version is out: once a week it checks GitHub's release list, then shows a row on
  System > Health, a one-time popup in the dashboard and, if you set up ntfy or an alert webhook, one message per
  version. The new Admin > Settings > Updates page shows your version, checks on demand, switches the check off and picks
  the Stable or Beta channel (Beta also lists test versions, for beta testers).
- Slowed, Sped Up and Nightcore songs now also get a measured tier in the Genre field, such as "Slowed (Heavy)",
  from how much they are really slowed or sped up, not from what the uploader wrote. Songs not measured yet keep only
  "Slowed". An Admin checkbox turns it off.
- Many more slowed and sped-up songs get a measured tier: when the original isn't in your library, the weekly job
  measures the song against the original's 30-second preview clip from Deezer or iTunes, then deletes the clip.
- Each slowed, sped-up or nightcore song is now linked to its original when the original is in your library. Daily
  mixes, Radio and recommendations hold one version of a song instead of stacking the original and its slowed
  copies, and starring a slowed version also counts as liking the original. `python songid.py --links` lists
  the links.
- Slowed, sped-up and nightcore copies uploaded by a channel that only posts such versions (a "slowed + reverb"
  channel, say) now link to their original too, when exactly one original in your library has the same title.
- A new "Get started" panel checks the first-run steps an admin needs (link your account, music folder, first playlist, first sync) and the recommended ones (backups on another disk, alerts, contact email, phone). For now it shows on the Workbench; its own page comes next.
- The dashboard can now do the two first-run steps that needed a terminal: link the Navidrome admin who is signed in to Owner and save the login Sonomill's own jobs use (what `set-nd-login.py` does), and start the first library sync right away instead of waiting up to 8 minutes. The Get started page will use both; an admin who links their login no longer has to sign out and back in to become a listener.
- Settings > Get started: the admin's first-run guide. It checks the four needed steps (your account, the music folder, your first playlist, the first sync) and four recommended ones (backups, phone alerts, MusicBrainz contact, your phone), signs your account in and starts the first sync right there, and opens the screen for everything else. It opens by itself on a new install, a card on Home shows what's left until setup is done, and the update popup waits while the guide is open.
- Home and System > Health say which checks are expected to stay red on a new install until the first sync and the first night's backup.

### Changed

- Daily mixes: the songs Sonomill rates best for you now keep the same mix of genres you play over time, instead of
  one genre you played a lot lately taking the whole top of the list. Nothing is dropped; a song may just move a little
  further down. `python brain.py --calibration-preview` shows the change on your library without saving anything, and
  `BRAIN_CALIBRATE=0` turns it off.
- For contributors: each pull request now adds its changelog line as its own file in `changelog.d/` instead of editing
  `CHANGELOG.md`, so open pull requests no longer conflict with each other when one merges. `python tools/changelog.py`
  shows the result, and the release step folds the files in.

- Backups, health alerts, the morning check and the run log moved into the sonomill package (`sonomill/ops/`), the
  first step of the package move. Their old names still work in the scheduler, in your own `schedule.json` and with
  `sonomill script backup.py ...`. Running from a copy of the repository, use `python -m sonomill.ops.backup ...`.

### Fixed

- Dashboard panels stay readable with liquid glass turned up. At the top of the slider the panels lost almost all their
  backing and blur, so text sat straight on the wallpaper; the glass still gets clearer as you raise it, but keeps
  enough tint and blur to read.
- Curated playlists are made again when your playlist limit only has room for one or two of them. Before, the nightly
  run needed three and gave up with "only 1 lists qualified"; when too few qualify, the message now says what your limit
  is and where to raise it. "Locked in" and "After dark" are no longer skipped when a song is in the sound index but no
  longer in the library.
- Updates from Settings > Updates no longer stop with "files tracked by git were edited here" after the Worker has
  loaded a model. The file that remembers loaded models (`worker-loaded.json`) is no longer part of the download.
- Windows servers that use scheduled tasks can add the nightly backup with `contrib\windows\Register-BackupTask.ps1`.
- A new Docker or pipx install no longer says it is version 0.0.0, so the dashboard stops telling a brand-new install
  that an update is out.
- `password-resets.json` (forgot-password requests) is no longer tracked by git, so a server with pending requests no longer blocks `git pull` or the updater. The updater keeps the live file through an update and a rollback; for a manual update across this change, see "If git stops on `password-resets.json`" in docs/UPDATING.md.
- `update-check.json` (the weekly update check's answer) is no longer tracked by git either, so the weekly check no longer blocks `git pull` or the updater. The updater keeps the live file through an update and a rollback.
- Windows servers that use scheduled tasks now tag Slowed, Sped Up and Nightcore songs, and your activity tags, each
  night. `run-digest.ps1` never ran these two steps, so the library kept the old AI genre guesses. Nothing is written
  until you write once by hand (`python tempo_tags.py --apply`, then `python activity_tags.py --apply`); until then
  each night only refreshes the preview in Library > Activity tags.
- Windows servers can add the weekly speed measuring that gives slowed songs their tier ("Slowed (Heavy)") with
  `contrib\windows\Register-TempoTiersTask.ps1` (Wednesdays at 4:10 AM).
- A new install's first look is calmer. The starter `users.json` no longer has a switched-off "Friend" listener, Server health's third ring shows the disk your music is on (it said "D: drive" and stayed empty off Windows), and before Navidrome has started, panels say it hasn't made its database yet instead of "SQLite backup failed ... refusing an unsafe sidecar copy". Existing `users.json` files are not touched.
- The dashboard reads what is left of a request body before it answers, so a refused request gets its 403 on Windows instead of "connection aborted" (fixes an occasional failure of the Ask box test on the Windows CI runner).
- On the listener page, a mix's songs and the "Add to" picker now close when you click or tap the dimmed space around them, as well as with Esc or Close.

### Removed

- The dashboard's Git sync card (Commit now, Pull now) and the Project > Git tab are gone. They ran the owner's
  own git scripts and were never part of Sonomill. The Sonomill Worker no longer runs git pulls, so drop
  `-GitPullScript` from any saved install command; `LAPTOP_GIT_AGENT_PORT` is no longer read.
- The dashboard's Photos page and its Immich panel. They watched the original server's own photo app and were never part
  of Sonomill. The dashboard also stops checking port 2283 every minute. To keep watching Immich in System > Health, add
  it to `health_services` in `config.json` (the example in `config.example.json` shows how).
- The classic dashboard page (`/legacy`) is gone; the dashboard at `/` does everything it did. Its links in the
  menus and in Settings are gone too, and a page that fails to load now offers Home instead.
- The Home page's To do tab and the "Your move" list on Today are gone. They showed the owner's own development
  backlog, which no other install has. Old `#/todo` links open Home.
- Project > Map and the owner's own leftovers: the project overview (`project_state.py`), the Immich restart in
  `boot-check.ps1`, the classic page's `POST /api/laptop` and `/api/brain/*` routes (the panels' own buttons do the same),
  and the Project Watch, C to E Sync and Doc Maintenance jobs in System > Jobs and the morning check.
- The MyAnimeList anime and manga imports in the nightly digest, the small taste bonus they gave anime openings and
  endings, the "Anime themes for you" brain list, and the Google Takeout fallback in Discovery. They read the original
  server's own files and were never set up on another install, so fresh installs no longer log a failed anime step
  every night. Listener settings no longer show the Anime and YouTube Takeout switches. Opt-in taste connectors may
  come back later (roadmap item 42).
- The Google Drive for Desktop upload check and the Tavily API key setting are gone. Both served only the original
  server or a finished experiment; built-in backups have their own alerts.

## [0.2.0] - 2026-12-11

Lyrics for songs that have none, Slowed, Sped Up and Nightcore tags, a fast Cover review page, listener passwords,
your own activity tags, and a round of fixes that make a brand-new Docker or Linux install start cleanly.

**Already running Sonomill:** update as usual (`git pull && docker compose up -d --build`, or
`pipx upgrade sonomill && sonomill upgrade`). No setting has to change. The new AI lyrics and lyrics timing stay off
until you switch them on. Slowed, Sped Up and Nightcore tags are written each night from song titles; preview them or
turn them off under Library > Activity tags. An install that already uses the Gym tag keeps it as it was
(see [docs/ACTIVITY-TAGS.md](docs/ACTIVITY-TAGS.md)), and an install that already has a FULL PLAYLIST V2 folder keeps
that name.

### Added
- Listener page: cards show grey placeholder bars while they load, and deleting a box playlist now shows an
  Undo button on the message for six seconds instead of asking you to tap twice.
- Lyrics for songs that have none: switch on Settings > Lyrics and each night Sonomill writes the words from the singing
  itself (Qwen3-ASR, Whisper as fallback). AI lyrics are clearly marked, never replace real lyrics, are swapped out when
  real ones turn up, and can be removed per song. Once you edit one, it counts as yours.
- Lyrics in recommendations: an optional signal that finds songs whose words are about similar things. Ships at a share
  of 0; `python lyrics-eval.py` shows whether it helps on your own listening before you raise it.
- Slowed, sped-up and nightcore uploads get a Slowed, Sped Up or Nightcore tag in the Genre field, so every player can
  show and filter them. The song title decides, every night; the AI genre tagger no longer guesses these, its old
  "Slowed + Reverb" values become "Slowed", and its guesses that the title does not back up are removed. Admins turn it on or off, rename the tags, preview the changes and put the
  old values back under Library > Activity tags. Daily mixes take a server default for these songs (mixed in, fewer,
  or none) that each listener can change on their Home page, and an optional "Daily - Slowed" mix.
- Library > Cover review: go through hundreds of AI covers fast. Each cover shows the original thumbnail next to the AI
  result, with a split slider to compare them up close. See which songs are still waiting to be painted and which
  failed, filter by kind and flag, use or skip many covers at once, and undo any decision (a written cover gets the old
  one back from the backup). Keyboard: J/K to move, A to use, X to skip, F to flag, Z to undo, ? for the rest.
- Listeners can change their own password under You > Password, with their current password. It changes their
  Navidrome login (so their music apps need the new one too) and signs them out of the listener page on other devices.
  Wrong current passwords are limited (5 per 10 minutes by default). Admins can switch it off or change the limits in
  Listeners > Requests > My music.
- "Run checks" on the Cover review page looks for visible seams and new text in AI covers, then asks your vision model
  about the flagged ones. A model's verdict only counts as a problem when the check agrees, otherwise it says "unsure".
- The README opens with a short animation of what Sonomill does, and [docs/FAQ.md](docs/FAQ.md) answers the questions
  people ask most: legality, AI help, hardware, telemetry, other tools, Raspberry Pi.
- Optional lyrics timing (`"extras": {"lyrics_align": true}`, off by default): a nightly step moves each song's synced
  lyrics to where the singing starts in your own file, using stable-ts on the CPU. Originals are kept and `--undo` restores them.
- Library > Activity tags in the Admin tab: make tags like Gym, Study or Run, point each one at a Navidrome playlist or
  about ten songs that fit, and the nightly run finds songs that sound alike and writes the tag into the Genre field.
  Each tag shows how much of the library it covers and stays under a limit (25% by default). Preview shows what would
  change before anything is written.
- `skew-report.py`: shows how much your plays, the brain, each daily mix, Radio and (with `--box`) the playlist box
  lean toward any genre compared with your library.

### Changed
- The optional Windows scheduled-task scripts (`Register-*.ps1`) and their guide moved to `contrib/windows/`, marked as
  legacy. The built-in scheduler is the supported way to run Sonomill. Developer-only scripts in `tools/` are no longer
  copied into installs.
- Your own dashboard panels can live in `local/panels/` next to the app. Git ignores that folder, the dashboard loads it
  like its own panels, and an admin on the listener page never sees them. The owner's old cover experiments, model
  bench and design lab left the public dashboard this way.
- A new install's main playlist is called "Main Playlist" instead of "FULL PLAYLIST V2". Set your own name with
  `config.json` "main_playlist"; an install that already has a FULL PLAYLIST V2 folder keeps that name.
- New YouTube downloads get proper Artist and Title tags: "Kordhell - Murder In My Mind (Official Music Video)" from a
  re-upload channel becomes Artist "Kordhell", Title "Murder In My Mind". The full video title and channel are kept in
  the file. `config.json` "clean_tags": false keeps the old raw tags; `python tagclean.py <files>` cleans older songs.
- Sign-ins on the listener page survive a restart or a container update; you are no longer signed out each time.
- On Linux and macOS the pipx home folder is `~/sonomill-home`, so it no longer collides with a `git clone` of
  Sonomill. Existing `~/sonomill` installs stay where they are, and `sonomill setup` refuses to write into a git clone.
- A fresh install's Health page no longer reports "LM Studio port 1234 closed" while every AI extra is off. It warns
  once an extra is switched on or models are named in "local_models".
- Clearer wording for new users: the Home tab and Sources list say "main playlist sync" instead of naming a Windows
  script, changing a playlist link explains the short-read check in plain words, and the Admin tab's Access page no
  longer says "whole tailnet trusted" when Tailscale isn't set up.
- The website is easier to find: a clearer page title and description, a Questions section (what it is, cost, apps,
  hardware, install, sharing, legality), fuller structured data for search engines, and an llms.txt for AI assistants.
- INSTALL.md and the website now have a hardware table: what CPU, RAM and graphics card each setup needs (core only,
  AI on the CPU, AI covers on a graphics card, a second computer with Sonomill Worker), with speeds measured on real
  machines and about 8 GB of disk per 1,000 songs.
- Daily mixes no longer ship with one person's taste. A new install gets a "Daily - <genre>" mix for each listener's
  own top genres instead of fixed Phonk, Brazilian Funk and Gym mixes, and the Wild Card themes name no genre on
  purpose. Admins can still set a fixed list in `config.json` ("mixes").
- Gym is now one of your own activity tags (`config.json` "activity_tags"), not built in. A tag can get its own daily
  mix and is kept out of the calm mixes. See [docs/ACTIVITY-TAGS.md](docs/ACTIVITY-TAGS.md).
- Daily - Radio keeps each genre close to its share of your last 90 days of listening, so a few days of one genre no
  longer fill the whole list. `RADIO_CALIBRATE=0` turns this off.
- A new install's Health page says "no browser listen yet" and "no song start seen yet" instead of "never ago", and
  `set-nd-login.py` says it saved your Navidrome user id in users.json instead of asking you to do it.
- The playlist box's hidden instructions no longer use a phonk example, which small models copied into unrelated
  requests.

### Fixed
- The admin's "Slowed and sped-up versions" card counts every spelling of a tag. A song still tagged
  "Slowed + Reverb" showed as untagged, so the card read Slowed 0 while hundreds of songs carried an older spelling.
  The card also says the strip is what is tagged now, shows what a preview would leave after writing, and says
  "not written yet" instead of "not run yet" when only a preview has run.
- A brand-new Docker install on Linux starts. Docker Engine created the missing `sonomill-home`, music and backup
  folders as root, so the Sonomill containers restarted in a loop with a message about an "older Sonomill". A new
  one-time step hands new, empty folders to `PUID:PGID` first; folders that already hold files are left alone.
- The scheduler no longer turns "unhealthy" when its clock jumps or the CPU is busy: its once-a-minute heartbeat now
  runs late instead of being skipped, and its status file can no longer be left half-written by two updates at once
  (which made the Scheduled tasks panel say the scheduler was not running).
- On Docker, the Admin tab no longer says "Now Playing poll is not running" while it runs in the scheduler container.
- Synced lyrics now arrive on Docker and Linux installs too. The lyrics step was a Windows-only script that was never
  published, so every new install skipped it.
- Four more scheduled steps that were missing from new installs now run: artist names for new songs (once an admin signs
  off a sample), skip counting from Navidrome's log (only where Navidrome runs in Docker on the same machine), volume
  levelling (ReplayGain, with a re-download of songs whose audio is silent or broken) and, weekly, measuring how much
  slowed and sped-up versions really changed speed.
- Synced lyrics run on time more often: of all LRCLIB results, the one closest to the song's length is used (within
  2 s instead of 5), and covers, remixes and slowed or sped-up versions no longer get the original song's timing.
- Your own `artist-write-tiers.txt` is no longer in the way of updates: the shipped safe default is now
  `artist-write-tiers.default.txt`, and a copy of your own always wins.
- The dashboard no longer waits on the retired v2 laptop agent's port before asking the Sonomill Worker, so the laptop
  power panel and Git sync answer faster.

### Security
- Fixes from GitHub's code scanning: the admin dashboard's Open in Explorer button can no longer be given extra
  Explorer switches by a file name; alert webhooks only use the Discord or Slack format for the real Discord and Slack
  sites; every file path built from a request is checked against its folder in one place; and no response header can
  carry a line break from a request.

## [0.1.0] - 2026-12-08

The first release. Sonomill turns your YouTube playlists (and SoundCloud and Bandcamp links) into a tagged music library
that Navidrome serves to any Subsonic app on your phone. This version collects everything built since the repository went
public on 1 Dec 2026.

**New install:** follow [INSTALL.md](INSTALL.md). Docker is the easy path on Windows, Linux and a NAS; pipx works where
Docker is not wanted. A CPU is enough. **Already running `main`:** nothing to change; update as usual
(`git pull && docker compose up -d --build`, or `pipx upgrade sonomill && sonomill upgrade`). On Linux, a Docker install
made before 4 Dec 2026 needs one `chown` first (see "Upgrading" in INSTALL.md).

### Added
- Install with Docker Compose or pipx. Sonomill's own scheduler runs every job, so no Windows scheduled tasks are
  needed (#1, #2).
- YouTube playlist sync into a tagged library with lyrics and covers. Songs you remove from a playlist leave the
  library (#2).
- SoundCloud and Bandcamp links. New songs wait in a quarantine folder until you promote them, or a nightly run
  promotes confident matches for you (#2).
- Several listeners, each with their own Navidrome account, library, playlists and daily mixes.
- Taste layer: weighs this week's listening against months of it, so a one-day binge gets its own "New in your rotation"
  mix without taking over your Daily Mixes (#2).
- Listener page (port 4541) with Navidrome logins: onboarding, song search, song requests that admins approve, and a
  Home tab with your own stats and mixes (#2, #21). Redesigned as "Front room" (#70).
- Admin tab on the listener page for Navidrome admins, with a "Today" overview of plays, jobs, backups and listeners
  (#2, #70). Public installs have no other dashboard to expose.
- Read-only Ask box in the Admin tab (#55, #58).
- Browser listening: Web Scrobbler can send YouTube and YouTube Music plays to Sonomill, so they count in your history
  and taste (#21).
- Library > Talk fills up each night, keeping podcasts and talk out of music mixes (#3).
- Playlist box (off by default): describe a playlist in words and get one built from your own library, using
  AudioMuse-AI as a separate service (#31).
- Covers: settings for turning video thumbnails into square covers, with smart crop, optional AI-grown edges, a text
  check for lyric cards, and a cover audit page to flag bad ones (#6, #7, #10, #12, #15, #23).
- Admin > Settings > Services & keys: each install uses its own API keys and contact email, and nothing is preset (#5).
- Nightly encrypted backups with restic, phone alerts and an outside check-in when something breaks (#13).
- Sonomill Worker (optional): a second Windows computer can run the AI jobs, with rules, pause, active hours and a
  Settings > Worker screen. Jobs fall back to the server when it is away (#25, #53, #54, #57, #61, #63, #66).
- Website at https://1maginated.github.io/sonomill/, a design system with the orbit-note logo, and community files: code
  of conduct, issue forms, PR template and security policy (#9, #56, #59, #60, #64, #67, #68).

### Changed
- Gym labels are opt-in and set per install (#24).
- Default local AI models updated after a model audit (#52).

### Fixed
- 20 fresh-install and setup problems (#27, #29), config files that two jobs could write at once (#28), and 13 audit
  findings in those changes (#30).
- Docker installs no longer report "Music is down": the health check now looks for Navidrome and the AI server where
  this install runs them (#71).
- A fresh install no longer opens on alerts for services it never set up, such as Immich, Caddy or a Worker. To watch an
  extra service, add it to `health_services` in config.json (#71).
- Listener page: the current tab's label stays readable under the mouse and after a tap on a phone (#71).
- Listener page: an admin who is not a listener no longer waits forever on the You tab (#71).
- Admin tab: Today no longer points to the hidden To do list (#71).
- System > Jobs shows the built-in scheduler's status instead of hanging on "Reading Task Scheduler" (#71).
- Sonomill Worker: "pause for fullscreen apps and games" now works (#71).
- Clearer health messages when Navidrome has no backup yet, and the system disk is named "/" outside Windows (#71).
- Worker setup guide: the example uses the default agent port, 8189 (#71).

### Security
- Fixes ten findings from the 7 Dec security audit, including old backup files that the listener page could serve
  (#35).
