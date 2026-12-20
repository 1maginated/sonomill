"""The Sonomill Worker, server side (cleanup stage 4, tenth area): the second computer (a laptop or an always-on desktop)
that takes heavy jobs such as the bigger local model and the AI covers. Here: the one on/off switch for everything that
talks to it (`switch`), its client and token (`client`), the hard rules that decide whether it is free (`settings`,
`rules`), using its models through LM Link (`llm`), unloading them when it is busy or idle (`free`), pairing with a code
(`pairing`), the Worker window's calls (`window`) and whether it runs the same Worker files as this server (`version`).

These used to be laptop_switch.py, laptop_ctl.py, laptop_llm.py, worker_settings.py, worker_rules.py, worker_free.py,
worker_pairing.py, worker_self.py and worker_version.py in the app folder. Each keeps its old file name as a few lines
that run the module, because install.ps1's closing hint, a schedule or a habit may run it by its full path; the scheduler
and `sonomill script` run the module directly (sonomill/moved.py). Run one from the app folder with
`python -m sonomill.worker.settings`.

The Worker computer's own files (worker-agent.py, worker-window.pyw, install.ps1, ...) stay in the top-level worker/
folder: they are copied to that computer and never import these modules.

Like sonomill.models, they find the app folder (sonopaths.py, config_lock.py, ...) through the import path, and their data
files (laptop-switch.json, worker-loaded.json, laptop-llm-state.json, digest/worker-seen.json, ...) stay where they were.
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
