# Releasing Sonomill

A **release** is a named snapshot of `main` that people can install and come back to. Until now, installing meant "whatever
is on `main` today". A release says "this exact code was tested together, here is what changed, and here is its number".

## The words

- **Version number** (`0.1.0`). Sonomill uses [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.
  - **PATCH** (`0.1.0` to `0.1.1`): bug fixes only. Safe to update without reading anything.
  - **MINOR** (`0.1.1` to `0.2.0`): new features. While the first number is `0`, a minor release may also change settings
    or behaviour; the changelog says what to do.
  - **MAJOR** (`1.0.0`): we promise the settings and install steps stay stable, and anything that breaks them gets a new
    major number. Move to `1.0.0` when a fresh install on Windows, Linux and Docker has worked for a while without
    hand fixes.
- **Tag** (`v0.1.0`). A git label pinned to one commit. It never moves.
- **Changelog** ([`CHANGELOG.md`](../CHANGELOG.md)). The running list of changes, written for installers. Every PR that
  changes what someone sees adds one small file in [`changelog.d/`](../changelog.d/README.md); the release PR folds
  them into **Unreleased**.
- **Release notes**. The changelog section for one version. They appear on the GitHub Releases page, with GitHub's own
  list of merged PRs added below.
- **GitHub Release**. The page at `github.com/1maginated/sonomill/releases` that shows the tag, the notes and the
  downloadable files (the pip package). People who click "Watch > Custom > Releases" get an email for each one.

## How people install a release

- Docker: `git clone --branch v0.1.0 https://github.com/1maginated/sonomill` (or `git checkout v0.1.0` in a clone).
- pipx: `pipx install git+https://github.com/1maginated/sonomill@v0.1.0`, or the `.whl` file attached to the Release.
- Following `main` still works for people who want the newest code.

## How to cut a release (about 5 minutes)

1. **Prepare** (or ask a Claude thread: "prepare release 0.1.0"). One PR that:
   - sets `__version__` in `sonomill/__init__.py` to the new number;
   - sets `softwareVersion` in the website's structured data (`site/index.html`) to the same number (a test checks it);
   - runs `python tools/changelog.py --collect`, which moves every file in `changelog.d/` into **Unreleased** in
     `CHANGELOG.md` and deletes them (read the result and tidy the wording if needed);
   - renames `## [Unreleased]` in `CHANGELOG.md` to `## [0.1.0] - YYYY-MM-DD` (today's date), and adds a new empty
     `## [Unreleased]` above it;
   - lists anything an upgrader must do (a new setting, a changed port) at the top of that section.
2. **Merge** that PR when its tests pass.
3. **Run the release**: on GitHub open **Actions > Release > Run workflow**, keep the branch on `main`, type the version
   (`0.1.0`, no `v`), press **Run workflow**.
4. The workflow checks the number matches `sonomill/__init__.py` and the changelog, that no file is left in
   `changelog.d/`, runs the full test suite on Ubuntu
   and Windows, builds the pip package, then creates tag `v0.1.0` and the Release page. If any check fails, nothing is
   created; fix it and run it again.
5. **After**: read the Release page once, and copy the new code to the server as usual (GitHub to `C:\navidrome`).

## When to release

- After a batch of features, or when a fix matters to people already running it. There is no fixed schedule.
- Not in the middle of a half-finished feature: a release must install cleanly on its own.
- A security fix gets a PATCH release straight away.

## Betas (since 15 Dec 2026)

Nobody cuts a Beta by hand. After every merge to `main` whose Tests run passes, the Beta workflow
([`.github/workflows/beta.yml`](../.github/workflows/beta.yml)) publishes a pre-release numbered after the last release:
`0.3.0` is followed by `v0.3.1-beta.1`, `v0.3.1-beta.2` and so on. Its notes are the `changelog.d/` files waiting for the
next release. It makes no Beta when main has already moved on (the newer merge gets its own), for a release PR's commit
(step 3 above tags that one) or for a commit that is tagged already. Servers on the Beta channel install it by
themselves when auto-install is on ([UPDATING.md](UPDATING.md), "The Beta channel"). Betas never get the pip package or
a changelog section of their own, and the next release still collects every line.
