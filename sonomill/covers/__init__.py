"""Covers (cleanup stage 4, third area): how a thumbnail becomes a square cover, the AI outpaint queue, the cover text and
vision checks, and the data behind Library > Cover review.

These modules used to be cover_router.py, cover_ai.py, cover_settings.py, cover_text.py, cover_vision.py,
cover_ai_review.py and covers_common.py in the app folder. cover_router.py, cover_ai.py and cover_vision.py stay there as a
few lines that run the new modules, so schedule.json steps and commands like `python cover_ai.py status` still work; run one
directly from the app folder with `python -m sonomill.covers.ai status`. The older review tools (covers-apply.py,
covers_checker*.py, covers_precheck.py) belong to the classic cover review page and have not moved.

Like sonomill.ops, they find the app folder (sonopaths.py, config_lock.py, dashboard/config.json, cover_ai_workflow.json)
through the import path: the scheduler and `sonomill script` start them there, and when imported from somewhere else the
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
