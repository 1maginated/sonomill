## What this changes

<!-- In plain words: what changes for people who run Sonomill, and why. Link the issue if there is one (Fixes #123). -->

## How it was tested

<!-- What you ran or checked. For UI changes, add screenshots at phone width (375 px) and desktop, light and dark. -->

## Existing tools checked

<!-- Sonomill wraps existing free tools rather than rebuilding them. Say what you looked at, or "n/a" for a small fix. -->

## Checklist

- [ ] Tests added or updated, and `python -m unittest discover -s tests` passes
- [ ] New settings have defaults in code, an entry in `config.example.json`, and a line in the docs
- [ ] New jobs are in `schedule.default.json` (and work when their script is missing)
- [ ] Heavy extras (models, GPU) are off by default behind a switch, and CPU-only installs still work
- [ ] Anything that writes music files or tags has a dry run, a backup and a way back
- [ ] GPL tools run only as separate programs, never imported or copied in
- [ ] No secrets or personal values in the diff (passwords, tokens, cookies, `.env`, playlist ids, real addresses)
- [ ] The docs (README, INSTALL.md or `site/`) say what changed for users
- [ ] Anything users see has its own file in `changelog.d/` (not an edit to `CHANGELOG.md`; see changelog.d/README.md)

See [CONTRIBUTING.md](../CONTRIBUTING.md) for the full ground rules.
