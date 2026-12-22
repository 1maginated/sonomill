"""Mixes, Radio and the brain (cleanup stage 4, twelfth area): the Daily mixes (`daily`), which mixes and themes exist
(`plan`), "Refresh now" (`refresh`), the lean to newer and replayed songs (`freshness`), the brain's nightly score for every
song (`brain`), its playlist registry (`brain_lists`), Daily - Radio (`radio`), Brain Radio (`brain_radio`), what is a long
video mix or talk (`video_mixes`) and the owner's hand-made smart lists on a shared server (`owner_pool`).

These used to be daily-mixes.py, mixplan.py, mixrefresh.py, freshness.py, brain.py, brainreg.py, radio.py, brain_radio.py,
mixlist.py and nsp-pool.py in the app folder. calibrate.py, flow.py, playlistbox.py (the playlist box) and skew-report.py joined
them on 22 Dec 2026. Each keeps its old file name as a few lines. Run by name, it runs the module.
Imported by its old name, it hands over the module, unlike the stand-ins of the earlier areas: the original server runs its
own copy of daily-mixes.py from its music folder, and that copy imports these by their old names. The scheduler and
`sonomill script` run the module directly (sonomill/moved.py).

Like sonomill.tags, they find the app folder (sonopaths.py, users.py, ...) through the import path, and their data files
(daily-mixes-state.json, digest/brain-scores.json, ...) stay where they were.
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
