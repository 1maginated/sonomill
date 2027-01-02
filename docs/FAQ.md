# Questions people ask

Short answers, with links to the full docs. If yours is missing, open an issue.

## Is this legal?

Sonomill is a library manager that runs on your own computer. It runs yt-dlp and other tools as separate programs, and it
does not host, share or sell music. Whether you may keep a copy of a song depends on where you live and on the terms of
the site it came from, so only download what you have the right to keep, and keep your server private. New installs have
no public sign-up and share links are off. See the [legal notice](../README.md#legal-notice). This is not legal advice.

## Was it built with AI?

Yes. The author wrote Sonomill with a lot of help from Claude, an AI coding assistant, and is upfront about it. Every
change goes in through a pull request on GitHub: the author reads its summary, tries it on their own server and goes by
the test suite, which runs on every one. The project also had a pre-release audit of its recent pull requests and a bug
hunt before v0.1.0. The pull requests are public, so you can see how each part was made. More in
[How we build](HOW-WE-BUILD.md).

## How is it different from yt-dlp, ytdl-sub or Lidarr?

- **yt-dlp** downloads one video at a time. Sonomill uses it to download, then does the rest: keeps the library in step
  with the playlist, tags songs from MusicBrainz, adds lyrics and covers, and builds mixes from what you play.
- **ytdl-sub** and similar tools turn YouTube channels and playlists into files for a media server. They are a good fit
  if files on disk are all you want. Sonomill is built around Navidrome and its listeners: per-user libraries,
  plays and skips, daily mixes, a listener page and an admin page.
- **Lidarr** manages a collection of albums from release groups and indexers. Sonomill starts from the playlists you
  already have and works song by song, which suits singles, remixes and things that never had an album.

## What hardware do I need?

Without the AI extras, 2 CPU cores and 4 GB of RAM, plus about 8 GB of disk per 1,000 songs. No graphics card. Every AI
extra is off on a new install. The [hardware table](../INSTALL.md#hardware) lists what each extra needs, measured on the
project's own machines.

## Does it need a GPU or a cloud AI service?

No. The core runs on the CPU and calls no AI service. The optional AI extras use a model server on your own machine (LM
Studio or Ollama, CPU or GPU), or a second computer through the [Worker](WORKER-SETUP.md). AI covers don't need a graphics card
either: without one they are slow (about an hour a cover on the project's server), from 32 GB of RAM up, depending on your
processor and how fast your memory is. A cloud service can paint them instead ([KEYS.md](KEYS.md)).

## Docker or pipx?

Docker if you can: one `docker compose up -d` starts Navidrome and Sonomill together. pipx is for Windows or Linux
machines where you do not want Docker; you run Navidrome yourself. Both are in [INSTALL.md](../INSTALL.md).

## Does it work on a Raspberry Pi or another ARM board?

It should on a 64-bit one, like a Raspberry Pi 4 or 5 with a 64-bit system. Releases after 0.5.0 have a ready-made image for
ARM, and the install is tried on an ARM computer at GitHub, but nobody has told us about a real Pi yet. If you try, please
open an issue with what happened. The playlist box needs AudioMuse-AI, which needs an x86 CPU with AVX2 or ARM64.

## Does it phone home?

No. There is no telemetry and no analytics, and it never contacts the project. Sonomill talks only to the services it
uses for your library: YouTube, SoundCloud or Bandcamp for the songs you added, MusicBrainz for tags, LRCLIB for lyrics,
Deezer and iTunes for how slowed a song is, Deezer for artists like yours, and whatever you set up yourself (backups,
alerts, a service's key).
[PRIVACY.md](PRIVACY.md) lists what each one sees.

## Can it import Spotify playlists?

Yes, through a copy on YouTube Music that a transfer service keeps up to date. Nobody needs Spotify Premium, and the
server needs no key:

1. Make a free account at [Soundiiz](https://soundiiz.com/) and connect Spotify and YouTube Music there.
2. Choose Sync. Pick your Spotify playlist, a new YouTube Music playlist, "replace" and daily.
3. In YouTube Music, set the new playlist to Unlisted and copy its link.
4. On the listener page, open You > Your source playlists, pick Spotify and paste that link.

When you add or remove a song on Spotify, the copy follows on the service's next run, and Sonomill follows the copy a few
minutes later.

What to know first:

- Soundiiz's free plan keeps one playlist of up to 200 songs in step. Its paid plan, or TuneMyMusic's, does up to 20
  ([Soundiiz prices](https://soundiiz.com/pricing), [TuneMyMusic prices](https://www.tunemymusic.com/plans), checked
  23 Dec 2026).
- Playlists that Spotify makes (Discover Weekly, Daily Mix, Top 50) can't be copied: Spotify closed them to other apps.
- For Liked Songs, add them to a playlist of your own first.

Why not a Spotify sign-in? Since February 2026 Spotify answers a small app only when its owner pays for Premium, and then
for at most five other people. The details are in [the design note](designs/playlist-sync-52.md).

## Can I save songs from my phone?

Yes. Make one YouTube playlist for it, set it to Unlisted and add its link once on the listener page, under You > Your source
playlists. After that, save a song to that playlist in the YouTube or YouTube Music app, and it arrives in your library by
itself. The steps are beside the link box. For a single song, paste its link in Find instead.

## Which apps can I listen with?

Any Subsonic app, because Navidrome serves the library: for example AmpSonic, Symfonium, play:Sub or Substreamer on a
phone, and Feishin on a computer. Downloads for offline listening are done by the app.

On the listener page, **You > Your music apps** shows which apps play as you. There you can limit an app's sound quality to save
mobile data, or give one app its own password.

## Can I bring in playlists from a file?

Yes. Under You > Your source playlists, "Add playlists from a file" takes Spotify's own data download or a CSV from a playlist
exporter:

1. On Spotify's account page, open Privacy and ask for "Account data". Spotify mails you when it's ready, usually after a few
   days.
2. Unzip it and choose `Playlist1.json`, and `YourLibrary.json` for your Liked Songs.
3. Tick the playlists you want.

It needs no Premium, no key and no other account, and has no limit of 200 songs. It is a copy from the day Spotify made the
file: later changes on Spotify don't arrive by themselves, but adding a newer file updates the playlists with the same names.
Each server allows 6 playlists per listener unless the admin raises it (Settings, "Most playlists per listener").

## Can I use it with an existing music library?

Yes, with limits for now. Accounts, the dashboard, stats from plays, backups of Navidrome's database and updates work
whatever the songs are. Lyrics and mixes reach songs inside Sonomill's library folder (MP3, FLAC, Ogg, Opus and M4A). Tags are
written into songs Sonomill didn't add only if you switch that on. [docs/EXISTING-LIBRARY.md](EXISTING-LIBRARY.md) has the two ways to set it
up and what each one does to your files.

## Can my family use it?

Yes. Each person gets their own Navidrome login, their own library and their own playlists, and nobody sees anyone
else's songs or plays. Sonomill warns before you add a second listener, because sharing music with other people is
where copyright law starts to matter.

## Do I still need Navidrome's own settings?

Hardly. You make its first account there once. After that, Admin > Settings > Library starts a scan, renames libraries and
sets what new accounts get, Library > File check lists missing files, Settings > Music sources has the radio stations, and
Settings > Navidrome shows its server settings in plain words. Two things stay in Navidrome, and Settings > Navidrome has a link to each: moving a music folder, because a
wrong one makes every song look gone, and the transcoding formats, because each is a command that runs on your server.

## Can it count what we play on YouTube in a browser?

Yes, with the free Web Scrobbler browser add-on. Each listener pastes an address and their own token into it once, and
their YouTube plays then count toward their Home tab and mixes. The steps, for listeners and for the admin, are in
[BROWSER-LISTENS.md](BROWSER-LISTENS.md).

## Can it open like an app on my phone or computer?

Yes. The listener page can sit on a home screen or a taskbar, with its own icon and no browser around it. A card on **Home** and
on **You** does it, or says how:

- **Windows, Linux or a Mac, in Chrome or Edge:** press **Install**. Sonomill gets its own window. A right press on its icon has
  "Play my station" and "Find a song". Your browser can start it with the computer: in Chrome, `chrome://apps`, a right press on Sonomill,
  "Start app when you sign in".
- **iPhone or iPad:** press Share, then "Add to Home Screen", then "Add". It may ask you to sign in once more; tick "Keep me
  signed in on this device".
- **Android, in Chrome, Edge or Samsung Internet:** press **Install**. Sonomill is in the Share menu then too.
- **A Mac in Safari:** File > Add to Dock.

The Install button needs an address that starts with `https://`, such as Tailscale's or your own domain. iPhones and Macs don't.
An installed page keeps the address it was added from, so add it from the one that works everywhere; the card says so when you
aren't there. It needs your server to be reachable, like the page in the browser: nothing is kept for when you're offline.

## Can I send a song to Sonomill from another app?

Yes. Copy the song's link in YouTube, Spotify, Apple Music or Shazam and paste it in **Find** on the listener page.

On an Android phone it can be in the Share menu too. Open the listener page in Chrome, Edge or Samsung Internet, go to
**You** and press **Install** under "Sonomill on this phone" (see the question above). Then press Share in the other app and pick Sonomill: the song is
ready in Find, and you press the button to get it. The page has to be open at an address that starts with `https://`, such as
Tailscale's or your own domain; at a plain home address the Install button doesn't show. iPhones don't let a web page into
their Share menu.

## Something broke. Where do I report it?

[Open an issue](https://github.com/1maginated/sonomill/issues/new/choose) with the bug form. For security problems use
[SECURITY.md](../SECURITY.md) instead.
