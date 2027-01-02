# A browser player, gated by a listening test (roadmap 79)

23 Dec 2026. The owner asked for a player of Sonomill's own, with a home screen like the big music apps, and agreed to a
listening test first.

**29 Dec 2026: the order changed.** The owner asked to start the player before the test. The test (79c) only judges songs the
listener doesn't have, so the parts it can't judge come first: an endless station from songs in the listener's own library, and a
Home from the mixes and lists Sonomill already makes. New songs inside the station still wait for the test. The build plan is in
"79d to 79g. The player" below; the parts above it stay as they were written on 23 to 25 Dec.

## The decision

Build a player in the browser: one endless station, then a Home made of the listener's own data. Windows is the same page
installed as an app. Android comes last, and only if the browser player is used daily. Feishin, AmpSonic and Navidrome's own
page already play a library well, so a player only earns its place if its picks can stand next to YouTube's. That is what the
test checks.

## How the big apps pick songs, and what Sonomill can use

| What they do | Where it's known from | In Sonomill |
|---|---|---|
| Suggest what people who played this also played | SoundCloud's [2024 report](https://pages.soundcloud.com/en/transparency-reports/resources/Recommendations_on_SoundCloud_Report_2024.06.25_English.pdf), Deezer's [Flow](https://ar5iv.labs.arxiv.org/html/2207.11229), YouTube's [2019 paper](https://research.google/pubs/recommending-what-video-to-watch-next-a-multitask-ranking-system/) | Out of reach with a few listeners, but YouTube's public Mix lists carry the same signal. Discovery reads them; they aren't used well yet |
| Read the last few plays and skips and react at once | YouTube Music, [2024](https://www.research.google/blog/transformers-in-music-recommendation/) | Not yet. Simple rules can do the useful part |
| Bring loved songs back at the right time | Deezer, [2024](https://arxiv.org/pdf/2408.16578): 89% of the songs in the sessions it tested were repeats | Weak. Radio leaves out the last 3 days and gives replays no weight |
| Keep several tastes apart instead of averaging them | Pinterest, [2020](https://ai.stanford.edu/~jure/pubs/pinnersage-kdd20.pdf) | Taste groups exist (`listening/taste.py`), but don't choose Discovery's seeds |
| Match by sound | A [2024 comparison](https://arxiv.org/html/2409.08987v1): sound alone found about a quarter or less of what listening data found | Leans on it too much |
| Train large models on everyone's listening | YouTube's [PLUM](https://arxiv.org/html/2510.07784v1), Spotify's [Text2Tracks](https://arxiv.org/html/2503.24193v1) | Out of reach |

YouTube says only that a [Mix](https://support.google.com/youtube/answer/9011078) is a nonstop playlist made for you. How it builds
one isn't published, so nobody can promise to match it on paper. Open listening datasets don't help either: the ones
checked are closed, anonymous or unlikely to hold small uploaders and slowed edits.

## 79a. What has to be fixed before the test

Read in the code on 23 Dec 2026 (`sonomill/discovery/engine.py`). Without these the test would judge known faults.

1. **New songs get places of their own.** `plan_week` takes repeated YouTube listens first with no limit, so they can fill the
   week and the Mix lists are never read. Cap them, and always keep places for songs from the Mixes.
2. **Seeds from each main taste.** Seeds are the 12 most played library songs. Take them from each taste group, and let a song
   played on YouTube that isn't in the library be a seed too.
3. **Agreement first, sound second.** After the sound check the list is sorted by sound, and how many Mixes agree only breaks
   ties. Turn that round: rank by place in the Mix and how many seeds agree, then use sound as a small bonus or a veto. Compare
   sound with the closest taste, not with the average of all seeds.
4. **One filter for new songs.** Nothing the listener already knows (library, YouTube history, earlier trials), one version of a
   song, a limit per artist and channel, and Not for me respected. The test uses the same filter for both sides.
5. **A replay check, then a freeze.** Hide the last weeks of listening, let the recipe predict them, and compare it with random
   songs, the most played songs and the Mix's own order. If it can't beat the Mix's own order, use that order. The recipe is then
   frozen until the test ends. The same check should give the sound match a random baseline, which `lyrics/evaluate.py` lacks.

**As built (24 Dec 2026),** in `sonomill/discovery/newsongs.py`, which the weekly plan and the test share:

1. Replayed songs take at most half of a week. The rest of them fill a week that would stay short.
2. Each taste with a twentieth of the last two weeks' plays gets a seed, then the bigger tastes get more. Songs played at least
   twice on YouTube that aren't in the library count as one more taste.
3. A song's points are its place in each Mix, added up over the seeds, with a seed's weight damped by its square root. Sound is
   compared with the closest taste, adds at most a quarter, and drops a song that is like none of them.
4. `Filter` also turns down songs already played in the browser or on a connected service, and a second version of a song
   picked that week. One song per artist and channel a week, and Not for me, were there already.
5. `python -m sonomill.discovery.replay_check` hides the last four weeks and compares the recipe with the Mix's own order, the
   most viewed songs and chance, and sound with chance. **Not run yet on real listening.** If the recipe doesn't beat the Mix's
   own order, set `DISCOVERY_RANK=mix`. "Most played" became most viewed on YouTube, since nobody here has played a new song yet.
   Two limits: the Mix lists are read today, not four weeks ago, and the sound bonus isn't part of the recipe's row, because
   the candidates would have to be downloaded to be heard.

Reacting to skips, bringing loved songs back and mixing old with new belong to the station (79d). New sound models, learning
which source to trust, transitions and language models can wait.

## 79b and 79c. The listening test

**The question:** are Sonomill's new songs close enough to YouTube's to be worth a player? It doesn't have to win.

**New songs only.** People rate songs they know higher ([2017 study](https://web-ainf.aau.at/pub/jannach/files/Conference_UMAP_2017.pdf)), and
a known song can't be judged blind. Familiar songs are judged in real use, in 79d.

### What the listener does

1. Saves 18 of their own YouTube Mixes, one for each seed song, from their own browser. Sonomill never signs in to YouTube.
   Watch history is paused while they do it, so the saving doesn't change their recommendations, then turned back on.
2. Opens a test page on their own Sonomill, on the computer and headphones they normally use.
3. Hears 36 songs in a sitting of about 40 minutes, up to 60 seconds each. Skipping and jumping ahead are allowed.
4. Answers two questions after each: "Would you let it play?" and then "Did you know it already?"
5. Does up to three sittings, on different days.

### How it stays fair

| Risk | What the test does |
|---|---|
| Knowing which side a song is from | Title, artist, picture, seed and side stay hidden until the end of the last sitting |
| One side gets better seeds | 18 seeds drawn by a rule from every taste. Both sides give their first 3 new songs for each seed |
| One side gets a better mood or an earlier place | 6 seeds a sitting, both sides in every sitting, order shuffled |
| Loudness or sound quality | Both sides are fetched the same way and played at the same loudness, with volume left to the listener |
| One side changes in between | Both lists are made on the same day and frozen |
| A song on both lists | Played once and counted for both. How often it happens is reported |
| A song the listener knew after all | Set aside and swapped for that side's next song |
| Newer or more popular songs on one side | Not evened out, since choosing them is part of the job. Age and views are reported |

The songs are fetched into a test folder outside the library and deleted afterwards. The same limits and risks apply as for
Sonomill's other YouTube downloads, so the test page is off by default and only the admin can start it.

### As built (25 Dec 2026)

Settings > Mixes and Discovery > Blind listening test, off until its switch is on. The rules are in
`sonomill/discovery/listening_test.py`, the slow work in `listening_test_run.py`.

1. The page lists the 18 seeds with a link to each one's Mix. The listener drops the saved pages on it, and their own browser
   reads the songs out of them: nothing else in a saved page, such as the account's name, leaves the browser. A page saved
   while signed out is turned down.
2. Twelve more seeds stand by. A seed whose Mix, the listener's or the public one, has fewer than four new songs is replaced
   for both sides.
3. Both sides go through the same filter and the same limit: one song per artist and channel in a sitting, no artist they said
   Not for me to. YouTube's side keeps the Mix's own order, Sonomill's side the weekly plan's order with its sound check.
4. Each side has a queue of seven songs per seed, made on one day and frozen. The first three count. One they knew already, or
   one that can't be fetched, makes way for the next.
5. Every song is brought to the same loudness, and its file has a made-up name and no tags. While the test runs the server sends
   no name, no side and no count of what was kept, not even between sittings.
6. The result, with every song and its side, stays in `digest/listening-test`. The songs themselves are deleted.

The chances in the table below, worked out again with the finished code, came out within three points of it when answers for one
seed don't go together, and up to 14 points lower for a go when they do.

### What 40 minutes can and can't show

One sitting has 18 songs a side. That catches picks that are clearly bad and shows whether the test works. It can't tell "as good"
from "somewhat worse". Three sittings, 54 songs a side and about two hours, is the smallest test that can. Simulated chances with the
limits below, 6,000 runs each, assuming answers for the same seed go together:

| YouTube's songs kept | Sonomill's songs kept | Go | In between | Stop |
|---|---|---|---|---|
| 60% | 60% | 81% | 17% | 2% |
| 60% | 55% | 63% | 30% | 7% |
| 60% | 50% | 41% | 42% | 17% |
| 60% | 40% | 8% | 36% | 56% |
| 60% | 30% | 0% | 10% | 90% |
| 50% | 50% | 74% | 23% | 3% |
| 40% | 40% | 47% | 45% | 8% |

### The limits, fixed before it starts

- **After the first sitting, stop** if Sonomill has 7 or more fewer songs kept than YouTube, or 3 or fewer of its 18.
- **After the third, go** if Sonomill's share is at least 40%, and the result is 90% sure that it's less than 20 points
  behind YouTube (one-sided, worked out over the 18 seeds).
- **After the third, stop** if Sonomill is 20 points or more behind, or its share is under 25%.
- **In between:** use the answers to improve the picks, then repeat once with new songs. A second in between is a stop.

Stop means no new songs in the station (until 29 Dec 2026 it meant no player at all). The fixes in 79a stay, since Discovery, Radio and Instant Mix gain from them anyway.

### The case against this test

- **It rates songs, not a station.** Order, variety and an old favourite at the right moment aren't in it.
- **First listens undersell songs that grow.** In [one study](https://pmc.ncbi.nlm.nih.gov/articles/PMC5374342) liking kept rising over 28 plays.
- **Frozen lists take away YouTube's live reaction**, which helps Sonomill's side.
- **Sonomill's new songs start from YouTube's public Mixes**, so this tests how well it chooses from them, not whether it could
  replace YouTube.
- **20 points is a wide margin.** A tighter one, 15 points, needs about 200 songs and four hours or more.

So a pass doesn't approve the whole player. It approves the station, and real use decides the rest.

## 79d to 79g. The player

Rewritten 29 Dec 2026, after reading how ten players are built (Navidrome's page, Feishin, Aonsoku, Jellyfin, Koel, Ampcast,
Supersonic and others), papers on skips and repeats, and what their users ask for.

### The pull requests, in order

| | What | Waits for |
|---|---|---|
| 1 | Playing: full songs through the page server, and one honest record of each play | |
| 2 | Picking: "what next" from the listener's taste and this session, with a replay score against simple rules | |
| 3 | A sign-in that lasts on a listener's own device | |
| 4 | The player: bar, full view, queue and the station (79d), with each listener's own choice to have it | 1, 2 |
| 5 | Home's rows (79e) | 4 |
| 6 | Windows, and every home screen: installed, media keys (79f, built 2 Jan 2027) | 4 |
| 7 | The dash's new layout: Library in place of Mixes, the side list on computers, and what moves (below) | |
| Later | New songs inside the station | the listening test (79c) |

Everything sits behind one admin setting, `listener_web.player`, that starts off. With it off the listener page is as it was and
nobody is asked anything. With it on, each listener still chooses for themselves (next part).
**The second gate stays:** after four weeks, the player goes on only if a listener who chose it used it on at least half of the
days they played music at the computer. 79g, Android, waits for daily use **[owner]**.

### Each listener chooses: a player, or only their library

The owner decided this on 29 Dec 2026: a listener says whether their page doubles as a player or is only for managing their
library, is asked at the first sign-in, and can change it either way at any time.

| | Play music here | Only manage my library |
|---|---|---|
| Home | Starts with the station, then the player's rows (79e) | Nearly the cards it has today |
| Songs, mixes, playlists and Find | A song can be played where it's listed | As today. Playing stays in the listener's own app |
| Bar, full view, queue, orbit | There | Not there, and their code isn't loaded |
| Mixes, requests, listening numbers, settings | The same | The same |

- **First sign-in:** the first of the welcome steps, before genres, asks "How do you want to use this page?" with the two answers
  side by side, neither chosen beforehand. Skip setup leaves it at only the library, which is how the page works today.
- **Listeners who already did the welcome steps, or never got them because they had music here,** see the same question once, as a
  card at the top of Home. Closing the card means only the library. It doesn't come back.
- **As built (31 Dec 2026):** the answer is `asked` in `/api/me`, true once `on` was saved in any way, so a listener who used the switch
  under You before isn't asked. The card has no close button: "Only manage my library" is the same press. While it stands there, the
  question about long YouTube mixes waits. The admin's preview of a first sign-in shows the question when the player is on.
- **Changing it later:** one switch on the You page, "Play music on this page". It works at once, without signing in again.
- **Turning it off deletes nothing.** The song stops, and the queue, the station and what it learned are kept for the next time.
- **It belongs to the account,** so it's the same on every device. It's kept with the listener's other Home choices.
- **It's a choice of layout, not a permission.** Only the admin's setting opens or closes playing on the server, so a second tab
  isn't cut off in the middle of a song when the switch is used in another.
- **The orbit has its own switch,** and it shows only while the page is a player.

### Playing

- **One `<audio>` element, no Web Audio.** On an iPhone, Web Audio stops in the background and a tap unlocks one element only.
- **Songs come through the page server,** as the original file with Range. The sign-in stays a cookie, no Navidrome login is ever in
  an address, and it works where only the page can be reached. Audio has its own limit inside the 16 requests the server handles at
  once: 8 in all, 3 for one listener.
- **Navidrome answers most errors as `200` with JSON or XML,** so the type is checked before a byte is sent on.
- **The server owns the station, the page owns playback.** Navidrome's saved play queue isn't used: each listener has one, shared by
  all their apps, so saving ours would wipe the queue left in another app.
- **A play counts once,** after half the song or four minutes *listened to*, not by position. Every end has a reason (finished,
  next, not for me, error, closed), so a broken file never looks like a skip.
- **After an error in a song:** the same song at the same second, then the next song, and a stop with a message after three failures in a
  row. **When the server doesn't answer** (it restarts, or the connection is gone) every song would fail, so the player waits for it with
  the same song, up to a minute, and then stops there. A song that breaks while it is paused is fetched again at Play.

### Staying signed in

**As built (30 Dec 2026),** in `sonoweb/staying.py`. A sign-in still ends after three days, except on a device where the listener ticked
"Keep me signed in on this device". That one lasts while it is used at least every 30 days (the admin sets it, 0 to 90, 0 takes the
box away) and 180 days at most.

| If a kept device is lost or shared | |
|---|---|
| Whoever has it can | use that listener's pages: play, search, ask for songs, change their mixes and look |
| After three days they can't | open the Admin tab, decide about requests, set up two-step sign-in, or confirm a password reset |
| They never can, without the password or a code | change the password, see or make app passwords, turn two-step sign-in off |
| The listener ends it | on You > Where you're signed in, or by changing the password. One set by an admin or in Navidrome itself is noticed within an hour |
| The admin ends it | by blocking the login (at once), deleting it in Navidrome (within an hour), or taking the person off the list, which leaves the sign-in but none of the listener's pages |

### Picking the next song

Hard rules first: nothing marked Not for me, no missing file or video mix, one version of a song in a session, an artist not
again within 8 songs, an album not within 15, and a favourite only after half its usual gap (20 hours to 14 days). Then:

1. **Familiar or less played first, then the song.** 75 to 25 to start with; the listener can move it to 90 to 10 or 40 to 60.
   Published shares of repeats run from 66 to 89%.
2. **Compare, don't subtract.** A song has to be closer to something finished in this session than to anything skipped. In a 2005
   test with simulated listeners this cut the skips needed to find 20 fitting songs from 37 to 11.
3. **"Wants to hear it" and "sounds right" count the same.** On the owner's own plays each did about equally well (item 76).
4. **One skip changes little.** About half of all plays on Spotify end in a skip. After three in a row the station changes direction.
5. **Every eighth song steps out** to another of the listener's tastes.
6. Order has little proof behind it, so tempo and energy only break ties.

The starting numbers are judgement. A replay on the listener's own plays compares the recipe with most played, most recent and
the song closest to the last one, and **if a simple rule wins, the simple rule ships**. In use, every fifth pick comes from a
plain picker for four weeks, inside the same sessions, so the two can be compared.

**As built (30 Dec 2026),** in `sonomill/mixes/station.py`, with the score in `station_score.py`. No page uses it yet.

1. The hard rules above apply to every way of picking. Where a small library leaves fewer than 20 songs, the album rule gives way
   first, then the artist rule. Not for me and the rest never do.
2. **The station starts on the simple rule:** songs like the one finished last, by Instant Mix's likeness, three in four familiar.
3. `python -m sonomill.mixes.station_score --save` walks through the listener's own sittings and lets every rule order what could
   have played at each moment. The recipe takes over for that listener only when it beats the best simple rule both in finding the
   songs they finished and in putting those above the ones they skipped.
4. **First run, on the owner's last month, without sound data** (it isn't outside the server): 342 finished songs. The habit half of
   the recipe alone gained 0.9 points and lost 6 over skips, so it doesn't earn its place by itself. **Left to do [PC]:** the same
   score with sound data.
5. Left out: "often finished in one sitting" gained only 0.2 points in Instant Mix, and energy jumps have no proof behind them.
   Tempo breaks ties.

### What the listener sees

- **Three lists, never mixed:** the song playing, "Up next" with songs the listener added, and "From your station". A refill
  touches only the last. "Keep playing" is a switch in the queue. Until 31 Dec 2026 a pressed song never started a station; the owner
  changed that (below, "What comes after a song").
- **"Not for me"** skips at once, says what it did and offers Undo. **"More like this"** steers the next ten songs. A true line
  says why a song was picked, or there is none.
- **Reload and restart** bring back the song, the second and both lists, paused.
- **Look (picked by the owner, 29 Dec):** the ring from Sonomill's mark carries the next four songs around the cover. Each listener
  can switch the orbit off and gets one big cover with the next song beside it. It stands still when the device asks for reduced
  motion, and the ring stays readable on busy covers.
- **Home:** the station first, then rows in a fixed order, no empty rows. (Until 31 Dec 2026: at most five rows. See "Home's rows" below.)

**As built (30 Dec 2026),** the bar, the queue, the full view and the station. `static/playing.js` is on every page and holds the
listener's two switches; `player.js` (the playing), `playerview.js` (the look) and `player.css` are fetched only for a listener who
plays music here. `sonoweb/stationweb.py` feeds `station.py` and answers `/api/play/*`.

1. The admin's switch is in Settings > Connections and starts off. With it on, a card on You asks "Use Sonomill as a player" and
   "Songs in orbit". The question at the first sign-in is described above.
2. The station's card stands on top of Home. It can start from the whole library, a song or an artist. What was played before a new
   start still counts as heard, but doesn't steer.
3. Not for me skips at once and is told to the server when Undo has gone. It holds until it is taken back, under You
   (since 1 Jan 2027): the songs turned down, newest first, each with a button. One that was taken back stays in the list until it is closed, so
   a wrong press is put right in the same place.
4. The queue, the song and the second are kept in the browser, so another device starts its own. Since 1 Jan 2027 it can go on with the first one's.
5. Songs can be played from Find, the station and a list's page (below).
6. Tried in WebKit on Linux with made-up songs. Not tried: a real phone, a lock screen, a real library.

**Playing a playlist or mix (30 Dec 2026).** A song pressed on a list's page plays, and the rest of that list after it.

1. The rest of the list is a fourth list in the queue, "From Gym". The order is always: Up next, the list, the station.
2. **When the list ends,** the station goes on, unless "Keep playing" is off; then the music stops. While a list plays, the station picks
   nothing, because its picks would be old by the end.
3. Pressing the song that plays pauses it. Starting a station, or Clear in the queue, ends the list; another list takes its place.
4. Without the player a press opens a question instead of doing nothing. A listener can switch the player on there, and the song plays.
   Where the admin has it off, it says so, and an admin gets the way to the setting.
5. The queue shows every song of the list and how many there are; its rows are drawn as the listener scrolls. A list's page holds 5,000 songs.
6. A row's play button covers the row, so there is one place to press and one stop for the keyboard; the arrows go from song to song.

**What comes after a song, and the controls (31 Dec 2026).** The owner tried the player and asked for these.

1. **A song pressed by itself** (Find, Songs in Library) is followed by songs like it. **A song pressed in a playlist, a mix, an album or on an
   artist's page** is followed by the rest of that list, in its order. A song the station can't start from, such as one from someone else's
   collection, is followed by the listener's own station.
2. **"Keep playing" now starts on** and is the listener's standing choice for both: off, a single song plays alone and a list stops at its end.
3. **The queue shows everything that is coming:** the whole list, and 20 songs of the station where there were 6. So that 20 songs
   don't go stale, a skip has all but the next five picked again.
4. **Ten seconds back and on,** beside the previous and next song and on the arrow keys. They are left out of the phone's lock screen, because
   an iPhone then hides the previous and next song there.
5. **Shuffle and repeat** (the list, or one song) are about the list that plays. Shuffle can be taken back, and the list goes on from there.
6. **Volume in the full view too.** An iPhone doesn't let a page set the volume, so the slider isn't shown there.
7. **Not for me and More like this are small** in the full view, on one line with shuffle, repeat and the volume.
8. Without sound data (the vectors behind Instant Mix) the songs that follow go by genre and habit only.

**Look and motion (31 Dec 2026).** The owner found the full view "way too frosted and flat" and asked for liquid glass in the song's
colours and far more movement, with the switch for calm motion turning it off. `static/playerlook.js` has the colours and the movements.

1. **Colours:** up to three hues are read from the cover. Only the hue and its strength are taken over; how light they are is fixed for light
   and for dark mode, so words read at 4.5:1 on any cover (`tests/test_player_look.py`). A grey cover stays grey. Buttons stay black or white.
2. **The ground** is the orbit once more, as large as the window: a planet and its ring in those colours. It gives the glass something to
   bend. A blurred cover, as before, left nothing to see through the glass.
3. **Glass:** thin, little blur, a bright rim. Its edge bends what is behind it in Chrome and Edge only; Safari and Firefox can't draw that and
   show the rim and the sheen. The glass slider under You still sets how frosted it is.
4. **Movement says something:** the ring sways and the ground drifts only while music plays; the next song comes nearer as this one ends; the
   cover sinks back when paused; the bar grows into the full view and back; queue rows glide to their new place.
5. Calm motion, or a device that asks for less movement, stops all of it.
6. Tried in Chrome and WebKit on Linux at 320 to 1920 px. Not tried: a real phone (battery, smoothness) and real covers.

**The parts of a long mix (31 Dec 2026).** The owner asked for the chapters of YouTube mixes on the progress bar.

1. `GET /api/play/chapters/<song>` reads what the nightly mix-detect wrote (`digest/mix-chapters.json`), after asking Navidrome as the listener.
   A part without a real name ("Track 3") gets the one its sound gave it (`mix-found.json`); a mix without chapters shows its recognised parts.
2. The page asks only for songs of six minutes or more, once each.
3. The bar is cut where a part begins. Under it stands the part that plays, also in the small bar in place of the uploader; a press opens the
   list to jump in. Page up and Page down on the slider go from part to part.
4. **Next and Previous still go to another song,** not another part, so they do the same thing everywhere.
5. Pointing at the bar shows the time, and the part, of that spot, for every song.
6. Tried with made-up mixes of 13 and 65 parts. Not tried: a real mix from the owner's library.

**The queue, sorted and with what played (1 Jan 2027).** The first of the list below. The owner also asked to see the song that plays and the
ones already heard in the queue. `static/playerqueue.js` has the dragging and the menu of a song.

1. **One line in time:** the songs that played, the one that plays, Up next, the rest of the list, the station. The queue opens at the song that
   plays; the ones before it stand above, as in Apple Music, and a button says how many there are. The last 50 are kept, 20 after a reload.
2. **A played song pressed plays again,** and the one that was playing comes right after it. It isn't a way back to that moment: what was heard
   in between isn't played twice.
3. **Sorting:** a mouse drags the whole row, a finger the grip, so the list still scrolls. The up and down arrows move the song whose grip has
   the keyboard, and the grip's menu has Move up, Move down, Play next and Add to Up next, so nobody has to drag.
4. **Where a song can go:** anywhere in its own list, or into Up next. Nothing goes from Up next into a playlist or the station, because both are
   filled by something else. A song taken from a playlist into Up next is still part of it when repeat starts over, and switching shuffle off
   brings the playlist's own order back.
5. **"Play last" is called "Add to Up next".** It puts a song behind the others the listener chose, before the rest of the playlist. Behind a playlist
   of 90 songs or an endless station, "last" would promise something else.
6. The length of each song made room for the grip; the queue says how long the rest of the list is.

**The words of the song (1 Jan 2027).** The second of the list below. `sonoweb/wordsweb.py` has the words, `static/playerwords.js` shows them.

1. **From Navidrome,** asked as the listener, and not from Sonomill's own files: Navidrome already reads the .lrc and .txt files Sonomill
   writes, and words inside a music file, so this page shows what every other app shows, and nobody sees words of a song that isn't theirs.
2. **Where:** in the full view, beside the orbit on a wide screen, where the queue stood, and in place of the orbit on a phone. A button
   switches them on, also in the small bar on a computer. The choice stays in this browser. A song without words shows the orbit again.
3. **The line that is sung** is in full ink and stays a little above the middle; a press on a line jumps to it. Who scrolls reads on, and five
   seconds after the last touch the words follow again.
4. **Where nobody sings,** three dots fill up until the next line. Lyrics files often don't mark a break, so a silence of six seconds after a line
   that must be over counts as one.
5. Words without times stand still and say so. Words that AI wrote down say that they can be wrong.
6. Lines, not single words: Sonomill's sources time lines. Navidrome can pass on times of words for files that have them; not used.
7. Tried with made-up words. Not tried: real songs, where a lyrics file can be a second early or late.

**Even loudness (1 Jan 2027).** The third of the list below. `POST /api/play/loud` has the measured gain of up to 50 songs, `player.js` turns them down.

1. Songs are measured each night against -18 LUFS. A page can only lower its volume, so the loud ones come down to **-14 LUFS**, where Spotify and
   YouTube have theirs, and a quieter song stays as it is. At -18 everything would play needlessly soft.
2. **A song that wasn't measured yet** plays as loud as the ones around it do on average. Where nothing is measured, nothing changes.
3. The page asks for the song that plays and the five after it, so a song starts at its own loudness. Only the first one may be a moment late; it
   starts as loud as most songs need, and glides to its own.
4. It starts on, as in the big apps, and has a switch under You. The volume slider stays the listener's.
5. **Not on an iPhone or iPad:** there a page can't set the volume at all, so the switch isn't shown.
6. By song, not by album, because that is what Sonomill measures. A quiet interlude between two loud songs comes out louder than its makers meant.

**The queue on another device (1 Jan 2027).** The sixth of the list below. `sonoweb/handoffweb.py` keeps it, `static/playerelsewhere.js` offers it.

1. **Every device keeps its own queue, and nothing moves by itself.** When the page opens on a device and music played last on another one, a small
   bar says which song, where it was left and on what. "Play here" goes on at that second with everything that comes after it.
2. **The rule for two devices at once:** the one where Play here was pressed last plays. The other hears of it with its next report, at most
   half a minute later, stops, and says where the music went. A device that was paused, or hears of it after two minutes, isn't stopped.
3. Why half a minute and not at once: that would need a line kept open to every page, and the server answers 16 requests at a time.
4. A queue of at most 64 KB goes along: what stands in Up next, the next 150 songs of a playlist and 20 of the station. The page says so when
   a playlist was longer.
5. Not Subsonic's own saved queue (`savePlayQueue`): it has song ids and a second only, no playlist, station or shuffle, and the listener's other
   music app may already keep its own there.
6. Queues are kept for two weeks, ten devices for each listener, and no one else is told.

**Speed (1 Jan 2027).** In the menu of the song, from 0.75 to 2 times, with voices at their own height. It is for one song: the next one plays at
its own speed, so nobody gets a fast song by surprise. The speed stands beside the time while it isn't the normal one.

**Songs kept on the device: not for now (1 Jan 2027).** Looked at again after the rest was built, and left out.

1. An iPhone may delete what a page has stored when the phone runs short or the page isn't used for a week, without asking or saying so. Songs that
   are gone in the tunnel are worse than songs nobody promised.
2. Files are played as they are, about 5 to 30 MB each, so a playlist of 100 songs is one or two gigabytes inside a browser.
3. A page has to be open to fetch them; it can't fill up overnight the way an app does.
4. The apps Sonomill already connects to (Symfonium, AmpSonic and others) do this well from the same library. A page would be a worse copy of it.
   It comes back with the Android app (79g), where a real one is possible.

### On a home screen or a taskbar (79f), as built

2 Jan 2027. The owner asked for what some websites have: opened from the home screen, like an app. The page could already be installed on Android
(84c), but only Android was told. Now `static/install.js` offers it on every device that can, in a card on You and a short one on Home that "Not now"
puts away for good. It works for listeners who only manage their library too.

1. **Windows, Mac and Linux, Chrome or Edge:** the browser's own prompt behind an Install button. **iPhone and iPad:** a page can't ask there, so the card
   shows the three presses. **Safari on a Mac:** its menu. Firefox on a computer doesn't install pages this way and gets no card.
2. **One window.** Started again, from its icon or a shortcut, the open window comes to the front and the music goes on (`launch_handler`).
   Android keeps opening the page as before: it has one window anyway, and a song shared to it that got lost would be worse.
3. **Shortcuts** on the icon: Play my station, Find a song. The station starts by itself only in the installed app, never from a link on a website.
4. **Media keys** already worked, through the same code as a phone's lock screen. New is the song's name on the window and the tab.
5. **The address.** An installed page keeps the one it was added from. At the direct address, or a home address when the admin gave a public one, the
   card leads to the lasting one first (`GET /api/install`).
6. **No service worker:** nobody needs one to install, and the page is of no use without its server.

Checked in Chrome: the manifest has no errors that stop installing, and each card with that device's own name. Not tried: a real iPhone, a real
Android phone, and Windows itself.

### What other players can do, and what comes next here

Read on 31 Dec 2026: [Feishin](https://newreleases.io/project/github/jeffvli/feishin/release/v1.0.0-beta.1),
[Supersonic](https://github.com/dweymouth/supersonic), [Plexamp](https://plex.tv/plexamp/),
[Symfonium](https://support.symfonium.app/t/migrating-from-plexamp/8931) and
[Navidrome's list of apps](https://www.navidrome.org/apps/?platform=windows). They were read about, not tried.

| | Feature | Who has it | Why here |
|---|---|---|---|
| 1 | Put Up next in another order by dragging; "Play last" beside "Play next"; what played before, in the queue | Feishin; most big apps | A queue that can be seen will be sorted next (built 1 Jan 2027) |
| 2 | Words of the song, moving along with it | Most of them | Sonomill already fetches and times lyrics (built 1 Jan 2027) |
| 3 | The same loudness for every song (ReplayGain) | Supersonic, ampcast, Plexamp and many more | Sonomill already writes the numbers. It can only turn songs down, since there is no Web Audio (built 1 Jan 2027) |
| 4 | Chapters of a long mix on the progress bar (built 31 Dec) | None of these pages names it | The owner asked for it, and the chapters are known |
| 5 | Take back "Not for me" | | Missing since the first version (built 1 Jan 2027) |
| 6 | The queue follows the listener to another device | Plexamp's handoff | Often asked for; needs a rule for two devices at once (built 1 Jan 2027) |
| 7 | Songs on the device for a tunnel or a flight | Plexamp, Castafiore, Vibrdrome | Large; browsers may delete it. Not for now, see below |
| 8 | Speed, for long mixes and talk | | Small, but only for some songs (built 1 Jan 2027) |

**Left out, with the reason:**

- **Equalizer, visualizer from the sound, crossfade and true gapless playing** need Web Audio, which stops in the background on an iPhone
  ("Playing" above). Computers alone could have them later, as a second way of playing. Feishin does that.
- **A waveform as the progress bar** (Feishin, Supersonic) means reading every file once. Chapters say more about a long mix.
- **Casting** (Chromecast, DLNA): the speaker would need an address of the song that works without the listener's sign-in.
- **Internet radio and podcasts:** radio is out by the plan, and Navidrome's own page has it.

### Home's rows (79e)

31 Dec 2026. The owner asked for "Made for you" to be split into many rows: playlists, albums, mixes, songs and artists, like the big apps.

**Why more than five rows now.** The limit of five came from one eye tracking study on films, where only the first two rows got real attention.
That speaks for a good order more than for few rows: whoever scrolls on is browsing, and there each row is another way in. So the first rows are the
ones for playing at once, the order never changes, a row with fewer than four things isn't shown, and each row can be hidden from its menu, which
answers the clutter Spotify's listeners complained about.

| | Row | Made from |
|---|---|---|
| 1 | Jump back in | playlists and mixes started here, and the artists and albums played in the last three weeks |
| 2 | Recommended today | 20 songs the station would pick, from five of the listener's tastes in turn, each with its reason |
| 3 | Made for you | Daily mixes and Sonomill's other lists |
| 4 | New from artists you play | Release Radar, only while the listener has it on |
| 5 | More like an artist | songs by others that sound like one of the artists played most lately |
| 6 | Stations for you | three or four artists who sound alike, each a station that starts from all of them |
| 7 | Played lately, New in your library | side by side on a computer |
| 8 | Artists you play most | the last 30 days |
| 9 | Not heard for a while | liked (a heart or five plays) and not played for 60 days |
| 10 | Albums with songs you like | |
| 11 | More like another artist | |
| 12 | Your playlists, Your top mixes | the second counts what was started here, so it needs a few weeks |

**As built,** in `sonoweb/homerows.py` and `static/rows.js`:

1. The picks are made once a day and written down (`home_picks` in the player's database), so Home doesn't change between two looks and needs no sound
   data after a restart. A song stands in one of the picked rows only, and Not for me takes it out of all of them at once.
2. A song pressed in a row plays, and songs like it follow. Play in the row's head plays the row in its order.
3. Home itself never waits for the rows: they are asked for apart (`/api/home/rows`), and the cards of `/api/home` stand there first. In a try with
   invented songs the first answer took 1.8 seconds with 6,000 songs, later ones 0.02.
4. With the player off, Home stays as it was, and none of this is loaded.

**Left out for now:** *today's hits across all listeners* shows other people's plays, so each of them has to say yes first, and a song from somebody else's
library has to be playable: a step of its own **[owner]**. *More like a playlist* and *focus and genre rows* can follow. Music videos stay out.

### One app for playing and managing: the dash's layout

30 Dec 2026. The owner asked for the dash to be laid out like the existing music apps, where the player and the library live in
one place. The colours, cards and wallpaper stay; only the structure changes. **On a computer the places and the playlists stand in a side list on the left** (picked by the owner
the same day, over keeping today's top bar).

**What the existing apps do**

| | Computer | Phone | Settings |
|---|---|---|---|
| Spotify | [Library on the left, what's playing on the right](https://newsroom.spotify.com/?p=23515), both can be resized | Library is a tab | [Behind the profile picture](https://support.spotify.com/us/article/storage-information/) |
| YouTube Music | [Side list](https://9to5google.com/2023/06/15/youtube-music-web-redesign/) with Home, Explore, Library and up to 50 playlists; it folds to icons and remembers that | [Home, Search, Library](https://9to5google.com/2026/11/17/youtube-music-no-samples-tab/) since late 2026 | Not checked |
| Apple Music on the web | Side list with Library and Playlists; [the listener chooses what is in it](https://support.apple.com/guide/music-web/customize-the-sidebar-apdm81dfae8d/1.0/web/1.0) | Not checked | Not checked |

Managing sits next to the thing it manages: Apple's [add and delete](https://support.apple.com/guide/music-web/add-or-delete-music-apdm4cb7b117/web)
are in the item's own menu. Android's guide asks for [three to five places](https://developer.android.com/design/ui/mobile/guides/layout-and-content/layout-and-nav-patterns)
in the bar at the bottom, and a side rail in place of it on big screens. Spotify's side library was also
[disliked](https://community.spotify.com/t5/Your-Library/Desktop-New-Your-Library-sidebar/td-p/5571384/page/39): too narrow to manage in,
a limit on pins, and lists that changed order. So here the side list is only the short way in, Library is also a full page,
and the order is the listener's own.

**Four places, the same with and without the player:** Home, Find, Library, You. Only Mixes changes its name. So switching the
player on or off never moves a page: it adds or takes away the bar, the queue, the play buttons and the station.

- **Home** is for listening. With the player: the station, where you left off, today's songs, mixes, new songs. Without it: the
  cards it has today, with one swapped (in the table).
- **Find** stays as it is: search, paste a link, browse by genre, ask for songs. With the player, a song found can be played.
- **Library** is everything that is yours, and where managing happens. Three things to handle at the top (On the way, New songs to
  try, Where your music comes from), then Lists, Songs, Artists and Albums. A list opens as a page of its own, no longer a small
  window. One **Add music** button holds all the ways in.
- **You** is your numbers and your settings. The number on Library counts only what waits for an answer from the listener.
- **A song's menu** is the same everywhere, on a right click, the three dots, or a long press.
- **The side list** (computers) holds the four places, then playlists and mixes with a + to add one, then the listener's name and the
  Admin link. It folds to icons and remembers that. On a narrow window it starts folded, and phones have the tabs instead.
- **The player bar** is at the bottom on every page: full width on a computer, above the tabs on a phone. The queue opens on the right.

**Where everything goes.** Every card and action of the dash on 30 Dec 2026:

| Today | Then |
|---|---|
| Home: Playing now or last played, Love, Find more like this | Without the player: Home, as now. With it: the bar and the full view do this. What plays in another app shows as one line on Home |
| Home: Your week | Without the player: Home and You. With it: You |
| Home: Made for you | Home, and all of them in Library > Lists |
| Home: On the way | Library, at the top. Without the player also on Home, as now |
| Home: Where your music comes from | Library, at the top. Without the player, New songs to try takes its place on Home |
| Home: look back card, the year's story and its banner | The banner and card stay on Home while they are new. The pages open from You |
| Home: Long YouTube mixes question | Home, once, as now |
| Home: Plays per day, this month, top artists, when you listen, top genres | You, under Your listening |
| Find: search, get it, request an album and its songs, artist's top 10, paste a link, browse by genre | Find, as now |
| Find: On the way | Find, as now. Library's card opens the same list |
| Mixes: your mixes and other playlists | Library > Lists, and the side list on a computer |
| A mix's window: Add to, Keep a copy, Open in Navidrome, Refresh now, More or Less like this | The list's own page: the first two as buttons, the rest behind the three dots on a phone |
| Mixes: Describe a playlist, and your box playlists | Library > Add music. The lists themselves are in Lists |
| Mixes: Release Radar, leave out and take back an artist | Library > New songs to try |
| Mixes: Discovery, Play, Keep, Not for me, take back | Library > New songs to try |
| Mixes: Your taste | You, under Your listening |
| You: source playlists, add and remove, the YouTube and Spotify steps, playlists from a file | Library > Where your music comes from, and Add music |
| You: Preferences | You > What Sonomill picks for you |
| You: Music you play elsewhere, count YouTube plays in a browser | You > Music you play elsewhere |
| You: Appearance | You > Appearance |
| You: Password, two-step sign-in, was it you | You > Sign-in and password |
| You: apps that play as you, sign in with a code, send your plays on | You > Your music apps |
| You: starting picks, pick again, clear them | You > What Sonomill picks for you |
| You: install on this phone, Server settings, Sign out | You |
| The Admin link and, without the admin dashboard, the Requests tab | Beside the listener's name in the side list; on a phone, on You |

New with the player: the switch "Play music on this page", and Songs, Artists and Albums in Library.

**Built, 30 Dec 2026:** Library as a page and a list's own page. The cards that were under your mixes (Release Radar, Discovery, Your
taste, Describe a playlist) still stand under the lists there; the next step gives them their places. Every page has an address
now (`#/library`, `#/list/<id>`), so Back and a reload stay inside Sonomill. A song can be taken out of a playlist of the listener's own,
but not out of a mix or a list that follows a playlist elsewhere, since the next run would put it back.

**As built (30 Dec 2026),** the moves and the side list. `static/shell.js` draws the side list and the Add music menu, `shell.css` says
where things stand, and `home.js` still draws the cards.

1. Library has the three cards on top, each a page of its own (`#/coming`, `#/tryout`, `#/sources`), and `#/describe`.
2. The side list keeps the order picked in Library. From 1200 px it remembers whether it is folded; under that it starts folded each time.
3. Phones have no bar on top any more: the page's title stands there, and the Admin link is on You.
4. You has the groups of the table, with a row of buttons that jump to them.
5. With the player, Home has the station, one line for a song in another app, and the rows (above). Your week is on You.
6. The Requests tab, for servers without the admin dashboard, still stands with the places.

**As built (30 Dec 2026),** Songs, Artists and Albums in Library, with and without the player. `sonoweb/shelf.py` answers, `static/shelf.js` draws.

1. Library has four parts, each with an address: `#/library`, `#/library/songs`, `#/library/artists`, `#/library/albums`. An artist and an
   album have a page (`#/artist/<id>`, `#/album/<id>`). Going from one part to another is the same page, so Back leaves Library.
2. The server asks Navidrome for all songs as the listener, a thousand at a time, keeps them in memory for up to ten minutes (less when
   Navidrome scanned in between), sorts them itself and sends a hundred rows at a time. Artists and albums are made from the same songs, so
   guests on a song have a page too. Songs without an album aren't in Albums.
3. A Navidrome admin may see everyone's library. Here they see their own, and the shared collections they are in.
4. An artist's picture is the cover of their most played song. Navidrome's own artist pictures may have to be fetched from the internet first,
   which could keep a page waiting.
5. With the player, a song pressed in Songs is followed by songs like it, Shuffle all plays the library (about 5,000 songs at most), an artist plays their most played songs first,
   and an album plays in its order.

**Built in this order,** each step working by itself: Library as a page and a list's own page, then what moves from Home and You, then
the computer's layout. Old links and the `/` key keep working. Before it ships, two or three people are asked to find eight things in
it, as in item 78.

### To try on real devices

A locked iPhone for 30 minutes, a pause of 2 minutes and Play on the lock screen, a phone call, Wi-Fi to mobile data in the middle
of a song, Windows media keys while minimised, and three phones on slow links while the page still answers. **[PC]**

Apart, and not part of the player: a Release Radar playlist with a switch (53 has half of it) and a yearly look back.
Music videos and radio stations stay out.

**Size (estimates, 23 Dec):** 79a 5 to 8 pull requests, 79b 1 or 2, 79d and 79e 10 to 18, 79f 1 or 2, 79g 15 to 30.

## Existing tools checked

Feishin and Aonsoku (full players on Navidrome's interface; Feishin's Auto DJ adds similar songs and can already use Sonomill's
picks through the plugin), Navidrome's own page, and [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI) (sound-based lists, already
supported; it publishes no measure of how good its picks are). None reacts to the listener with new songs that aren't in
the library.

## Sources for the player (read 29 Dec 2026)

- Skips: [how often, and what predicts one](https://arxiv.org/pdf/2301.03881), [within how many seconds](https://musicmachinery.com/2014/05/02/the-skip/),
  and [the 2005 test](https://archives.ismir.net/ismir2005/paper/000072.pdf) of comparing with finished and skipped songs.
- Repeats: [Deezer 2024](https://arxiv.org/pdf/2408.16578), [listening again](https://arxiv.org/pdf/2108.02138) and
  [how things wear off](https://www.cs.cornell.edu/~arb/papers/sequences-www2016.pdf).
- Playing: [Media Session](https://developer.mozilla.org/en-US/docs/Web/API/Media_Session_API), [OpenSubsonic](https://opensubsonic.netlify.app/),
  and the source of [WebKit](https://github.com/WebKit/WebKit), [Navidrome](https://github.com/navidrome/navidrome) (GPL-3.0),
  [Feishin](https://github.com/jeffvli/feishin) (GPL-3.0) and [Jellyfin's page](https://github.com/jellyfin/jellyfin-web) (GPL-2.0). They were read
  to learn from; none of their code is used here.
