"""AI and models (cleanup stage 4, ninth area): which local language models Sonomill asks for and whether they are there,
the light and standard model presets, downloading the models of the extras that are switched on, comparing models for the
genre tagger, and getting LM Studio models loaded, unloaded and put back (on this server and on the laptop through LM
Link).

These used to be models.py, model_presets.py, localmodels.py, model-compare.py, lmgate.py, lmroom.py and lmwake.py in the
app folder. Each keeps its old file name as a few lines that run the module, because run-discovery.ps1, a schedule or a
habit may run it by its full path; the scheduler and `sonomill script` run the module directly (sonomill/moved.py). Run
one from the app folder with `python -m sonomill.models.local`. models.py became `extras`, model_presets.py `presets`,
localmodels.py `local` and model-compare.py `compare`.

Like sonomill.discovery, they find the app folder (sonopaths.py, laptop_llm.py, ...) through the import path, and their
data files (digest/lm-room.json, the model-compare folder, config.json, ...) stay where they were.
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
