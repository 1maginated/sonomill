- For contributors: each pull request now adds its changelog line as its own file in `changelog.d/` instead of editing
  `CHANGELOG.md`, so open pull requests no longer conflict with each other when one merges. `python tools/changelog.py`
  shows the result, and the release step folds the files in.
