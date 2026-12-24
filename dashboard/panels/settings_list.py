"""Settings list (24 Dec 2026, roadmap 78a): every setting with its other names, where it is and its value, for the command bar.

The list is sonomill/settings/catalogue.py; static/app/js/settingsearch.js searches it. Read only, and no secret leaves
here: a key or a sign-in is only "Set" or "Not set". It draws nothing on a page of its own.
"""
import sys as _sys
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)

ID = "settings_list"
TITLE = "Settings list"
ORDER = 97
TTL = 15
PAGE, TAB, SLOT, ICON = "settings", "all", "main", "search"


def get():
    from sonomill.settings import catalogue
    rows = catalogue.entries()
    return {"status": "ok", "summary": "%d settings the search can open" % len(rows), "blocks": [], "alerts": [], "data": {"entries": rows}}
