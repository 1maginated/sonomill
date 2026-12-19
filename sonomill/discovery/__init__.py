"""Discovery and recommendations (cleanup stage 4, eighth area): finding new songs and ranking the ones you have. The
discovery engine (judge, plan, fetch, trial mix and promote), the evidence-led recommendations and their Navidrome
playlists, the brain's curator and the lists it applies, and "songs that sound like this one" from the sound vectors.

These used to be discovery.py, recommend.py, recommend_apply.py, curator.py, curator_apply.py and similar.py in the app
folder. Each keeps its old file name as a few lines that run the module, because run-digest.ps1, run-discovery.ps1 or a habit
may run it by its full path; the scheduler and `sonomill script` run the module directly (sonomill/moved.py). Run one from
the app folder with `python -m sonomill.discovery.engine status`. Code that used `import similar` imports
`from sonomill.discovery import similar`. discovery.py became `engine`, so the package is not sonomill.discovery.discovery.

Like sonomill.listening, they find the app folder (sonopaths.py, users.py, digest.py) through the import path, and their
data files (digest/discovery/, digest/brain-slate.json, the recommendation snapshots, ...) stay where they were.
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
