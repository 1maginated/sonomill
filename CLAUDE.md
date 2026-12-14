# Sonomill: notes for Claude and other coding agents

Sonomill turns YouTube, SoundCloud and Bandcamp into a clean, tagged Navidrome library, with a listener page,
an Admin tab and local AI extras. MIT licensed; GPL tools run as separate programs.

Read before changing anything:
- [`docs/HOW-WE-BUILD.md`](docs/HOW-WE-BUILD.md): how every change is planned, built, designed and verified, and
  which skills to use.
- [`docs/ROADMAP.md`](docs/ROADMAP.md): what to work on, by phase, and how each item must be built.
- [`design-system/DESIGN.md`](design-system/DESIGN.md) first, then [`dashboard/DESIGN.md`](dashboard/DESIGN.md) and
  [`design-system/`](design-system/README.md): UI rules and tokens.
- [`INSTALL.md`](INSTALL.md): how a fresh install works.

Test command (what CI runs): `python -m unittest discover -s tests`

Rules:
- Plan before code for anything bigger than a one-file fix; tests first for bugs.
- Every UI change uses a web design skill and is checked in a browser at 375 px and desktop, light and dark.
- Research existing free tools before building in-house.
- Heavy features are switches; their models download only when switched on. CPU-only installs must work.
- Raw colours live only in token files. Never put the brand colour in app chrome.
- Never start Docker from an agent shell.
- Backup copies (`*.bak-*`) never go inside served folders (`site/`, `dashboard/static/`, `sonoweb/static/`).
- Never commit secrets, keys, router or personal data. The owner reviews and merges every PR.
