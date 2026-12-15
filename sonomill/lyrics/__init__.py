"""Lyrics (cleanup stage 4, second area): LRCLIB and the second source, lyrics timing, AI transcription, lyrics vectors and
the lyrics similarity signal.

These modules used to be lyrics-sync.py, lyrics-second.py, lyrics-align.py, lyrics-transcribe.py, lyrics-embed.py,
lyrics-eval.py, lyrics_asr.py, lyrics_marks.py, lyrics_settings.py and lyrics_signal.py in the app folder. The old script
names still work through the scheduler and `sonomill script` (sonomill/moved.py); run one directly from the app folder with
`python -m sonomill.lyrics.sync --limit 25`.

Like sonomill.ops, they read their settings through sonopaths.py in the app folder, which the scheduler and `sonomill script`
use as the working folder. When imported from somewhere else, the app folder named by SONO_HOME, or else the working folder,
is added to the import path so sonopaths can be found.
"""
import os as _os
import sys as _sys


def _app_folder_on_path():
    try:
        import sonopaths  # noqa: F401
        return
    except ImportError:
        pass
    for p in (_os.environ.get("SONO_HOME"), _os.getcwd()):
        if p and _os.path.isfile(_os.path.join(p, "sonopaths.py")) and p not in _sys.path:
            _sys.path.append(p)
            return


_app_folder_on_path()
