- The lyrics scripts moved into the sonomill package (sonomill/lyrics/), the second area of the cleanup. Schedules,
  run-digest.ps1, task-wrapper.ps1 and commands like `python lyrics-sync.py` keep working: lyrics-sync.py, lyrics-second.py,
  lyrics-align.py, lyrics-transcribe.py, lyrics-embed.py and lyrics-eval.py stay in the app folder as a few lines that run
  the new modules. The helpers lyrics_asr.py, lyrics_marks.py, lyrics_settings.py and lyrics_signal.py are gone from the
  app folder (now sonomill.lyrics.asr, .marks, .settings and .similarity).
