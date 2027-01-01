# Song identity, versions and web scrobbles

Written 20 Nov 2026 for backlog tasks LST-02, LST-03 and LST-04 (docs/BACKLOG.md). It explains which plays the system can see, when two titles count as the same song, and what happens to each kind of browser listen. The code is the authority: `songid.py`, `ytlistens.py`, `discovery.py` (plan step), `skipdata.py`, `nowplaying_poll.py`, `speed-tiers.py` and `mixlist.py`. The owner answered all open questions on 20 Nov 2026 (section 7).

## 1. Where plays come from, and what each source can see

| Source | File | What it is good for | Blind spots (verified 19–20 Nov 2026) |
|---|---|---|---|
| Navidrome scrobbles | `navidrome.db` table `scrobbles` | completed plays from every client, including AmpSonic | No skips, because a scrobble only fires past the reporting threshold. Offline plays during server downtime were never uploaded (none from 3 to 14 Nov) |
| Now Playing log lines | `digest\nowplaying.jsonl` (`nowplaying-capture.py`) | exact track starts, so skips can be judged | AmpSonic stopped producing them after 30 Oct; only Feishin and the web UI still do |
| getNowPlaying poll (new) | `digest\nowplaying-api.jsonl` (`nowplaying_poll.py`) | starts from every client, AmpSonic included, for every listener (since 21 Nov it signs in as the service admin, which sees every library) | 10 s precision; plays while the poller is off are missed; a song repeated back to back counts once |
| Stream log lines | `digest\streams.jsonl` | which files were fetched from the server | **Not** starts. AmpSonic prefetches (98 of 250 streams came under 10 s apart) and plays most songs from its offline cache, which leaves no stream line. Used only by `discovery.py`, as a weak skip hint |
| Browser (Web Scrobbler) | `digest\youtube-listens.jsonl` (`listen_receiver.py`) | YouTube and SoundCloud listening on the laptop | Free-text titles; the artist is often the uploader; titles split at `\|`; non-music videos are scrobbled too; `duration_ms` is the video length, not how long it was listened to |

**Consequence:** skip-based weighting (daily mixes, Radio, digest, recommend) works only from starts. It was effectively frozen for AmpSonic from 30 Oct until the poller started on 20 Nov. Skip counts before 20 Nov under-represent AmpSonic, so treat the old numbers as Feishin-heavy.

## 2. Kinds of songs in this library

Measured on 2,371 library songs (19 Nov):

| Kind | Count | How identity treats it |
|---|---|---|
| Slowed versions (slowed, ultra or super slowed, daycore) | 727 | own version, tempo family `slowed`; the **tier** comes from the measured speed, never from the word "ultra" or "super" (section 3) |
| Sped up | 63 | own version, tempo `sped` |
| Nightcore | 14 | own version, tempo `nightcore` |
| Remix, rework, bootleg | 278 | own version, tag `remix`; the remixer's name stays in the words |
| Mashups (`A x B`, `×`) | about 500, mixed with collabs | **no tag**: the extra words of the second song make the identity differ by themselves, because `x` also joins collaborating artists |
| Edit, live, acoustic, instrumental, cover, hook only, extended or part N | 128 edits plus a few dozen others | own version, **only when the word is in brackets** (outside brackets they are ordinary title words: *Live Forever*, *Cover Me*) |
| Reverb, bass boosted, 8D | 289 reverb, 19 bass, a few 8D | **own version** (owner, 20 Nov): effects are distinct song types and combine with tempo, so slowed, slowed + 8D and bass boosted + slowed are three different songs |
| Fancy Unicode titles (math bold and similar) | 308 | folded to plain letters first |
| Titles of the form "Artist - Title" | 1,582 | artist words may sit in the title on either side |
| Video mixes of 10 min or more | 33 | still songs to the library, but 34 detected mixes, likely mixes and loops are kept out of the Daily mixes, Radio, Brain Radio and the brain's lists (`mixlist.py`, PL-02) |

## 3. The identity rule (`sonomill/tags/songid.py`)

1. **Fold** the text: Unicode NFKD, case-fold, `_` becomes a space, `×` becomes ` x `. Degree words before a tempo word are dropped ("ultra slowed" becomes "slowed"), because uploaders use them inconsistently; the tier is measured instead (step 2b).
2. **Version key** = tempo family (none, slowed, sped or nightcore), plus structure tags, plus effects (reverb, bass boost, 8D).
   - **2b. Tempo tier (owner, 20 Nov).** One uploader's "super slowed" can be another's "slowed", so the tier comes from the speed factor (original length or tempo divided by the version's). Two versions of the same family are the same tier when their measured speeds are within 0.05. With no measurement, their durations must agree within about 5% or 8 s. If neither is known, the two count as compatible.
   - Speeds come from `digest\song-tiers.json`: `songid.py --tiers`, using a library original or Deezer/iTunes track lengths (17 songs measured before the 20 Nov outage cut the run off). The audio-based `speed-tiers.py` (laptop, 20 Nov) measures each pair directly and proposes the tier boundaries in `digest\speed-tiers.md`.
   - **Adopted 20 Nov (owner):** fixed bands, because the 45 confident audio measurements showed no natural gaps: light 0.86 to 0.97, heavy 0.76 to 0.86, extreme below 0.76 (`songid.TIER_BANDS`). Audio-measured speeds (`digest\speed-tiers.jsonl`, confident pairs) win over length estimates (`songid.load_measured`). 62 library versions carry a speed.
3. **Core words** = title and artist words without noise words (official, video, audio, lyrics, visualizer, 4k, topic, vevo, amv and so on) and without version words.
4. **Same song** when the version keys are equal and each side's title words are at least 80% covered by the other side. Words are weighted by how rare they are in the library, and artist words may fill in.
5. **Artist agreement:** if both sides have artists and neither appears on the other side, the score drops by 30%. A match resting on a single word with no artist agreement is at most "near". This stopped "Monster" by YOASOBI from matching "monster." by fwsatoru.
6. **Outcomes:**
   - `id`: the video id names a library file.
   - `same`: one library song matches.
   - `ambiguous`: several match; one is picked by rule 7.
   - `version`: same words, other version, so a different song.
   - `near`: 55 to 80%, reported only.
   - `none`.
7. **Attribution when several library songs match (owner confirmed 20 Nov):** the exact video id first, then the best score, then the copy with the most plays (since 21 Nov 2026: this listener's own plays, in their own library only), then the oldest file. The other copies are listed as probable library duplicates. On 19 Nov there were 46 such groups, for example *Too Sweet* (lyric video and official video). They are listed for review, never merged automatically.

### 3b. "Do you have this already?" (`sonomill/tags/samesong.py`, 1 Jan 2027)

Find, pasted links, Release Radar and the nightly new songs compare a search result with the library, where both lengths are usually
known and must agree within 3 seconds. They use the version rules above (`songid.version()`) but read the words more simply, because
a library title often carries more than the title: "Artist - Title (feat. Someone) [Official Video]" is the plain song.

- The artist, "feat." and "prod." notes, notes in brackets and endings such as "Official Video" don't count. Other extra words do:
  "Love" is not "Love Story".
- The version must be the same on both sides, also when it stands behind a dash ("Starlight - Live at Rome"). A demo, a cappella,
  piano, orchestral or stripped version, an interlude and a part number ("Pt. 2") count as versions here; plays ignore them.
- Two remixes or covers that name different people are different songs.
- Letters of every script count. A bracket in another alphabet is read as the title once more ("夜に駆ける (Racing into the Night)").

## 4. What happens to each kind of browser listen

| Listen | Example (from the 19 Nov log) | Result |
|---|---|---|
| Video id is a library file | 84 of 193 listens | play credited to that file |
| Same song, other upload or spelling | "I'M A BLACKHOLE (I'm a Star)" vs "Odetari - I'M A BLACKHOLE … [official audio]" | play credited (9 now, against 2 before) |
| Same words, different version | slowed *Do I Wanna Know?* while the library holds the original | not credited; may become a Discovery candidate (owner rule) |
| Clip under 60 s | Blue Lock Twixtor clips, 37–69 s | dropped: not a play, not a candidate |
| Video of 10 min or more | 5 listens | dropped (mix or long-form); PL-02 decides how mixes are handled |
| Non-music by title or channel | "$250,000 Hunger Games In Real Life", "Season 2 Episode 12" | dropped |
| AMV edit (title has both "amv" and "edit", owner rule 20 Nov) | "Tanjiro Kamado [ AMV / EDIT ] - Prblms" | dropped as non-music; Discovery skips such videos; the 7 library tracks with it are kept out of all generated lists (`mixlist.py`, class `amv_edit`) |
| Split title such as "pastel ghost iris ( slowed \| reverb )" | the artist field holds the real title | the words are re-joined, so it matches the right library song or forms one candidate |
| Unknown and repeated (3 or more plays, or 2 days) | "KIRA PLAYA - In Your Arms" 26× | Discovery candidate, one row per song identity |

## 5. Discovery (`discovery.py plan`)

**Since 23 Nov 2026 (Discovery v2, docs/designs/discovery-v2.md):** candidates come from the YouTube Mix radio of each listener's own seed songs (plays of the last 14 days, then stars, then the newest songs in their YouTube playlists); repeated browser listens still go first, and Takeout (played in the last 90 days) and Last.fm similar artists only fill what is left. Artist and title come from `songid.split_title(title, channel)`, which never splits on a " - " inside brackets (shared by Mix rows, `takeout_candidates.py` and `ytlistens.py` candidates). Since 23 Nov about 11:15 AM it also drops invisible characters and leading emoji, and a side that is only version words is a version tag, not a name: "Addiction - Slowed + Reverb | Night Vibes" gives the uploader and "Addiction (Slowed + Reverb)" (it had been artist "​🎧 Addiction", title "Slowed + Reverb"), "Nightcore - Empty" gives "Empty (Nightcore)"; on the 2,626 titles in genre-meta.jsonl, 31 changed, all to this form. Mix rows skip the search-result word list ("mix", "8d", "nightcore" ...) but keep every identity check below. Plain `plan` previews; `plan --apply` writes and lists every skipped candidate with its reason in `plan-<cohort>-skipped.tsv`.

- A candidate is skipped when `songid` says the same song (same version) is in the library, on trial, or cooling down. It is also skipped when the YouTube video found for it is a library song under another upload.
- A different version stays eligible.
- If `songid.py` fails to load, the old exact checks apply.
- **Why:** 6 of the 38 trial songs of cohort 2026-47 were already in the library (for example *Washing Machine Heart*, *Feel Good Inc.*, *Vanished*). On 20 Nov the new check also flags 26 of the 128 Takeout candidates as songs you already have.
- **Implication:** more slowed and sped-up variants of songs you own can now be trialled, which is the owner's rule. If that crowds out new music, the fix is a cap of one variant per song family per cohort (not built).

## 6. Implications to keep in mind

- **Taste signals versus song signals.** Plays of a slowed version still count only for that version's file. Since 20 Nov 2026 a **song family** (`songid.family_map()`: core words without the version; 169 songs in 82 families) links the versions for taste:
  - the brain's "Hidden in your library" skips unplayed versions of a song you already play;
  - Radio rests all versions of a recently played song.
  - Artist and genre affinity already pooled across versions.
- **Versions linked to originals (11 Dec 2026, the owner's tier proposal part 3).** `songid.version_links()` links each
  slowed, sped-up or nightcore library song to its original: same words (score at least 0.80, artist words may fill in),
  no tempo word, the same structure tags (a slowed remix links to the remix) and no effect the version lacks (slowed +
  bass boosted links to the bass boosted upload). Several candidates: `pick()`. A version whose only artist is an
  uploader's channel (a name with no plain song in the library) fails that artist rule, so since 11 Dec it links by
  title instead: exactly the same title words, one artist among the matching originals (two different "Monster"s stay
  apart), and lengths that fit the tempo word when both are known (a slowed copy may not be more than 3% shorter).
  `family_map()` now joins these links with the
  same-words families, and:
  - the daily mixes (`daily-mixes.py pick_tracks`), Radio and the recommendation lanes keep one version of a song
    (`one_per_family()`: the first in draw order, or the best-scored one);
  - a starred version also stars its original in recommendations and the taste layer (`carry_likes()`); a starred
    original does not star its versions;
  - an unplayed version of a song you play is not "hidden in your library" in `recommend.py` either.
  - `python -m sonomill.tags.songid --links` writes `digest\version-links.tsv` (version, original, measured tier).
- **Ultra slowed versus super slowed versus slowed** are told apart by measured speed, not by the words (section 3, step 2b). Until a song has a measurement, only its duration separates tiers. So two unmeasured uploads of different speeds but similar length can still be taken as the same version.
- **Edits.** "(anime edit)" and "(radio edit)" both make an `edit` version. If an anime "edit" usually means the same audio under a video edit, drop `edit` from the bracket tags.
- **Library duplicates** (46 groups) split plays between copies. Cleaning them up is an owner decision that touches files, and it is not part of this work.
- **Precision of skip timing** from the poller is about 10 s. The under-10 s skip bin is therefore partly blind for AmpSonic.

## 7. Owner answers (20 Nov 2026)

- (a) Reverb, bass boosted and 8D are **distinct** versions, and they combine with tempo. Ultra, super and plain "slowed" are **tiers measured from tempo** against the original, not taken from the label.
- (b) The most-played copy gets the credit: **yes**.
- (c) A version-only difference may download: **yes** (the owner's rule). A per-family cap is optional and not built.
- (d) `edit` in brackets is a new version: **yes** (owner, 20 Nov), except a title with both "amv" and "edit", which is an anime video edit and not music.

## 8. How to check it

- `python -m sonomill.tags.songid "<title>" "<artist>"` shows how one title parses.
- `python -m sonomill.tags.songid --report` writes `digest\songid-report.md` and changes nothing else. It covers browser outcomes, version splits, near matches, Discovery overlaps and library duplicates.
- `sonomill script ytlistens.py --no-write` prints counts without writing the candidate file.
- `python -m sonomill.listening.skipdata` shows starts by source.
- `python nowplaying_poll.py` does one poll and prints what is playing.
