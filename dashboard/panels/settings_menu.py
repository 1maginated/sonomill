"""Settings menu preview (24 Dec 2026, roadmap 78b): the 15 rows of the new settings menu with their values. Read only.

sonomill/settings/menu.py builds it; Settings > New menu (static/app/js/pages/settingsmenu.js) draws it.
"""
import sys as _sys
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)

ID = "settings_menu"
TITLE = "New settings menu"
ORDER = 98
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "menu", "main", "settings"


def get():
    from sonomill.settings import menu
    d = menu.menu()
    return {"status": "ok", "summary": "%d rows" % sum(len(g["rows"]) for g in d["groups"]), "blocks": [], "alerts": [], "data": d}
