"""Fetching music (cleanup stage 4, thirteenth area): the owner's playlists (`sync`), every listener's playlists and who still
holds which song (`sources`), SoundCloud and Bandcamp (`extsources`), and taking out songs that left the playlists
(`prune_removed`).

These used to be sync.py, sources.py, extsources.py and prune-removed.py in the app folder. Each keeps its old file name as a few
lines. Run by name, it runs the module; imported by its old name, it hands over the module, because the original server's own
copies of sync.ps1, playlist.ps1, daily-mixes.py and prune-removed.py, in its music folder, still use them that way. The scheduler
and `sonomill script` run the modules directly (sonomill/moved.py).

They find the app folder (sonopaths.py, users.py, ...) through the import path, and their data files stay where they were.
"""
import importlib.util as _ilu
import os as _os
import sys as _sys


def _app_folder_on_path():
    if _ilu.find_spec("sonopaths") is not None:
        return
    for p in (_os.environ.get("SONO_HOME"), _os.getcwd()):
        if p and _os.path.isfile(_os.path.join(p, "sonopaths.py")) and p not in _sys.path:
            _sys.path.append(p)
            return


_app_folder_on_path()
