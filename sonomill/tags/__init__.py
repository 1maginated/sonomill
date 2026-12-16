"""Tags (cleanup stage 4, fifth area): the scripts that write Genre, Artist and Album tags into the MP3s, and the Gym
classifier the genre pass uses.

These used to be genre-tagger.py, genre-api-apply.py, gym-classify.py, artist-evidence.py, artist-new.py, artist-tagger.py,
artist_names.py, albums-apply.py and tagclean.py in the app folder. Every one with a command line keeps its old file name as
a few lines that run the module, because task-wrapper.ps1, a Windows task or a habit may run it by its full path; the
scheduler and `sonomill script` run the module directly (sonomill/moved.py). Run one from the app folder with
`python -m sonomill.tags.genre_tagger --limit 20`. artist_names was only imported, so its old file is gone.

Like sonomill.settings, they find the app folder (sonopaths.py, durable.py) through the import path: the scheduler and
`sonomill script` start them there, and when imported from somewhere else the folder named by SONO_HOME, or else the
working folder, is added. Their data files (genre-results.jsonl, artist-tagger-plan.tsv, ...) stay where they were.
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


_app_folder_on_path()
