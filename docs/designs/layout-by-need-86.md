# Item 86: the admin and listener pages, laid out by need (plan, 24 Dec 2026)

Read this before moving a page, a tab or a card in the dashboard or on the listener page.

The owner's ask (24 Dec): power and restart at the top of Machines, as part of "a bigger ui overhaul for usability", with
both dashboards looked at the way Settings was (item 78), "to place things intentionally in the ui where people need them
most". The look stays as it is: same components, colours, icons and wording.

**Checked against** `main` at `8934c71`. The pictures are the real pages with demo data, drawn by a print renderer, so
spacing and small details differ a little from a browser.

## The short version

1. **Built, waiting for 0.4.0:** Restart and Stop first on Machines (#442), a listener's playlists first on You (#443),
   an empty Library that says what to do next (#444), and a new admin landing on the setup guide (#447).
2. **Built, the owner's pick:** the Library, System and Listeners menus (#446). Library had 11 tabs in the order they were
   added. Its pages now sit under three headings.
3. **Left alone on purpose:** the admin Home and the listener's Home and Find. They already open with what people come for.

## The rules used

| Rule | Where it's from |
| --- | --- |
| The most used thing comes first and is what opens. Fewer tabs are better | [Nielsen Norman Group on tabs](https://www.nngroup.com/articles/tabs-used-right/) |
| A long side menu is fine if it's planned: the least important goes last, because it can fall below the screen | [Nielsen Norman Group on side menus](https://www.nngroup.com/articles/vertical-nav/) |
| Buttons that can't be undone stand away from harmless ones | [Nielsen Norman Group on risky buttons](https://www.nngroup.com/articles/proximity-consequential-options/) |
| Power sits in the top corner of the system page | [Home Assistant](https://www.home-assistant.io/common-tasks/general/restarting/) puts it at the top right of Settings > System and asks before a restart. [TrueNAS](https://www.truenas.com/docs/scale/25.04/scaleuireference/toptoolbar) has Restart and Shut Down in its top bar |
| Leaving it out costs people time | [Plex](https://www.howtogeek.com/300799/how-to-restart-your-plex-media-server/) has no restart on its web page. [Unraid users](https://forums.unraid.net/topic/125620-gui-based-shutdown-restart) had to ask where theirs is |
| A music home opens with what you were just playing, then what was made for you | [Spotify's Home](https://9to5google.com/2020/03/09/spotify-home-redesign-android-ios-shortcuts/) |
| A choice that stays lives in Settings. A list you work through stays on its page | Item 78, [settings-menu-78.md](settings-menu-78.md) |

**What we don't know:** Sonomill collects no usage data, so "what people need most" is a judgement from these sources and
from what each page can do, not a measurement. Item 78's check (ask two or three people to find eight things) can cover
these pages too.

## What people come to each page for

| Page | They come to | Today | Change |
| --- | --- | --- | --- |
| Home | See if the music is up and what needs them | Opens with exactly that | None |
| Listening | See what's playing | Now playing first | None |
| Library | Check songs and covers that wait for them, follow an artist, make a list | Opens on tagging figures. The four lists that wait for a person are 3rd, 5th, 8th and 11th of 11 tabs | New menu |
| Listeners | See people, answer requests, add someone | Add someone is 4th of 5 | Add someone moves up one |
| System | See what's wrong, restart, check a job | Ask is 2nd, Machines 4th | New order |
| System > Machines | Restart, or see how loaded the server is | Restart in the fourth row | #442 |
| Settings | Item 78 | Item 78 | Not touched here |
| Listener: Home | Go back to their music and mixes | Now playing, their week, mixes, requests on the way | None |
| Listener: Find | Ask for a song | The search field, then what's on the way | None |
| Listener: Mixes | Open a mix, judge Discovery's picks | Mixes, Discovery, taste | None |
| Listener: You | Add or remove a playlist, change what they get | Wallpapers first, playlists after three other cards | #443 |

## Built: Restart and Stop first on Machines (#442)

![Machines before and after](layout-by-need-86/machines.webp)

One card across the top, with the last restart on the left and the two buttons on the right. On a phone the buttons sit
under the words. Stop keeps extra space from Restart, and both still ask first. A server without a Worker gets one line
in place of two empty laptop cards.

**Pushback:** power doesn't go in the header of every page, where TrueNAS has it. On a phone that corner is already
search, alerts and the menu, and a restart is rare. Typing "restart" in the command bar finds it from anywhere.

## Built: a listener's playlists first on You (#443)

![Phones before and after](layout-by-need-86/phones.webp)

The order is playlists, Preferences, Appearance, counting YouTube plays, Taste sources, Password. "Reset my starting
taste" used to sit beside Sign out and cleared the picks without asking. It's now "Clear them", on a card of its own at the
end, and it asks.

## Built: an empty Library says what to do next (#444)

![Empty library before and after](layout-by-need-86/empty.webp)

A new install showed zeros and "n/a". Now the page names the setup step that's left, or offers Sync now once setup is done.

## Built, the owner's pick: the menus (#446)

The owner picked the new menus on 24 Dec 2026, "but keep the theming font wise and stuff the same as it is now". So the
headings are the sidebar's own, the phone list is the existing menu, and the count is the existing badge.

![Menus before and after](layout-by-need-86/menus.webp)

**Library.** Every page stays and keeps its address. They're grouped by what somebody is there to do:

- **Overview** first. It's today's Tagging page under a name that fits it.
- **To check:** Cover review, File check, Recognise, Talk. These lists wait for a person, so they come first.
- **Add and make:** Following, Playlist box, Activity tags.
- **Tidy up:** Covers, Tidy names.
- **Navidrome** moves to System, since it shows how the music server is doing, not songs.

**System:** Health, Machines, Navidrome, Jobs, Backups, Logs, Ask. Health still opens first. Ask goes last: it answers
questions about the other pages, so people try those first.

**Listeners:** People, Requests, Add someone, Collections, Access.

**What it costs:** anyone used to today's order has to look once. Old addresses keep working. On a phone, one
button under the title opens the same list, in place of the row that scrolled sideways.

![The menus as built: light, dark, and the list on a phone](layout-by-need-86/menus-built.webp)

**The other choice** was to keep the menus and change only their order. It's less to relearn, but Library stays one list of
ten names with no hint of which ones wait for somebody.

## Built: a new admin lands on the setup guide (#447)

Found in the owner's Docker test: signing in on a new install opened the admin's own empty music pages, and they had to find
**Admin** first. Now signing in opens Get started until Sonomill has added its first song or the guide is finished or
postponed. Opening the admin address signed out brings them back to it after the sign-in.

## The steps

One pull request each, from `main`, after 0.4.0.

| Step | What | Done when |
| --- | --- | --- |
| **86a** | Restart and Stop first on Machines. **Built**, #442 | An admin sees both without scrolling, on a phone too |
| **86b** | You: playlists first, clearing the picks asks. **Built**, #443 | A phone shows the playlists right under the name |
| **86c** | An empty Library names the next step. **Built**, #444 | A new install shows no "n/a" on Library |
| **86d** | The Library, System and Listeners menus above. **Built**, #446 | Every old address opens the right page (tested) |
| **86e** | The same headings on a phone, and a count beside Requests and Cover review when something waits. **Built**, #446 | Nothing in Library needs sideways scrolling to be found |
| **86g** | A new admin lands on the setup guide after signing in. **Built**, #447 | Get started is the first page after the first sign-in |
| **86f** | Look at all of it in a real browser, phone and desktop, light and dark **[PC]** | Nothing overlaps or runs off the side |
