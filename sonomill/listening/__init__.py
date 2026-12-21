"""Listening (cleanup stage 4, seventh area): what listeners play and skip, and the taste built from it: the Now Playing
capture and poll, the browser listen receiver and its reader, skips, plays from the days the server was off, the listening
numbers both dashboards show, the per-listener taste layer glue and the taste sources a listener connects.

These used to be taste.py, taste_dryrun.py, taste_sources.py, listenstats.py, skipdata.py, gapplays.py, nowplaying-capture.py,
nowplaying_poll.py, ytlistens.py and listen_receiver.py in the app folder. Each keeps its old file name as a few lines that run
the module, because run-digest.ps1, task-wrapper.ps1, the Now Playing poll and receiver tasks or a habit may run it by its full
path; the scheduler and `sonomill script` run the module directly (sonomill/moved.py). Run one from the app folder with
`python -m sonomill.listening.taste --show`. Code that used `import skipdata` imports `from sonomill.listening import skipdata`.

Like sonomill.audio, they find the app folder (sonopaths.py, users.py, the taste_layer folder) through the import path, and
their data files (digest/nowplaying*.jsonl, digest/youtube-listens.jsonl, the receiver's token files, ...) stay where they were.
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
