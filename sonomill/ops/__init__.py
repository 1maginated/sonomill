"""Sonomill's own upkeep (cleanup stage 4, first area): backups, health alerts, the morning check and the run log.

These modules used to be backup.py, health_alerts.py, morning-check.py and runlog.py in the app folder, and since 22 Dec 2026 also
feedhealth.py, funnelstat.py, publicpath.py, diskguard.py, sysstat.py, gap-notice.py, deps-check.py and scheduler.py. The old names still
work through the scheduler and `sonomill script` (sonomill/moved.py). Run one directly from the app folder with
`python -m sonomill.ops.backup status`.

They read their settings through sonopaths.py, which lives in the app folder (the home folder in pipx and Docker installs,
C:\\navidrome on a server run from a copy). The scheduler and `sonomill script` start them there, so the app folder is the
working folder. When imported from somewhere else, the app folder named by SONO_HOME, or else the working folder, is added
to the import path so sonopaths can be found.
"""
import importlib.util as _ilu
import os as _os
import sys as _sys
from pathlib import Path as _Path


def _app_folder_on_path():
    try:
        import sonopaths  # noqa: F401
        return
    except ImportError:
        pass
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
