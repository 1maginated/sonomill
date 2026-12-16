"""Settings (cleanup stage 4, fourth area): the modules behind Settings > Schedule, Settings > Storage and backups and
Settings > Connections in the Admin dashboard.

These used to be schedule_settings.py, storage_settings.py and exposure_settings.py in the app folder. exposure_settings.py
stays there as a few lines that run sonomill.settings.exposure, so `python exposure_settings.py` still prints the settings in
force; run it directly from the app folder with `python -m sonomill.settings.exposure`. The other two were only imported.

Like sonomill.ops and sonomill.covers, they find the app folder (sonopaths.py, config_lock.py, schedule.default.json)
through the import path: the dashboard and `sonomill script` start them there, and when imported from somewhere else the
folder named by SONO_HOME, or else the working folder, is added.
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
