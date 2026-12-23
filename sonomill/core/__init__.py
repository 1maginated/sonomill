"""The parts every other part reads (cleanup stage 4, fourteenth area): writes that survive a power cut (`durable`), the lock
around config.json (`config_lock`), read-only copies of Navidrome's database (`dbsnap`), paths built from outside input
(`safepath`), the one key a song is known by (`songkey`), the keys and contacts for outside services (`sonokeys`), the listeners and what each
may use (`users`) and safe reads of Navidrome's database (`ndread`).

These used to be files in the app folder. dbsnap.py, ndread.py, songkey.py, sonokeys.py and users.py stay there as a few
lines that hand over the module, because older copies of our scripts in the music folder, or a server's own scripts, import or run
them by that name (sonomill/moved.py).
They import nothing from the other areas when they load, so every area can use them.

Like sonomill.accounts, they find the app folder (sonopaths.py) through the import path, and their data files
(users.json, dashboard/keys.secrets.json, song-key-pins.json, ...) stay where they were.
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
