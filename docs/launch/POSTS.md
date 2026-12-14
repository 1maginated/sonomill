# Launch post drafts

Drafts for the places in [LAUNCH.md](../LAUNCH.md), written 9 Dec 2026 for a launch around mid-February 2027 and
refreshed 11 Dec 2026 for v0.2.0. The maintainer posts every one personally, from their own account.

**Rewrite these in your own words before posting.** Self-hosting communities, Hacker News and several subreddits now
remove or ban posts and comments that read as AI-written, and r/opensource bans AI-assisted projects outright (October
2026). Use the drafts as a checklist of what to say, then type it the way you would talk. Keep the AI disclosure in.

On the day, before each post:

1. Reread the community's rules and sidebar (they change), and check the current megathread or flair.
2. Make sure the links work: repo, website, the latest release, INSTALL.md.
3. Have an hour free right after posting (see [REPLY-PLAN.md](REPLY-PLAN.md)).
4. Swap the `[numbers]` for current ones: test count (CI's last run on main; 1,300 on 11 Dec), release version
   (v0.2.0 on 11 Dec).
5. Check each feature line against the CHANGELOG: say only what a fresh install does.

Media to attach: `docs/media/sonomill-hero.gif` (800 px, about 1.2 MB). Reddit and Lemmy take a GIF directly; for the
promo video's 15 second loop, use that instead once it exists (LAUNCH.md, "The promo video").

## 1. r/selfhosted, New Project Megathread (a comment)

Standalone project posts get removed there; the weekly New Project Megathread is the place while Sonomill is under about
3 months old (public since 1 Dec 2026, so until about 1 Mar 2027).

> **Sonomill**: turns your YouTube playlists into a tagged library for Navidrome
>
> I had years of music sitting in YouTube playlists and wanted it on my phone, offline, in a normal Subsonic app.
> Sonomill watches the playlists, downloads new songs with yt-dlp, tags them from MusicBrainz, adds lyrics and covers,
> and keeps the folder Navidrome serves in step. When I take a song out of the playlist, it leaves the library too.
>
> Other bits: daily mixes built from what you actually play (it leaves out hour-long mixes and podcasts), a separate
> library for each Navidrome user, SoundCloud and Bandcamp links, nightly restic backups, phone alerts through ntfy, and a
> small admin page. Slowed, sped-up and nightcore uploads get a tag, and the tag says how slowed a song really is,
> measured against the original, because one uploader's "ultra slowed" is another's "slowed". The AI extras (genre
> tagging with a local model, a describe-a-playlist box, lyrics for songs that have none) are off by default and run
> on a CPU if you turn them on.
>
> - Docker Compose, or pipx if you don't want Docker. Windows, Linux or a NAS. 2 cores and 4 GB of RAM without the AI parts.
> - MIT licensed, v[0.2.x], no telemetry. What it does send to music services is listed in docs/PRIVACY.md.
> - I built it with a lot of help from Claude (an AI coding assistant). Every change goes through a pull request that I
>   read and merge, with [number] tests running in CI. Happy to talk about how that went.
> - It's meant for your own playlists on your own server. The README has a legal notice.
>
> Repo: https://github.com/1maginated/sonomill
> Site: https://1maginated.github.io/sonomill/
>
> Feedback on the install guide is the thing I'd most like. If it breaks for you, tell me where.

## 2. r/navidrome (a post)

Title: **I built a companion that turns YouTube playlists into a tagged Navidrome library**

Attach the GIF, or a screenshot of Navidrome and a Subsonic app showing a synced playlist (use demo data or your own
library with nothing private in view).

> I've been running Navidrome for a while, but most of my music lived in YouTube playlists. So I built Sonomill: it
> syncs your playlists into the folder Navidrome serves, with MusicBrainz tags, lyrics and covers, and removes songs you
> drop from the playlist.
>
> The Navidrome side:
>
> - Navidrome logins are the logins. Each user gets their own library and playlists, and Navidrome admins get Sonomill's
>   admin page.
> - An optional Navidrome plugin (Sonomill Bridge) records exact plays and skips from every client, which feed the daily
>   mixes.
> - Daily mixes are written as normal Navidrome playlists, so they show up in AmpSonic, Symfonium, Feishin and the rest.
>   They hold one version of a song, so the original and two slowed copies of it don't all land in the same mix.
> - Slowed, Sped Up and Nightcore go into the Genre field with a measured tier, like "Slowed (Heavy)", so any player
>   can filter them.
> - Anything that changes your files or Navidrome's data runs as a dry run first and keeps a backup.
>
> It runs next to Navidrome with Docker Compose (the compose file starts both) or with pipx. MIT, v[0.2.x], no
> telemetry. I built it with a lot of help from Claude, and I review and merge every change myself.
>
> Repo: https://github.com/1maginated/sonomill
>
> I'd like to hear what you'd want from a tool like this, and whether anything clashes with how you run Navidrome.

Check the Bridge plugin line against the current code before posting (it lives in `navidrome-plugin/`).

## 3. Navidrome community (GitHub Discussions or Discord)

Post in a show-and-tell or general channel only if one exists; don't ask the Navidrome team to promote it. Reuse the
r/navidrome text, shortened to its first paragraph, the Navidrome list and the repo link.

## 4. selfh.st

Submit at https://selfh.st/submit. Short description for the form:

> Sonomill turns YouTube, SoundCloud and Bandcamp playlists into a tagged music library for Navidrome, with daily mixes,
> per-user libraries, backups and alerts. Docker Compose or pipx. MIT.

## 5. Lemmy (selfhosted@lemmy.world)

A post, using the r/selfhosted text with the first line as the title. Lemmy has no megathread rule; check the
community's sidebar on the day.

## 6. Show HN

Post on a weekday morning, US Eastern time, after the Reddit feedback is fixed. HN's guidelines ask for your own words
in comments; write the first comment yourself from the notes below.

Title (80 characters at most, no hype):

> Show HN: Sonomill – turn YouTube playlists into a tagged Navidrome library

URL: https://github.com/1maginated/sonomill (leave the text box empty when you give a URL).

Notes for your first comment, posted right after:

- Why: years of music in YouTube playlists, wanting it offline in a proper player, and existing tools stopped at files
  on disk.
- What it does in one paragraph: sync, MusicBrainz tags, lyrics, covers, Navidrome, daily mixes from real plays.
- One technical detail people will find interesting. Candidates: how songs are matched to MusicBrainz, how mixes leave
  out long mixes and podcasts, how a playlist's removals flow back into the library safely (dry run, backup,
  rollback), or how slowed songs are tiered by measuring their speed against the original (or its 30-second store
  preview) instead of trusting "ultra slowed" in the title.
- AI disclosure, plainly: built with Claude, every change reviewed and merged by you through PRs, [number] tests in CI.
- What you want: install feedback and bug reports.

Don't ask for upvotes anywhere, and don't repost if it doesn't take off.

## 7. awesome-selfhosted (April 2027 or later)

The first release must be over 4 months old. A pull request to `awesome-selfhosted/awesome-selfhosted-data` adding
`software/sonomill.yml`; the description may not use "free", "open-source" or "self-hosted". Draft:

> Turn YouTube, SoundCloud and Bandcamp playlists into a tagged music library for Navidrome, with daily mixes and
> per-user libraries.
