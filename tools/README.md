# tools

Developer-only scripts. Nothing in the scheduler, the dashboard or the listener calls these. Run them from the repo
root, for example `python tools/plugin-check.py`.

- `changelog.py`: checks the changelog files in `changelog.d/` and, with `--collect`, folds them into `CHANGELOG.md`
  when a release is prepared ([changelog.d/README.md](../changelog.d/README.md)).
- `plugin-check.py`: checks the Sonomill Bridge Navidrome plugin end to end (read-only on the library).
