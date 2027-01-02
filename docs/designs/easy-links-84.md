# Item 84: easy ways for anyone to link their music (research, 23 Dec 2026)

The owner's ask (23 Dec): integrations "the average person will use", for "somebody who's never self-hosted in their life".
Last.fm and ListenBrainz don't pass that test, because most people have neither. This note checks one-click YouTube
listening, sharing a song to Sonomill from a phone, and Shazam. Every idea is judged by two things: does the listener
already have it on their phone or computer, and how many steps does it take?

Nothing is built. The owner decides what is, after 0.4.0.

**Checked against:** Sonomill `main` at `dcc5597`; the source of Web Scrobbler (`767901d`, 17 Dec 2026) and Pano Scrobbler
(`46aad8f`, 18 Dec 2026); the services' own help and developer pages, read 23 Dec 2026. Nothing was tried on a phone.
"Not tried" below marks what that leaves open.

## The short version

| | Pick | Listener sets up, once | Then, per song | Admin | Size |
|---|---|---|---|---|---|
| **A playlist as the inbox** (found on the way) | **Do it first** | 5 steps | YouTube 2 taps, TikTok 1 | nothing | 1 small PR |
| **Share to Sonomill**, Android | **Do it** | 3 taps | 3 taps | an HTTPS address, once | 2 PRs |
| **Share to Sonomill**, iPhone | **Do it, once somebody with an iPhone can help** | 3 steps | 3 taps | the same address | 1 small PR |
| **One-click YouTube listening**, computer | **Do it, through Web Scrobbler** | 4 clicks, nothing to paste (today 7 steps, 2 things to paste) | nothing | nothing extra (today 4 steps per listener, and a second address) | 1 PR here, 1 there |
| YouTube listening, Android phone | **Later**: try an existing app first | about 6 steps | nothing | nothing extra | a guide |
| YouTube listening, iPhone | **Skip**: no app can do it | | | | |
| **Shazam**, by a press | **Comes free** with Share to Sonomill | nothing more | 3 taps | nothing | no PR |
| **Shazam**, by itself | **Later**, through the Spotify copy (52) | about 6 steps, and Apple asks for a subscription | nothing | nothing | no PR, a few lines of help |

Three findings changed the plan:

1. **The easiest inbox already exists.** Sonomill reads a listener's YouTube playlist every few minutes. The YouTube app
   saves a song to a playlist in two taps, and TikTok's "Add Song" button can save to a YouTube Music playlist in one.
2. **A shared TikTok link doesn't say which song it is.** So "press Share in TikTok" can't work well, and TikTok's own
   button is the better way.
3. **An iPhone can't share into a web page,** only into an app or a Shortcut.

## 0. A playlist as the inbox (do it first)

**How it works.** The listener makes one playlist for Sonomill and adds it once on Home > My playlists. After that:

- **YouTube or YouTube Music:** More > Save to playlist > Sonomill
  ([YouTube Music help](https://support.google.com/youtubemusic/answer/7205933)).
- **TikTok:** press **Add Song** next to the song's name under a video. The first time, choose YouTube Music. TikTok
  remembers it and saves every song to a playlist called "TikTok Songs"
  ([TikTok, July 2025](https://newsroom.tiktok.com/tiktok-welcomes-youtube-music?lang=en)). TikTok says people saved more
  than 6 billion songs with this button in a year
  ([April 2026](https://newsroom.tiktok.com/6-billion-tracks-saved-w-tt-add-to-music-app?lang=en)), so it is a habit people
  already have.

**Setup, counted.** Save a song to a new playlist; set the playlist to Unlisted; copy its link; paste it on Home; confirm.
Five steps, once, and the same five for TikTok Songs. The admin does nothing: listeners may add playlists by default.
It needs no HTTPS, no extension, and works on iPhone and Android.

**What to build (84a, one small PR).** A card on the listener page, "Save songs from YouTube and TikTok", with those steps, a
paste box. The reading, the downloading and the paste box exist, and PR 425 (item 52) already makes a playlist that is still
private say so on its card.

**What could break, and the case against it.**

- Five steps is still five, and "Unlisted" is a word people have to find. The card has to show where it is on each phone.
- Unlisted means that anyone with the link can see the playlist.
- Playlist songs don't wait for the admin's OK, but song requests do. That is so today; a card that makes it popular makes
  it matter more. The admin's switch for it ("add playlists yourself") stays.
- Taking a song off the playlist takes it off the listener's list.
- **Not tried:** whether "TikTok Songs" can be set to Unlisted like any playlist, whether a free YouTube Music account is
  enough (TikTok's posts speak of premium services and don't say), and whether the button shows in the listener's country.
  Ten minutes on one phone answers all three, and that comes before the PR.

### 84a as built, the YouTube half (26 Dec 2026)

The YouTube half doesn't depend on the TikTok questions, so it came first. The page says nothing about TikTok.

- **No special playlist.** Any YouTube playlist a listener has added is an inbox already. So there is no second card with a paste
  box of its own: the steps sit in the form of You > Your source playlists, open until there is a YouTube playlist. After that
  they fold away, and a line under the list names the playlist to save songs to.
- **Three steps, not five.** The playlist can be made and set to Unlisted while saving the first song, and pasting and
  confirming happen on the page itself.
- **Private is told at once.** Before the question "Add it?", `sources.YouTubePlaylist.hidden` asks YouTube for the
  playlist's first song, without anybody's cookies. If YouTube hides it, the form says so and where to change it. When
  YouTube is slow, refusing or can't be asked, the playlist is added as before and its card tells the rest.
- **Links as phones share them.** A song opened inside a playlist (`watch?v=...&list=...`, `youtu.be/...?list=...`) counts as
  that playlist. Watch later, Liked videos and Liked music can't be opened by anybody else, so the form says so.
- **Not tried:** real links from both apps, and YouTube's real answer for a private playlist on this path (the cloud can't
  reach YouTube; the words are the ones item 52 already knows). The names of the buttons are from
  [Google's help](https://support.google.com/youtubemusic/answer/7205933) for YouTube Music; YouTube's own page for phones
  couldn't be read, so its steps are the ones to check first.

## 1. One-click YouTube listening

### Today

The listener installs Web Scrobbler, confirms, opens its settings, finds ListenBrainz, chooses "Use local instance", pastes
an address and a token, and reloads YouTube. The admin opens the listener's card, shows the token, copies the message and
sends it, and has to publish the receiver at a second address first ([BROWSER-LISTENS.md](../BROWSER-LISTENS.md)).

### What is possible

**A prefilled link: no.** Web Scrobbler's manifest accepts no messages from web pages and no settings set from outside, and
its code has no link that fills in the address and token.

**A "Connect" button that Web Scrobbler supports: yes, if they accept it.** Web Scrobbler already runs a small script on
every page. A page could say "I am a ListenBrainz-style server, here is my address and token", and Web Scrobbler would ask
"Send your listens to this server?". That helps everyone who runs such a server, not only Sonomill, which is the best
argument for its makers to take it. The listener then has four clicks: Add, confirm, Connect, confirm. Nothing to paste, and
no store listing or YouTube upkeep for us. It is MIT licensed, takes outside pull requests, and asks people to
[talk first](https://github.com/web-scrobbler/web-scrobbler/blob/master/.github/CONTRIBUTING.md) about bigger changes.

**An extension of our own: possible, and the fallback.** The same four clicks:

- *Connecting.* Chrome won't let an extension accept messages from any address a server might have: it
  [refuses such patterns](https://developer.chrome.com/docs/extensions/mv2/manifest/externally-connectable). Instead, the
  listener presses the extension's button while the listener page is open, which gives it access to that one tab
  [without a warning](https://developer.chrome.com/docs/extensions/develop/concepts/activeTab).
- *Permissions.* Only youtube.com and music.youtube.com. That is a smaller ask than Web Scrobbler's every website.
- *Stores.* Chrome takes a [one-time fee](https://developer.chrome.com/docs/webstore/register) (5 USD
  [by this 2026 guide](https://extensionbooster.net/blog/chrome-web-store-developer-registration-fee-2026-guide/); Google's
  page doesn't show the amount). [Edge is free](https://learn.microsoft.com/en-us/microsoft-edge/extensions/publish/create-dev-account).
  Firefox needs the data it collects [declared at install](https://blog.mozilla.org/addons/2025/10/23/data-collection-consent-changes-for-new-firefox-extensions/).
  Safari needs a paid Apple developer account, so leave it out. The owner opens the accounts and accepts their terms.
- *Privacy.* What somebody watches is browsing activity. Chrome's
  [policies](https://developer.chrome.com/docs/webstore/program-policies/policies) allow it for one clear feature, with a
  privacy policy, the narrowest permissions and encrypted sending. Plain `http://` to a home address may not pass.
- *Upkeep.* YouTube changes its pages. Web Scrobbler changed its YouTube code about six times in the past year.
  With our own extension, each of those would be ours to notice, fix and get through every store's review.

### When the server can't be reached

- At home on plain `http://`, the listens arrive only while the browser is on that network. Web Scrobbler keeps the ones
  that failed in a list, to be sent again by hand.
- Chrome now [asks before a page reaches a private address](https://developer.chrome.com/blog/local-network-access). An
  extension is exempt [only with permission for that address](https://groups.google.com/a/chromium.org/g/chromium-extensions/c/pUDh8RiTjJk).
  **Not tried:** Web Scrobbler with a home address in today's Chrome.
- **The better fix is ours.** The listener page can take listens itself, at an address under its own (`/sonomill/listen/`),
  and pass them to the receiver. Then whoever can open the listener page can send listens, and the admin has no second
  address to publish. That helps today's setup too, whose steps item 81 is making easier to find, so it comes first.

### Phones

- **Android.** An app with notification access can see what the YouTube app plays.
  [Pano Scrobbler](https://github.com/kawaiiDango/pano-scrobbler) does this. It is free, open source and kept up, takes a
  custom ListenBrainz-style server, and counts songs that Shazam finds as well. Our receiver already answers the calls it
  makes, by the look of both sources. The catches: it needs an `https://` address, its makers advise against the Play Store
  copy (so people install it from GitHub or F-Droid), and YouTube reports every video, not only music. It would send some
  that aren't songs, without a link to check them by. **Try it with one listener, then write the guide.** Don't build an
  Android app of our own for this.
- **iPhone.** There is no way for one app to see what another plays. Web Scrobbler has a
  [Safari version](https://apps.apple.com/app/web-scrobbler/id6449224218) that covers YouTube in Safari, not the YouTube app,
  and its reviews say it works badly with YouTube. Say plainly that the iPhone's YouTube app can't be counted.
- **Google itself.** Sonomill already reads a Google Takeout file of someone's YouTube history, once. Google's Data
  Portability API could repeat that, but YouTube activity is a
  [restricted permission](https://developers.google.com/data-portability/user-guide/scopes) and
  [needs an outside security review](https://developers.google.com/data-portability/policy). That isn't for a self-hosted
  app. Skip.

### Pick: do it, in two steps

1. The listener page takes listens at its own address (84e, one PR here). The setup message then has one address.
2. Ask Web Scrobbler's makers for the Connect button, with the code ready to offer (84f). The first message is a public post
   in the owner's name, so the owner says yes to its words first. On a no, or no answer in about a month, decide on our own
   extension: 3 to 4 PRs, the store accounts, and the upkeep.

**The case against it.** "One click" is really four, and only on a computer, while many people play YouTube on a phone. If
the Android trial works, it reaches more listening than this does. And Web Scrobbler may say no: a button that any page can show
is something they have to guard, because a bad page could ask for people's listens.

## 2. Share to Sonomill

### What a phone can do

**Android: yes.** A web page that is installed as an app can appear in the Share menu. It works in Chrome, Edge and Samsung
Internet and [not in Firefox or Safari](https://caniuse.com/mdn-manifests_webapp_share_target). The page must be
[installed](https://developer.chrome.com/docs/capabilities/web-apis/web-share-target), and Chrome only installs a page that
is [served over HTTPS](https://web.dev/articles/install-criteria). So it works with Tailscale or a domain, and not with a
plain home address.

**iPhone: not by itself.** The request for this in Safari's engine has been open for years, and this month it still had
[no decision and nobody on it](https://bugs.webkit.org/show_bug.cgi?id=194593). An Apple Shortcut fills the gap: it
shows in the Share menu and opens the listener page with what was shared. It is handed out as a
[link](https://support.apple.com/en-hk/guide/shortcuts/apdf01f8c054/ios) and can
[ask for the server's address](https://support.apple.com/guide/shortcuts/apdf330fd3a0/ios) when it is added. It needs no
token, because the page it opens is already signed in. Making and testing it needs somebody with an iPhone.

### What each app shares, and how the song is found

| Shared from | What arrives | How the song is found |
|---|---|---|
| YouTube, YouTube Music | the video's link | The link is the song |
| Spotify | the song's link | Spotify's public [link preview](https://developer.spotify.com/documentation/embeds/reference/oembed) gives a title and a cover and has no artist field. So the page searches that title and shows the cover beside the results, and the listener picks |
| Apple Music | the song's link | Apple's public [lookup](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/LookupExamples.html) needs no key |
| Shazam | not documented; a link, probably with the song's name in the text | Search the name when it's there, otherwise ask |
| TikTok | a video's link, and no song name | See below |
| Anything else | words | Search the words |

**TikTok.** Its public [link preview](https://developers.tiktok.com/doc/embed-videos) now returns only a player, with no song
name in it. Reading the name off the page would be scraping, which item 52 already ruled out for Spotify. So a shared TikTok
link opens Find with "What's the song called?" and a line about the Add Song button, which does this properly (section 0).
Listening to the video's sound to recognise it means downloading the video, so no.

### Setup, counted

- **Android listener:** open the page's menu, Install, confirm: three taps. Per song: Share, Sonomill, Get it.
- **iPhone listener:** open the Shortcut's link, add it, paste the server's address: three steps, and one "Allow" the first
  time. Per song: Share, Sonomill, Get it.
- **Admin:** nothing, if the listener page already has an HTTPS address. If not, the setup in
  [EXPOSURE.md](../EXPOSURE.md), once. That is the hard part for a beginner, and Get started should say what it unlocks.

### Pick: do it, in three PRs

1. **84b. Paste a link in Find.** Paste any of the links above, or words, and get the matching songs, each with Get it. It is
   useful alone, on every phone and without HTTPS, and the next two only open it with the box filled in. **Built** 24 Dec;
   see "84b as built" below.
2. **84c. The listener page installs as an app on Android,** and takes shares. **Built** 25 Dec; see "84c as built" below.
3. **84d. The iPhone Shortcut.** iPhone Shortcuts are already an idea on the roadmap (item 80); this is one more of them, so
   they are built together, once somebody can test it.

**Rules for the build.** A share never requests by itself. The page fills in the box and the listener presses Get it, because
any website could open the same address. Quotas and the admin's OK work as for any request. Somebody who is signed out (after
72 hours by default) signs in and still finds the song waiting. Shared text stays out of the logs. `docs/PRIVACY.md` lists
that Spotify or Apple sees the one link.

**The case against it.** The playlist inbox needs fewer taps per song, and no HTTPS. Share earns its place only for Spotify,
Apple Music and Shazam, and for people who don't want to touch a playlist. If the owner's listeners mostly use YouTube and
TikTok, 84a and 84b are enough, and 84c can wait.

**What could break.** Spotify's or Apple's preview goes away, or its terms (to be read before building) don't allow this use:
the box still takes words. The search finds the wrong version: that is why there is a press.

### 84c as built (25 Dec 2026)

`sonoweb/static/app.webmanifest` makes the page installable and names it as a share target; `static/share.js` reads what was
shared. No service worker: Chrome doesn't ask for one, and an offline copy of the page would be of no use.

- **Where it is offered.** On You, "Sonomill on this phone" with an Install button. It shows only when the phone's browser says
  that it can install the page: Android, over HTTPS, in Chrome, Edge or Samsung Internet, and not installed yet.
- **What a share does.** Android opens the page with the words in its address (`?share-text=...`). They go into Find's box, the
  same search as for a pasted link runs, and the address is cleaned. Nothing is requested until the listener presses it.
  Somebody signed out signs in first, and a new listener finishes the welcome steps first; the song waits.
- **One request to the server holds the shared words**, the one that opens the page. Sonomill keeps no log of requests; a
  proxy in front of it may. Avoiding that would take a service worker.
- **The installed app stays at the address it was installed from.** In the browser, a page opened at the Funnel address moves
  to the direct one when that answers, so the app is usually installed from the direct address, and then doesn't open while
  that is down. The page in the browser still does, at the usual link. To install from the Funnel address, open the link with
  `?funnel` at the end first.

**Since 2 Jan 2027** the offer is in `static/install.js`, on Home too, for iPhones and computers as well, and it leads to the lasting address by itself
("79f as built" in [browser-player-79.md](browser-player-79.md)).

Not tried on a phone yet: installing it, the look of the icon, and what each app really shares (Shazam's text above all).

### 84b as built (24 Dec 2026)

`sonoweb/songlink.py` takes the song's id out of the link and never opens the address. What changed from the plan above:

- **Spotify's link preview isn't used.** Its [developer terms](https://developer.spotify.com/terms) (IV.2.5) and
  [policy](https://developer.spotify.com/policy) (III.5, III.9) don't let what Spotify answers be taken to another service,
  and finding the song on YouTube is that. MusicBrainz is open data, Sonomill talks to it already, and it lists Spotify
  links for many songs, with the artist and the length, which the preview doesn't give. When it doesn't have the link, the
  page asks for the song and artist. **Not measured:** how often that happens. In
  [one test](https://community.metabrainz.org/t/improving-spotify-export-coverage-via-musicbrainz-url-relationships/814649)
  it had 10 of the 11 songs that a search by name had missed.
- **Odesli (song.link), which turned any link into every other, is gone:** its public API was
  [switched off in 2026](https://songport.link/blog/odesli-api-alternative).
- **Shazam** shares "I used Shazam to discover X by Y" with the link, so those words are used where the link has no
  Apple song number in it. The name in the link is the last resort, and then the listener picks from a list.
- **Apple:** only the names and the length are used, never covers or previews, which Apple keeps for pages that sell the song.
- **A YouTube link** gives that very video. A Short, a live stream, a playlist or an album says what to do instead.
- **Wikidata is the second list for Spotify links (84h, 25 Dec 2026).** Two of four real links weren't in MusicBrainz.
  Wikidata keeps a "Spotify track ID" (P2207) on songs, its data is [free for any use (CC0)](https://www.wikidata.org/wiki/Wikidata:Data_access),
  no key is needed, and its search [finds an entry by such an id](https://www.mediawiki.org/wiki/Help:WikibaseCirrusSearch).
  It is asked only when MusicBrainz doesn't have the link or doesn't answer. An entry can cover a song many people have
  sung: when it doesn't say whose version the link is, the page shows "Songs that fit" and marks none as the one.
  **Not measured:** how many more links it finds. It mostly has well-known songs, which MusicBrainz often has too, so expect
  a small gain; most of the help is the button that leads to typing the name. Looked at and left out: ListenBrainz's
  documented lookups take a name or its own ids, never a Spotify link.
- **Not tried:** real answers from the four services. This was built without access to them, against their documentation, so
  one link of each kind gets a try on a real server, with `python -m sonoweb.songlink "<link>"` **[PC]**.

## 3. Shazam

**What Shazam allows today**

- **It has no public way for another program to read someone's songs.** Its
  [help](https://support.apple.com/en-al/guide/shazam/toc) lists syncing, sharing and Shortcuts, and no export.
- **It can keep a playlist called "My Shazam Tracks"** up to date in
  [Spotify or Apple Music](https://support.apple.com/en-gb/108933). On Android, Apple says you
  [must be a subscriber](https://support.apple.com/guide/shazam/deve025522b3/web) of the service. YouTube Music is there to
  open a song in; no syncing to it is described.
- **The CSV download looks gone.** Many guides point to a "Download CSV" on Shazam's site. One that
  [checked on 11 November 2026](https://tunecraft.music/blog/export-shazam-history) found the page gone. What is left is a
  data request that can take up to 30 days. This wasn't checked with a real account.
- **Shortcuts can identify a song** on an [iPhone](https://support.apple.com/guide/shazam/deve5143aaf5/web), also with a
  double tap on its back.

**Picks**

- **By a press: comes free.** In Shazam, Share > Sonomill > Get it, once 84c or 84d is there.
- **By itself: later, through the Spotify copy.** Shazam keeps "My Shazam Tracks" in Spotify, and item 52's way of following a
  Spotify playlist (PR 425: a free service, Soundiiz, copies it to YouTube Music, and Sonomill reads the copy) works for that
  playlist as for any other. Soundiiz
  [describes the same thing](https://support.soundiiz.com/hc/en-us/articles/360022265854-How-to-Export-Your-Shazam-Library-to-Spotify-or-Another-Service).
  That is two steps in Shazam and four in 52, and no code. But a song passes through three companies before it arrives, and
  the free plan keeps one playlist of 200 songs in step, which most people would rather spend on their main playlist. So: a few
  lines in the guide once 52 has been tried with a real account, not a feature we promise.
- **By itself on Android, maybe sooner.** Pano Scrobbler reports the songs Shazam finds. A listen isn't a request, so they
  would shape the listener's taste and not be added. Look at it in the same trial as 84g.
- **Skip:** Apple Music's playlist (99 USD a year for a developer account) and Shazam's own kit for apps, which needs an app.

**The case against waiting.** Shazam fits "the average person" better than anything else here, and this answer leaves the
automatic part to a chain of other services. But the only other ways are scraping it or building an app, and one press is
close enough to find out whether anybody uses it.

## Order, and what it costs

| Step | What | Size | Waits for |
|---|---|---|---|
| 84a | Card: save songs from YouTube and TikTok | 1 small PR | the ten-minute phone check |
| 84b | Paste a link in Find | 1 PR | |
| 84c | Install the listener page on Android, and share to it | 1 PR | 84b, a phone, HTTPS |
| 84d | iPhone Shortcut | 1 small PR | 84b, somebody with an iPhone |
| 84e | The listener page takes listens at its own address | 1 PR | |
| 84f | Connect button in Web Scrobbler | 1 PR there, 1 small one here | 84e, the owner's yes to the public post |
| 84g | Android phone listening with Pano Scrobbler | a trial, then a guide | 84e, HTTPS |

About seven PRs, all small or medium. 84a and 84b alone cover YouTube, TikTok, Spotify and Apple Music on every phone, with
no HTTPS and nothing for the admin to do.

## Questions for the owner

1. Build 84a and 84b first after 0.4.0?
2. Should songs from a listener's own playlist keep skipping the admin's OK once this card makes it easy? The plan keeps it
   as it is today.
3. For 84f: is a public message to Web Scrobbler's makers in your name OK, once you have seen its words?
