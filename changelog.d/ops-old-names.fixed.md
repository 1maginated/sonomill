- Windows: the Sonomill Backup and Morning Check tasks keep working after Sonomill's own upkeep scripts moved into
  sonomill/ops/. backup.py, morning-check.py, runlog.py and health_alerts.py stay in the app folder as a few lines that
  run the new modules, until the tasks are registered again from contrib/windows/.
