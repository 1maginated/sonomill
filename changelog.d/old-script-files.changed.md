- Sonomill's own Windows scripts (`run-digest.ps1`, `run-discovery.ps1`, `boot-check.ps1`) start the modules in `sonomill/`
  instead of the old script files in the app folder. Most of those files leave with this version (see Removed). If a Windows task or script of your
  own runs one by its path, such as `python digest.py`, change it to `python -m sonomill.listening.digest` in the app folder;
  `sonomill/moved.py` lists every old name with its module. Schedules and `sonomill script <name>.py` keep working as they are.
- For an old copy of a Sonomill script in a music folder: copy `contrib/windows/old-name.py` over it, under the old name
  (docs/UPDATING.md).
