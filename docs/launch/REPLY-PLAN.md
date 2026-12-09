# The first 48 hours after each post

The first two days after a post decide how it goes. The plan below is for the maintainer, who answers every comment
personally. It repeats for each post in [LAUNCH.md](../LAUNCH.md), so space the posts a few days apart.

## Timeline

| When | What to do |
|---|---|
| Before posting | Clear an evening. Open the repo's Issues tab, the post and this page. Check that the latest release installs (INSTALL.md, fresh folder). |
| First 2 hours | Stay on the post. Answer each comment within about 15 minutes: thank, answer, link. Don't edit the post except to fix a broken link (say so in an edit note). |
| Hours 2 to 12 | Check every hour or two. Turn every bug report into a GitHub issue (ask the person to open one, or open it yourself and link it back). |
| Next morning | Read everything again. Sort new issues into bug, docs or idea. Reply to anything you missed overnight. |
| Day 2 | Fix what strangers hit on install first. If anything blocked an install, ship a 0.1.x fix release ([RELEASING.md](../RELEASING.md)) and reply under the original comments that it's fixed, with the release link. |
| End of day 2 | Write down stars, unique visitors (Insights > Traffic, and which sites sent them), and issues opened by strangers. Add the ideas worth keeping to [ROADMAP.md](../ROADMAP.md) under G5. |

## How to reply

- Your own words, every time. Several communities, Hacker News included, remove comments that read as AI-written.
- Answer the question first, then link the doc that has the long version. If the doc doesn't answer it, fix the doc
  after replying.
- Say "good catch, opened #N" for real problems. Don't argue about taste.
- Point to another tool when it fits someone better (ytdl-sub, Lidarr, plain yt-dlp). People remember that.
- Never ask for upvotes or stars, never use a second account, never ask friends to comment.
- If a thread turns hostile, answer the substance once, calmly, and then leave it.

## Questions to expect

The [FAQ](../FAQ.md) holds the long answers. Short versions to reply with, in your own words:

| Question | Short answer | Link |
|---|---|---|
| Isn't downloading from YouTube against their terms / illegal? | It's a library manager for your own playlists on your own server. It runs yt-dlp as a separate program, shares nothing, has no public sign-up, and leaves the call on what you may keep to you and your local law. | [FAQ](../FAQ.md#is-this-legal), [legal notice](../../README.md#legal-notice) |
| Is this AI slop? / Did an AI write this? | Yes, built with a lot of help from Claude, and you said so in the post. Every change went through a PR you read and merged, CI runs the tests on each one, and there was an audit and bug hunt before v0.1.0. The PRs are public. | [FAQ](../FAQ.md#was-it-built-with-ai), [HOW-WE-BUILD](../HOW-WE-BUILD.md) |
| Why not just use yt-dlp / ytdl-sub / Lidarr? | Those are great at getting files. Sonomill keeps the library in step with the playlist and adds tags, lyrics, covers, per-user libraries and mixes from real plays, all around Navidrome. | [FAQ](../FAQ.md#how-is-it-different-from-yt-dlp-ytdl-sub-or-lidarr) |
| What hardware does it need? Does it need a GPU? | 2 cores and 4 GB without the AI extras, no GPU. The extras are off by default. | [Hardware table](../../INSTALL.md#hardware) |
| Does it phone home? | No telemetry or analytics. It talks only to the services you use for your library. | [FAQ](../FAQ.md#does-it-phone-home), [KEYS](../KEYS.md) |
| Raspberry Pi? | Untested so far; the core should run. Ask them to try and open an issue with the result. | [FAQ](../FAQ.md#does-it-work-on-a-raspberry-pi-or-another-arm-board) |
| Spotify? | Planned, not built. SoundCloud and Bandcamp work now. | [FAQ](../FAQ.md#can-it-import-spotify-playlists) |
| Docker or not? | Docker if you can; pipx if you don't want Docker. | [INSTALL](../../INSTALL.md) |
| It failed to install / YouTube says "confirm you're not a bot". | Thank them, ask for the error and their setup, open an issue. For the bot check: export cookies and set `SONO_YTDLP_COOKIES`. | [Troubleshooting](../../INSTALL.md#troubleshooting) |
| Will you add feature X? | Thank them, ask what they'd use it for, and add it to the roadmap if it fits. Don't promise dates. | [ROADMAP](../ROADMAP.md) |

## What counts as a good result

Strangers who install it and open issues matter more than upvotes. One working install by someone you don't know is
worth more than a front-page spot.
