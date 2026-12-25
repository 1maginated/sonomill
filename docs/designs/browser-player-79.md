# A browser player, gated by a listening test (roadmap 79)

23 Dec 2026. The owner asked for a player of Sonomill's own, with a home screen like the big music apps, and agreed to a
listening test first. Planned for after 0.4.0. **No player code before the test passes.**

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

Stop means no player. The fixes in 79a stay, since Discovery, Radio and Instant Mix gain from them anyway.

### The case against this test

- **It rates songs, not a station.** Order, variety and an old favourite at the right moment aren't in it.
- **First listens undersell songs that grow.** In [one study](https://pmc.ncbi.nlm.nih.gov/articles/PMC5374342) liking kept rising over 28 plays.
- **Frozen lists take away YouTube's live reaction**, which helps Sonomill's side.
- **Sonomill's new songs start from YouTube's public Mixes**, so this tests how well it chooses from them, not whether it could
  replace YouTube.
- **20 points is a wide margin.** A tighter one, 15 points, needs about 200 songs and four hours or more.

So a pass doesn't approve the whole player. It approves the station, and real use decides the rest.

## 79d to 79g. The player

- **79d. The station.** One page, one button, endless play: known songs and new ones in a balance the listener can move, old
  favourites timed by how recently and how often they were played, and "Not for me", "More like this" and skips changing the next
  songs. It has to work with the screen off and keep a sign-in. **Second gate:** after four weeks, it goes on only if the listener chose it on at least half of the days
  they played music at the computer.
- **79e. Home.** Rows on the same page: recommended today, recently played, mixes, stations, more like a song or artist, new in
  the library, and recent playlists. Most of the data is there already. Hits across everyone on the server need each listener's yes.
- **79f. Windows.** The same page installed from the browser, with the media keys.
- **79g. Android [owner].** Only after 79f, and only if the player is used daily. It opens again the "phone app of its own" in 57.

Apart, and not part of the player: a Release Radar playlist with a switch (53 has half of it) and a yearly look back.
Music videos and radio stations stay out.

**Size (estimates):** 79a 5 to 8 pull requests, 79b 1 or 2, 79d and 79e 10 to 18, 79f 1 or 2, 79g 15 to 30.

## Existing tools checked

Feishin and Aonsoku (full players on Navidrome's interface; Feishin's Auto DJ adds similar songs and can already use Sonomill's
picks through the plugin), Navidrome's own page, and [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI) (sound-based lists, already
supported; it publishes no measure of how good its picks are). None reacts to the listener with new songs that aren't in
the library.
