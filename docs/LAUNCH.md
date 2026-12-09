# Launch plan

How to tell people Sonomill exists, written 8 Dec 2026. The owner posts everything personally; nothing here is posted
by an agent. Community rules change, so reread each place's rules on the day you post (the notes below were checked
8 Dec 2026, partly from secondhand summaries).

## When

Launch once, properly, rather than drip it out while things are half done. The order:

1. Finish the gate in [ROADMAP.md](ROADMAP.md) ("Pre-release gate"): dashboards in the new design language, model
   upgrades, mascot, then the PR audit and the find-20-bugs pass.
2. Cut **v0.1.0** ([RELEASING.md](RELEASING.md)). A launch post should point at a release, not at "whatever is on main".
3. Post in the order below, a few days apart, so each wave of questions can be answered and fixed before the next.

**Deadline to watch:** r/selfhosted only takes new projects in its New Project Megathread while the project is under
about 3 months old, counted from its first public appearance. Sonomill went public on 1 Dec 2026, so that window
closes around **1 March 2027**. If the gate slips past mid-February, post there anyway with what works.

## Before the first post

- README top: one short GIF or screenshot of the result (a tagged library in a Subsonic app) before any text.
- A fresh install on a clean machine following INSTALL.md, start to finish, with no hand fixes.
- Issue forms on, and time set aside: the first 24 to 48 hours after each post decide how it goes. Answer every
  comment yourself, in your own words.
- Be upfront that Sonomill was built with AI help (Claude). Self-hosting communities are wary of AI-built projects;
  saying it first, and showing the tests and the reviewed PRs, earns more trust than being caught.
- Keep the framing on **your own playlists into your own library**. Avoid "download anything from YouTube" wording.

Status (9 Dec 2026): the README GIF is in (`docs/media/sonomill-hero.gif`, drawn by `design-system/scripts/readme-hero/`
from demo data), the [FAQ](FAQ.md) answers the common questions, and the drafts and the 48 hour plan are in
[launch/POSTS.md](launch/POSTS.md) and [launch/REPLY-PLAN.md](launch/REPLY-PLAN.md). The pipx install was run from a
clean folder in a cloud machine (stand-in Navidrome, no YouTube); the clean-machine run with a real Navidrome and a real
playlist is still to do by hand before the first post.

## Where, in order

| # | Where | How | Norms that matter |
|---|---|---|---|
| 1 | **r/selfhosted** New Project Megathread | A comment in the current megathread: what it does in two lines, one screenshot or GIF, repo link, "built with AI help". | Standalone self-promotion posts get removed; the megathread is the place. Projects must be usable and documented. Check the sidebar for current flair and AI-project rules. |
| 2 | **r/navidrome** | A normal post: "I built a companion that turns YouTube playlists into a tagged Navidrome library". Screenshots of Navidrome plus a player. | Small, friendly, on topic. This is the core audience, so expect the most useful feedback here. |
| 3 | **Navidrome community** (GitHub Discussions, Discord) | Post in a show-and-tell or general channel, if one exists. | Be a guest: link once, answer questions, don't ask the Navidrome team to promote it. |
| 4 | **selfh.st** | Submit through selfh.st/submit for the weekly newsletter and the apps directory. | Run by one curator, free. You can also write to the curator to be listed in the apps directory. |
| 5 | **Lemmy** (selfhosted@lemmy.world and similar) | Same text as Reddit. | Smaller, but the self-hosting crowd there is active and kind to new projects. |
| 6 | **Hacker News**, Show HN | Title: "Show HN: Sonomill – turn YouTube playlists into a tagged Navidrome library". A first comment saying why you built it. | Must be something people can try now. Neutral title, no hype. Never ask for upvotes, never repost a flop, never post AI-written comments. Weekday morning US Eastern. A long shot; do it after Reddit feedback is fixed. |
| 7 | **awesome-selfhosted** | A pull request to `awesome-selfhosted/awesome-selfhosted-data` adding `software/sonomill.yml`. | The first tagged release must be **over 4 months old**, so v0.1.0 in December means about April 2027. Plain description: no "free", "open-source" or "self-hosted" in it. |

Skip: paid launch sites, Product Hunt (it suits startups, not a self-hosted add-on), and posting the same text to many
subreddits at once (Reddit's spam filter catches it).

## The promo video

The motion-graphics promo is the launch's main visual, not a separate event:

- Finish it before step 1 and cut three versions from one edit: a 60 to 90 second video for the website, README and
  social media; a 15 second loop for the Reddit and Lemmy posts; a silent GIF of the best five seconds for the README.
- Post the full video on social media on launch day, linking the repo, and pin it on the website hero.
- Reuse it later: every release with something visual can get a 10 second clip in its release notes.

## How we'll know it worked

One number each week for the first month: GitHub stars and unique visitors (repo **Insights > Traffic**, which also shows
which site sent them). Search Console shows website visits. Issues opened by strangers are the best sign of real use.
