- Windows servers that use scheduled tasks now tag Slowed, Sped Up and Nightcore songs, and your activity tags, each
  night. `run-digest.ps1` never ran these two steps, so the library kept the old AI genre guesses. Nothing is written
  until you write once by hand (`python tempo_tags.py --apply`, then `python activity_tags.py --apply`); until then
  each night only refreshes the preview in Library > Activity tags.
- Windows servers can add the weekly speed measuring that gives slowed songs their tier ("Slowed (Heavy)") with
  `contrib\windows\Register-TempoTiersTask.ps1` (Wednesdays at 4:10 AM).
