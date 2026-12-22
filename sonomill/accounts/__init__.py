"""Listeners' accounts and libraries (cleanup stage 4, eleventh area): adding, checking and removing a listener (`admin`), the
Navidrome login the scripts use, from a terminal (`set_login`) and from the dashboard (`login`), Navidrome's own admin
interface as the service account (`navidrome`), each listener's own library (`library`) and the collections people share
(`shared`).

These used to be users-admin.py, set-nd-login.py, ndlogin.py, nd_admin.py, listener_library.py and shared_collections.py in
the app folder. Each keeps its old file name as a few lines that run the module, because task-wrapper.ps1, a schedule, the
guides or a habit may run it by name; the scheduler and `sonomill script` run the module directly (sonomill/moved.py).
users.py, the registry every part reads, stays in the app folder.

Like sonomill.worker, they find the app folder (sonopaths.py, users.py, ...) through the import path, and their data files
(users.json, navidrome-login.key, ...) stay where they were.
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
