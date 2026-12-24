- 44 old script files left the app folder: `activity_tags`, `brain`, `brain_radio`, `cover_ai`, `curator`,
  `curator_apply`, `daily-mixes`, `deps-check`, `digest`, `diskguard`, `embed-opening`, `embed-songs`, `extsources`,
  `flow`, `freshness`, `funnelstat`, `gap-notice`, `gym-classify`, `health_alerts`, `lmroom`, `lyrics-align`,
  `lyrics-embed`, `lyrics-second`, `lyrics-transcribe`, `mix-detect`, `mixlist`, `mixplan`, `mixrefresh`,
  `model-compare`, `models`, `nowplaying-capture`, `prune-removed`, `radio`, `repair-bad-audio`, `replaygain-scan`,
  `runlog`, `shared_collections`, `songkey`, `sync`, `talkclass`, `taste`, `tempo_tags`, `worker_settings` and
  `ytlistens`. Schedules and `sonomill script <name>.py` keep working with every old name. Only a Windows task or script
  of your own that starts or imports one of these files has to change: use `python -m <module>` in the app folder, with
  the module from `sonomill/moved.py`. `python -m sonomill.ops.lost_files` names such jobs. For an old copy in a music
  folder, see "Old copies of Sonomill's scripts" in docs/UPDATING.md.
