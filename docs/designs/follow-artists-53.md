# Follow an artist, get new releases (roadmap 53)

18 Dec 2026. Roadmap 53: "Sonomill checks MusicBrainz for new releases and fetches them, with an option to fill in the
whole discography. Done when a new album from a followed artist arrives by itself."

## What others do, and where Sonomill can do better

- **Lidarr** follows artists through its own MusicBrainz mirror and grabs releases from Usenet or torrents. It adds
  every album on the artist's page by default, so a follow fills the disk with live albums and compilations, and it
  needs indexers Sonomill won't ship (roadmap 57). Roadmap 54 hands requests to Lidarr for people who run it.
- **Spotify's Release Radar** is a weekly playlist of new songs from followed artists. It's good at "what came out this
  week" and has nothing to do with your own files.
- **MusicBrainz** itself is open, free and has a release date and a type for every release group, which is all a
  new-release check needs. It asks for one request a second per server and a User-Agent with a contact; Sonomill
  already has a machine-wide gate and the contact setting (extsources).

So Sonomill follows by MusicBrainz artist id (namesakes never mix), counts only the artist's own albums, EPs and
singles by default (live, compilation, remix, DJ mix and demo releases are left out unless the follow asks for them),
treats only releases from the day of the follow onward as new, and says when the album already seems to be in the
library. Fetching uses the sources Sonomill already has (YouTube Music search through the request queue), one song at a
time, after the admin picks: nothing downloads on its own until step 4's switch says so.

## Steps

1. **Built** (this PR): `python -m sonomill.ops.follow` with find, add, list, remove and check. The follow list is
   digest\follows.json; the check writes digest\new-releases.json (newest first, upcoming ones marked). MusicBrainz
   answers are kept a day instead of 30 so news shows up. A release with no date yet is looked at again next time.
2. **Built** (19 Dec, on Library > Following rather than a new Discover page): A dashboard page (Discover > Following): follow by name with a picker when namesakes exist, the new-release list
   with Clear and Not interested, and a nightly step that runs the check inside the nightly time budget (roadmap 50).
3. Get it: the admin picks a release; Sonomill reads its track list from MusicBrainz and puts each song through the
   request queue (sonoweb/reqqueue.py), so it lands like any requested song. Done when an album arrives from one click.
   **Built** (21 Dec, `sonomill/ops/release_get.py`): "Get it" on a release that is out (shown when "Get albums with
   Lidarr" is off). The track list comes from the earliest official release of the release group; each song is found on
   YouTube Music with playlist sync's scoring (all the title's words, an artist word, the length within 10 s, no live or
   remix version unless the track is one) and filed as the owner's request (kind "bulk", so no approval or daily limit),
   in the background. The row then says how many songs were requested; songs not found are named in the log and can be
   tried again later with Get again. A real album on the server still to check **[PC]**.
4. Per follow: "get new releases by themselves" (off by default) and "fill in the discography" (albums only, a count
   shown first). Done when a new album from a followed artist arrives by itself: the roadmap's own test.
   **4a built** (21 Dec, `release_get.auto_get`): each followed artist on Library > Following has "Get new releases by
   themselves". After each check (nightly or Check now), that artist's releases that are out, not in the library and
   not got before are got without a press: to Lidarr when "Get albums with Lidarr" is on, through the request queue
   otherwise. Three releases a run at most, none started after 90 seconds (the nightly step has 180), the rest the
   next night. When no song turned up yet, it tries again after two days, three times in all, then waits for Get it.
   Only releases from the follow's own day on count, so turning it on never pulls the back catalogue; that is 4b, the
   discography, with its count shown first.

## Left out on purpose

- No Spotify or Apple data: MusicBrainz is complete enough for release dates and has no terms that forbid this use.
- Featured appearances on other artists' releases: they'd swamp the list. A later switch can add them.

## Step 4c: choose albums and songs (22 Dec 2026)

The discography form lists the artist's studio albums, those not in the library ticked (`ui/albumpicker.js`). Songs opens
an album and lists its songs, looked up only then because each is a MusicBrainz request. Get sends
`{rg: null | [recording ids]}`; `digest\discography-pick.json` carries it to the background job. Get it on a new release
uses the same list for one album. Lidarr only wants whole albums, so songs aren't shown while its switch is on.
