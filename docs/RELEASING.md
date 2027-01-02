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

- Docker: `git clone --branch v0.1.0 https://github.com/1maginated/sonomill` (or `git checkout v0.1.0` in a clone). Since
  16 Dec 2026 they can also pull the ready-made image instead of building it: `SONO_IMAGE=ghcr.io/1maginated/sonomill:0.1.0`
  (or `:latest`, `:beta`) in `.env` (INSTALL.md).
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
2. **Merge** that PR when its tests pass. Don't merge anything else until step 3 is done: a new file in `changelog.d/` stops
   the release.
3. **Run the release**: on GitHub open **Actions > Release > Run workflow**, keep the branch on `main`, type the version
   (`0.1.0`; `v0.1.0` works too), press **Run workflow**. If something stops it, the reason is on the run's summary page.
4. The workflow checks the number matches `sonomill/__init__.py` and the changelog, that no file is left in
   `changelog.d/`, runs the full test suite on Ubuntu
   and Windows, builds the pip package, then creates tag `v0.1.0` and the Release page, with the package and the two
   files a Docker install needs (`docker-compose.yml` and `env.example`) attached. If any check fails, nothing is
   created; fix it and run it again. Last it builds the Docker image and pushes it to GHCR as `0.1.0` and `latest`
   (see "Docker images" below).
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
(step 3 above tags that one), for a merge between that PR and step 3, or for a commit that is tagged already. Servers on the Beta channel install it by
themselves when auto-install is on ([UPDATING.md](UPDATING.md), "The Beta channel"). Betas never get the pip package or
a changelog section of their own, and the next release still collects every line.

## Docker images (since 16 Dec 2026)

Every release and every Beta also gets its Docker image at `ghcr.io/1maginated/sonomill`, built from the `Dockerfile` by
[`.github/workflows/images.yml`](../.github/workflows/images.yml). The Release and Beta workflows call it after they
publish, so nobody builds or pushes an image by hand. Each image gets these tags
([`.github/scripts/image_tags.py`](../.github/scripts/image_tags.py)):

- the version, like `0.3.1` or `0.3.1-beta.6`, which never moves;
- `latest`, the newest stable release (what a server on the stable channel installs);
- `beta`, the newest release of either kind (what a server on the Beta channel installs).

Two computers build it since 2 Jan 2027, one Intel and one ARM, and push `0.3.1-amd64` and `0.3.1-arm64`. Then the tags above are
made of both, and Docker picks the one for the computer that pulls. If either build fails, none of the tags above moves: run the
workflow again for that tag.

Building an older tag again (Actions > Images > Run workflow, type the tag) refreshes only its version tag, so `latest`
and `beta` never go backwards. Use it to give a release made before 16 Dec its image, like `v0.3.0`.

The workflow signs in to GHCR with the workflow's own token (`packages: write`), so there is no secret to set up. The image
carries the `org.opencontainers.image.source` label, so GitHub links the package to this repository.

**One manual step, once:** a new package on GHCR starts private. After the first image is pushed, open the package
(github.com/1maginated, **Packages** tab, **sonomill**), then **Package settings**, **Danger Zone**, **Change visibility**,
and choose **Public**. Until then only you can pull it.

