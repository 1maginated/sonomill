- 38 old script files left the app folder (the 27 that Windows tasks, copies in a music folder, a server's own scripts or
  Docker's health check still start by path stay): `activity_tags`, `brain`, `curator`, `curator_apply`, `daily-mixes`,
  `digest`, `diskguard`, `embed-opening`, `extsources`, `flow`, `freshness`, `funnelstat`, `gap-notice`, `gym-classify`,
  `health_alerts`, `lmroom`, `lyrics-align`, `lyrics-embed`, `lyrics-second`, `lyrics-transcribe`, `mix-detect`, `mixlist`,
  `mixplan`, `mixrefresh`, `model-compare`, `models`, `prune-removed`, `radio`, `repair-bad-audio`, `replaygain-scan`,
  `shared_collections`, `songkey`, `sync`, `talkclass`, `taste`, `tempo_tags`, `worker_settings` and `ytlistens`. Your
  schedule and `sonomill script <name>.py` keep working with the old names. Only a task or script of your own that names one
  of these files by its path has to change: run `python -m <module>` in the app folder instead, with the module from
  `sonomill/moved.py`. An old daily-mixes.py in a music folder: see "Old copies" in docs/UPDATING.md.
