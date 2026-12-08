# Changelog

What changed in each Sonomill release, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and versions follow [Semantic Versioning](https://semver.org/). How to cut a release: [docs/RELEASING.md](docs/RELEASING.md).

Add a line under **Unreleased** in every PR that changes what an installer or listener sees. Write it for them, not for
developers: "Covers: AI-grown edges no longer show a white border", not "fix cover_ai.py pad bug".

## [Unreleased]

Everything since the repository went public on 1 Dec 2026. This becomes **0.1.0**, the first release.

### Added
- Install with Docker Compose or pipx, with a built-in scheduler that replaces the Windows tasks (#1, #2).
- YouTube playlist sync into a tagged Navidrome library; SoundCloud and Bandcamp links with a quarantine folder and
  optional nightly auto-promote (#2).
- Several listeners, each with their own Navidrome account, library, playlists and daily mixes.
- Taste layer: this week's listening weighed against months of it, with a "New in your rotation" mix (#2).
- Listener page with Navidrome logins: onboarding, song search, requests, a Home tab with stats, and an Admin tab for
  Navidrome admins (#2, #21).
- Playlist box: describe a playlist in words and get one from your own library, using AudioMuse-AI (off by default).
- Covers: admin settings for turning video thumbnails into square covers, smart crop, optional AI outpainting and a text
  check for lyric cards (#6, #7, #10, #12, #15); a cover audit page to flag bad covers (#23).
- Admin > Settings > Services & keys, so each install uses its own API keys and contact email (#5).
- Nightly encrypted backups with restic, health alerts and an outside check-in (#13).
- Sonomill Worker: an optional second computer (laptop or desktop) for the AI jobs, with rules, pause, active hours and
  a Settings > Worker screen (#25, #53, #54, #57, #63, #66).
- Read-only Ask box in the Admin dashboard, replacing the old prompt box (#55, #58).
- Design system with the orbit-note logo, and a website at https://1maginated.github.io/sonomill/ (#9, #56, #59, #60, #67).
- Community files: code of conduct, issue forms, PR template, security policy (#64).

### Changed
- Gym labels are opt-in and set per install (#24).
- Local model picks updated from the server's model audit (#52).

### Fixed
- 20 fresh-install and setup usability bugs (#27, #29), config races (#28), and 13 findings from the post-merge audit (#30).
- Docker installs no longer say "Music is down": Server health checks Navidrome and the AI server at the addresses this
  install uses, not 127.0.0.1.
- Fresh installs no longer open on alerts for things they never set up: Immich, FreeLLMAPI, Caddy, a Worker laptop, or a
  missing docker command. Extra services to watch go in config.json `health_services`.
- Listener page: the current tab's label stays readable under the mouse and after a tap on a phone.
- Listener page: an admin whose login is not a listener no longer waits forever on You; the Appearance card shows.
- Admin tab: Today no longer asks for or links to the hidden To do list.
- System > Jobs shows the built-in scheduler's status instead of waiting forever on "Reading Task Scheduler".
- Sonomill Worker: "pause for fullscreen apps and games" now works (the Worker reports Windows' fullscreen state).
- Clearer health texts: no Navidrome backup yet, and the system disk is named "/" off Windows.
- Worker setup guide: the example uses the default agent port 8189.

### Security
- Fixes SEC-01 to SEC-10 from the 7 Dec security audit (#35).
