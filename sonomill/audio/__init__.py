"""Audio (cleanup stage 4, sixth area): the jobs that measure the sound of each song: loudness (ReplayGain) and its
repair, speed measurement and tiers, Slowed / Sped Up / Nightcore tags, long mixes and talk tracks.

These used to be replaygain-scan.py, repair-bad-audio.py, speed-match.py, speed-tiers.py, tempo_tags.py, mix-detect.py and
talkclass.py in the app folder, and since 22 Dec 2026 so are the song vectors: embed-songs.py (`embed_songs`), embed-opening.py
and embed-compare.py. Each keeps its old file name as a few lines that run the module, because run-digest.ps1, a
Windows task (Sonomill Tempo Tiers) or a habit may run it by its full path; the scheduler and `sonomill script` run the
module directly (sonomill/moved.py). Run one from the app folder with `python -m sonomill.audio.tempo_tags --dry-run`.
Code that used `import tempo_tags` imports `from sonomill.audio import tempo_tags` now.

Like sonomill.tags, they find the app folder (sonopaths.py, songid.py) through the import path, and their data files
(digest/speed-tiers.jsonl, digest/talk.json, tempo/, ...) stay where they were.
"""
import importlib.util as _ilu
import os as _os
import sys as _sys
from pathlib import Path as _Path


def _app_folder_on_path():
    if _ilu.find_spec("sonopaths") is not None:
        return
    for p in (_os.environ.get("SONO_HOME"), _os.getcwd()):
        if p and _os.path.isfile(_os.path.join(p, "sonopaths.py")) and p not in _sys.path:
            _sys.path.append(p)
            return


def app_folder():
    """The folder that holds sonopaths.py (the repo root on a server, the home folder in pipx and Docker installs). Found
    without importing sonopaths, which reads config.json."""
    spec = _ilu.find_spec("sonopaths")
    return _Path(spec.origin).resolve().parent if spec and spec.origin else _Path.cwd()


# The model Python (<ai>/venv) has its own packages, not Sonomill's. The folder that holds the sonomill package goes at the END of
# its import path: in a git copy that is the app folder itself, in a pipx install it is pipx's site-packages, which must never
# shadow the model Python's own numpy or torch (the same way sonomill.lyrics.transcribe starts itself in the lyrics Python).
_VENV_BOOT = "import sys, runpy; sys.path.append(%r); runpy.run_module(%r, run_name='__main__', alter_sys=True)"


def venv_command(py, module, args):
    """argv that runs one of these modules with another Python. Start it in app_folder(), where sonopaths.py is."""
    import sonomill
    return [str(py), "-c", _VENV_BOOT % (str(_Path(sonomill.__file__).resolve().parents[1]), module)] + [str(a) for a in args]


_app_folder_on_path()
