# Popular here: a hits row that counts only who agrees (roadmap 79j)

31 Dec 2026. A plan; nothing is built. The owner first asked for this on 23 Dec: a row on Home with "today's biggest hits across all users", the one
point where songs cross from one listener's library to another's. On 31 Dec the owner agreed that it counts only listeners who say yes. It belongs to
the rows of the [browser player](browser-player-79.md) (79e).

## In short

- A row on Home, "Popular here", with up to 12 songs that at least two listeners played lately.
- Only plays of listeners who said yes are counted, from that moment on. Everybody can stop at any time.
- It shows songs only: no names, no numbers, no order of rank.
- It appears once four listeners agree. With fewer, the row gives away who played what (below).
- A song the listener has plays. A song they don't have shows **Ask for it**, the same request as in Find.
- The admin's switch starts off. It opens the question; it can't answer it for anybody.

## What crosses from one library to another today

Read in the code on 31 Dec 2026.

| Where | What crosses | Asked first? |
|---|---|---|
| Libraries, search, mixes, plays | Nothing. Each listener has a Navidrome library of their own (`accounts/library.py`), and every read of plays names one user (`tools/lint-userid.py`) | |
| Shared collections (48d) | A folder the admin picks. One that holds listeners' own songs is refused, on purpose | The admin decides |
| Welcome steps, with "Whole server" (the default) | Titles and 30 seconds of songs from every library. The songs picked go straight into the new listener's library, without a request | No |
| The order of those songs | Everybody's plays added up (`catalog.py`) | No |
| "Popular on this server" in Settings > People > New people | Nothing: the switch is there and starts on, but no page reads it | |

Two things follow. **The old switch must not turn this row on,** because it starts on and nobody agreed to it: the pull request that builds the row takes it
out. And [PRIVACY.md](../PRIVACY.md) says that one listener's history never shapes another's mixes, which isn't quite true for the order in a Starter
Mix. That sentence is put right in the same pull request.

## What a small server gives away, even with a yes

Names left out don't help much among people who know each other. A listener knows their own plays, so every song in the row tells them something about
the rest. With a song shown once two people played it:

| Listeners who agree | A song you played yourself | A song you didn't play |
|---|---|---|
| 2 | The other one played it: certain | Can't be in the row |
| 3 | At least one of two others | Both others played it: certain |
| 4 | At least one of three others | At least two of three others |
| 6 | At least one of five others | At least two of five others |

So:

1. **The row needs four listeners who agree.** From four on it never proves by itself that one person played one song. The number is fixed in the code and can't
   be lowered in Settings, because it's part of what people said yes to.
2. **A song needs two different listeners.** Otherwise the row would show one person's own listening. Official statistics in the UK go further and treat
   [counts of 1 and 2](https://analysisfunction.civilservice.gov.uk/policy-store/sdc-for-tables-produced-from-administrative-data/) as unsafe. Three
   would leave the row empty on most home servers.
3. **No numbers and no ranks.** The 12 songs are chosen by how many people played them, then shown in an order drawn for the day.
4. **It changes once a day.** Lists that follow behaviour closely give single people away when somebody watches them change
   ([Calandrino and others, 2011](https://blog.citp.princeton.edu/2011/05/24/you-might-also-privacy-risks-collaborative-filtering/)).

**What none of this stops:** two people who compare what they played, or a guess from taste ("only one of us listens to that"). The question has to say so in
plain words. A row that promised to be anonymous among friends would be untrue.

## How a listener agrees

Plex is the warning. In November 2023 it mailed people [what their friends had watched](https://www.404media.co/plex-users-fear-discover-together-week-in-review-feature-will-leak-porn-habits-to-their-friends-and-family/).
It called that opt-in, but the choices on the page were
[already set to share](https://pcgamer.com/plex-says-controversial-service-that-emails-your-anime-habits-to-your-mates-is-opt-in-actually-pointing-at-a-screen-where-you-still-have-to-turn-it-off)
for whoever clicked through.

**Asked once, on Home,** as a card where the row would stand. Both buttons look the same and neither is chosen beforehand:

> **Popular here**
> See what's played most on this server. Your plays count too, if you join.
> - Only songs are shown, never names or numbers.
> - What you play in your library from now on counts. What you played before doesn't.
> - Few people use this server, so others may guess what you played.
> - You can stop at any time under You.
>
> [Count my plays] [No thanks]

- **No answer is a no,** and so is a choice that can't be read from its file. "No thanks" puts the card away for good.
- **Not in the welcome steps,** where people click through. The card waits until the player has been on for a week, and never stands beside another question.
- **Nobody is asked on a server with fewer than four listeners,** since the row could never appear.
- **The switch stays under You,** in Your listening, with the same words. The row's own menu has "Stop counting my plays" beside "Hide this row", because
  hiding a row isn't the same as leaving.
- **Give and take:** only those who agree see the row, and their plays count only while they can see it. Switching the player off pauses it.

**When somebody stops,** their plays are out at once. The row that was made with them is deleted for everybody, and the next one is made in the morning. That
closes the row for the rest of the day, but nobody can lay the two lists side by side in the same minute. Under four people it stays away. Saying yes again
starts from zero.

**The admin** sees in Settings only "On", or "On, waiting for more listeners to agree". Not who agreed and not how many: a missing yes is nobody's business, the
owner's included. Whoever can open the server's files can read the choice there, as with everything else on it, and PRIVACY.md will say so.

## Songs the listener doesn't have

A song is played with the listener's own login, so one from another library can't be played from their page today. The ways round that:

| | What | For | Against |
|---|---|---|---|
| A | Show only hits the listener has | Smallest; nothing crosses | Nothing new to find, and often under four songs, so no row |
| **B** | **Show the others too, with Ask for it** | Uses the request there is, with the admin's OK and limits. The file is usually on the server already, so nothing is downloaded again | It doesn't play at once |
| C | A shared collection, filled each night | Plays at once; closest to the owner's first words | Collections refuse listeners' own songs today, and that guard would need a hole. The songs show up in Albums and Artists of every app, and go again |
| D | Play it through another listener's login | | Goes round Navidrome's own rules. No |

**Suggested: B,** and C only if people ask for these songs often. Later, 30 seconds of the song as in the welcome steps would help to decide.

**Only public songs cross.** A library can hold a home recording or an unlisted video. A song somebody doesn't have is shown to them only when Find's own
search turns up the same song, once a night and kept for a day. YouTube Music then sees its title and artist, as when somebody types them into Find. The name and
picture come from that search, never from the other library.

## What counts

- **Plays that Navidrome counted** in the last 28 days, from every app, by listeners who agree, after their yes. A song counts once per person and day, so one
  song on repeat isn't a hit.
- **Ranked by how many people played it,** then by on how many days.
- **The same song in two libraries is one song:** by its key first (`core/songkey.py`), then by title, artist and version (`tags/songid.py`). A slowed one isn't
  the original.
- **Left out:** podcasts and talk, anything over 15 minutes, songs on trial from Discovery, and what the listener said Not for me to. A song only counts from people
  who didn't say that.
- **Plays from YouTube or Spotify don't count.** People agree to what they play in their library here, not to everything they listen to.

**Why 28 days and not today.** Two people out of four rarely play the same song on one day. That is a judgement, so it's measured first (below).

## Building it

| | What | |
|---|---|---|
| 1 | **Count first [PC], [owner].** A read-only look at the server that prints four numbers: how many songs two or more listeners share in 7 and in 28 days, now and four weeks ago. No titles, no names, nothing kept | If it's under eight songs in 28 days, stop here |
| 2 | One pull request: the question and the switch, the nightly count, the row, Ask for it, the old switch out, PRIVACY.md | `sonoweb/hits.py`, `homerows.py`, `rows.js` |
| Later | The 30 seconds, and way C if the row is used | |

- **The count reads one person at a time** with `ndread.plays`, and only people who agree. There is no query over everybody, so the check in `tools/lint-userid.py` stays
  as strict as it is.
- **The choice** is kept with the listener's others, as yes or no and since when. **The row** is kept for the server as a list of songs, without who or how often.
- **Settings:** `listener_web.hits`, off, in Settings > People > What people can do. It does nothing while the player is off.

**The count in step 1 is the one exception:** it reads everybody's plays before anybody was asked, as the admin can today. That's why it prints numbers only and is
the owner's to start.

**Tests that have to be there:** a listener without a yes is never read, not only left out; three who agree give no row; a yes doesn't reach back; stopping deletes
the row at once; a song from a private file never crosses; the old switch doesn't turn anything on; no answer to a page holds a name or a number.

**Worth it?** Only with enough people. It costs one pull request, one more question on Home and a new promise to keep. On a server with three listeners it never
shows. That's why the count comes first.

## Decisions for the owner

| | Question | Suggested | Why |
|---|---|---|---|
| 1 | How many people have to agree? | Four | With three, a song you didn't play was played by both others |
| 2 | Songs you don't have | Ask for it | No new way into anybody's library |
| 3 | Who sees the row? | Only those who agree | Nobody looks on without giving |
| 4 | Which days? | The last 28 | Today is nearly always empty on a small server |
| 5 | Where is it asked? | One card on Home, then a switch under You | Welcome steps get clicked through |
| 6 | Start with the count on the server? | Yes | It may show that the row would stand empty |

## Existing tools checked

Plex shares a person's activity by name with friends, which is what this shouldn't do. A search found no hits list across a server's users in Navidrome's own discussions
(one asks for [a year in review](https://github.com/navidrome/navidrome/discussions/2664) for oneself). Its Subsonic interface answers per user. Nothing to reuse.
