# Item 65: onboarding review (report, 20 Dec 2026)

The owner's notes on 20 Dec asked to "evaluate the new current feature set and direction against the current user and
admin onboarding". This report goes through the admin's **Get started** guide (`admin_setup.py`, plan in
[admin-onboarding.md](admin-onboarding.md)) and the listener's **first login** (`sonoweb/onboarding.py` and the `onb`
view in `sonoweb/static/app.js`) against what Sonomill does today. Each finding has one fix, and each fix goes on its own
PR. The roadmap item is 65 in [../ROADMAP.md](../ROADMAP.md), done together with 66 (dashboard audit).

How it was checked: the code on `main` after PRs 301 to 303, plus PR 305 (Settings > Startup), which adds a "Start with
this PC" step. A real fresh install on Windows and Linux is still **[PC]**, after the weekly reset.

## The rule used

Keep a first-run step only when it needs a real choice or a key. Everything else is a tool that is there when it's
needed, so it belongs in Settings or its own page, not in Get started. Drop steps for features that moved or went.

## Admin: Get started today

| Step | Kind | Opens | Still right? |
| --- | --- | --- | --- |
| This is me | required | People | Yes |
| Music folder | required | Storage & backups | Yes |
| Your first playlist | required | People | **No for an existing library** (finding A1) |
| First sync | required | Schedule | Yes; done as soon as the folder holds songs |
| Start with this PC (PR 305) | recommended | Startup | Yes, matches 64 step 2 |
| Backups | recommended | Storage & backups | Yes (owner's 15 Dec pick) |
| Phone alerts | recommended | Alerts | Yes |
| MusicBrainz contact | recommended | Services & keys | Yes; the keys Test (61) is on the same page |
| Your phone | recommended | Connections | Yes |
| Songs you already have | recommended | Tagging | Yes, the 48c switch, off by default (owner, 17 Dec) |
| Tidy file names | recommended | Tidy names | Yes, offered only after the 48c switch is on (48g) |
| Listen away from home | later | Connections | Yes |
| AI extras | later | AI models | Text is out of date (finding A3) |
| A second computer | later | Worker | Yes |
| Updates | later | Updates | Yes |
| Invite listeners | later | Add someone | Yes |

Every step's link opens a page and tab that exists today (`dashboard/static/app/js/pages.js`).

### A1. An admin who already has music can't finish setup, and the guide never opens for them

Sonomill is now "an all-in-one Navidrome companion, with a section for people who already have music" (owner, 16 Dec).
Two parts of Get started still assume every install starts from a YouTube playlist:

- **Your first playlist** is required. An admin who only brought their own library has no playlist link, so the step
  stays "No playlist link yet." and setup never counts as done.
- The guide opens by itself only on a new install, and `is_new()` treats any song in the music folder as "not new". A
  fresh install pointed at an existing library therefore never opens Get started at all, which is exactly the admin
  who needs the 48c choice most.

**Fix (one PR, after 305 merges, since both change `admin_setup.py`):** the playlist step is required only while the music
folder holds no songs; with songs already there it becomes recommended, reads "Optional: Sonomill can also add songs
from a YouTube playlist", and First sync is done. `is_new()` counts only songs in Sonomill's own folders
(`sonomill.tags.ownership.folders()`), so songs the admin brought don't hide the guide. Tests for both.

### A2. Choices that need a key, missing from Get started

These arrived after the guide and each needs an address or a key, so each gets a **later** line that links its page:

- **Get albums with Lidarr** (54): Lidarr's address and API key, then the switch on Library > Following.
- **Hosted AI and cloud covers** (58, 61, 63): folded into the AI extras line below rather than a step of their own,
  since all of them are AI services with a key.

Left out on purpose, because they are tools and not choices: File check (48f), Following artists by itself (53), Cover
review (62), Recognise, Activity tags. ListenBrainz and Last.fm are per listener, so they belong to the listener's first
login (L1), not the admin's.

**Fix (one PR, after A1):** a later step "Get albums with Lidarr" that opens Library > Following and is done once Lidarr
is set up there.

### A3. "AI extras" names the old set of AI features

The line says "Genre tags, the playlist box and AI covers. Off until you switch them on." Cover pictures from the cloud
(58) and a hosted AI key (61) now sit beside the local models, and 63 turns Settings > AI models into one list of AI
services. **Fix (with 63's first PR):** the line says "Genre tags, the playlist box, the Ask box and covers, on this PC,
on a second computer or with a hosted key. Nothing is sent anywhere until you add a service." and keeps linking AI
models, which is where 63 puts the list.

## Listener: first login today

Genres the server has, then artists, then about 10 keep-or-skip previews, then a Starter Mix; every step can be skipped
and "Redo my starting picks" is on the You page. Separately, Home asks each listener once where long YouTube mixes go
(48i, default "mixes list only" as the owner picked on 18 Dec). Both still match what exists.

### L1. Listening history isn't offered at first login

Since 15 to 18 Dec a listener can bring their own history on **You > Taste sources**: a public Last.fm, ListenBrainz or
MyAnimeList name, a YouTube watch-history file, or a Spotify data download (42a, 42b, 42e). That is the strongest signal a
new listener can give, and on a new or small server (where first login falls back to a fixed genre list and online
artists) it's the only real one. First login never mentions it, so a new listener only finds it by chance.

**Fix (one PR, can go now; it touches only the listener page):** after the artists step, an optional "Bring your
listening history" step. It takes a Last.fm or ListenBrainz name right there (the same `/api/me/taste` connect the You page
uses) and says the YouTube and Spotify files can be added later on You > Taste sources. Skip moves on as before.

### Checked and fine

- Long YouTube mixes: asked once on Home, which is the listener's first visit to their own page (owner, 18 Dec).
- Shared collections (48d): the admin picks the people, so a listener has nothing to choose at first login.
- Password self-reset (27): the "Was it you?" question shows after sign-in, not as a setup step.

## Order of the fixes

1. L1, listener history step (now).
2. A1, existing library (after 305 merges).
3. A2, Lidarr later step (after A1).
4. A3, AI extras line (with 63).
5. **[PC]** after the reset: a fresh install on Windows and on Linux, once as a new admin with an empty folder and once
   pointed at an existing library, then a new listener's first login, to confirm no dead end.
