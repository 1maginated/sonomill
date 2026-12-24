# Contributing to Sonomill

Thanks for helping. Bug reports, fixes, docs and ideas are all welcome. Everyone taking part follows the
[code of conduct](CODE_OF_CONDUCT.md).

## How changes get in

Sonomill's author merges every pull request for now. If the project grows, maintenance may open up to
community maintainers later; that will be announced here when it happens.

- **Small fixes** (a bug, a typo, a doc that is wrong): open a pull request straight away.
- **Anything larger** (a new feature, a new music source, a change to how the library is written): open an issue first and
  describe what you want to do, so nobody spends a weekend on something that can't be merged.
- Planned work and its order are in [docs/ROADMAP.md](docs/ROADMAP.md); check it before starting something larger.
- Please be patient with reviews; this is a spare-time project.

## Ground rules

These keep Sonomill safe to use and safe to publish. A pull request that breaks one will be asked to change.

1. **Look for an existing free tool first.** Sonomill wraps good existing tools (yt-dlp, MusicBrainz, AudioMuse-AI,
   bandcampsync) rather than rebuilding them. Say in the pull request what you checked.
2. **Licenses.** Sonomill is MIT. GPL tools may be used only as separate programs (a subprocess or their own container),
   never imported or copied in.
3. **Switches.** Core features work out of the box. Heavy extras (anything that downloads a model or needs a GPU) are off
   by default, have a switch in `dashboard/config.json` and the dashboard, and download their model only when switched
   on. Everything must still run on a CPU-only machine.
4. **Your music is sacred.** Anything that writes to music files or tags needs a dry run first, a backup, and a way back.
   Navidrome's database is only ever read from a snapshot.
5. **Private by default.** New listening ports bind to 127.0.0.1 unless the user changes `SONO_BIND_IP`. No public sign-up,
   no share links switched on by default.
6. **No secrets, no personal data.** Never commit passwords, tokens, cookies, `.env` files, playlist ids or real
   addresses. CI runs the tests; please also run `gitleaks dir .` before you push if you have it.
7. **Respect the services.** Use yt-dlp as an outside package; never vendor or patch its extractors. Don't work around a
   site's bot checks, DRM or rate limits, and never register an API app whose terms forbid downloading. No commercial
   songs in tests, fixtures or docs.
8. **Player features** that only one app supports (for example AmpSonic) get their own switch under `players`.

## Development setup

```sh
git clone https://github.com/1maginated/sonomill && cd sonomill
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m unittest discover -s tests             # the same command CI runs
```

The tests run in temporary folders with fakes: no network, music or Navidrome needed, and a test that tries to reach a web
address fails. Add a test with every change.
Use `unittest` (the test files share helpers that pytest imports differently).
In a folder your own server runs from, the tests run in a temporary copy without its settings, so they can't change it. The copy
holds the files git knows: `git add` a new test file first.

To try the whole stack, use Docker (`docker compose up -d`, see [INSTALL.md](INSTALL.md)) or
`pipx install .` then `sonomill setup` and `sonomill run`.

## Pull request checklist

New pull requests start from this list ([`.github/pull_request_template.md`](.github/pull_request_template.md)).

- [ ] Tests added or updated, and `python -m unittest discover -s tests` passes
- [ ] New settings have defaults in code, an entry in `config.example.json`, and a line in the docs
- [ ] New jobs are in `schedule.default.json` (and work when their script is missing)
- [ ] No secrets or personal values in the diff
- [ ] The docs (README, INSTALL.md or `site/`) say what changed for users
- [ ] Anything users see has its own file in `changelog.d/` (not an edit to `CHANGELOG.md`; see changelog.d/README.md)

## Reporting bugs

Open an issue with the **Bug report** form. It asks for what you did, what you expected, what happened, your install type (Docker, pipx or Windows tasks),
and the relevant lines from the dashboard's job log. Remove playlist links, usernames and addresses before posting.

Security problems: please follow [SECURITY.md](SECURITY.md) instead of opening a public issue.
