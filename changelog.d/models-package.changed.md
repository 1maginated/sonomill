- Cleanup: the AI and models scripts (localmodels.py, model_presets.py, models.py, model-compare.py, lmgate.py,
  lmroom.py, lmwake.py) moved into `sonomill/models/`. The old file names still work: each runs the new module, so
  schedules, run-discovery.ps1 and habits keep working until the stand-ins go after the next stable release.
