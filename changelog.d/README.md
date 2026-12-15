# changelog.d: one small file per change

Every PR that changes what an installer or listener sees adds **one new file here** instead of editing
`CHANGELOG.md`. Because each PR adds its own file, two open PRs no longer conflict when one of them merges.

**Name:** `<topic>.<kind>.md`, for example `wallpapers-account.added.md` or `curator-floor.fixed.md`. The kind is the
changelog section: `added`, `changed`, `deprecated`, `removed`, `fixed` or `security`. Pick a topic no other open PR
uses (the branch name is a good choice).

**Text:** one or more lines starting with `- `, written for the person running Sonomill, not for developers. Wrap long
lines with two spaces of indent, like `CHANGELOG.md` does. No headings.

```
- Look: "Keep my look on my account" keeps a listener's theme and wallpaper on the server, so they follow the
  account to another browser or phone.
```

`python tools/changelog.py` checks every file here and shows what the Unreleased section will say. When a release is
prepared, `python tools/changelog.py --collect` moves them all into `CHANGELOG.md` and deletes the files
([docs/RELEASING.md](../docs/RELEASING.md)). The tests check the names and text of the files here.
