# Website screenshots

The pictures in `site/img/` are the real dashboard and listener page drawn with demo data (no one's listening history or
server details reach the website). The listener page shows real, freely licensed releases and their covers.

1. `python covers.py` (makes `covers/`, needs Pillow)
2. Dashboard: start `DASH_PORT=4599 python dashboard/server.py`, then `node dashboard.cjs light dashboard.png`
3. Listener page (needs the covers from `real_covers.py`): `node listener.cjs home dark home.png` and `node listener.cjs find dark find.png`
4. Convert to WebP (1600 px wide for the dashboard, 660 px for phones) into `site/img/`.

Needs Node with Playwright. Owner-only areas (Photos, Project, To do) are hidden, as on a public install's Admin tab.

## Mockup covers

The player, library, phone and mix mockups on the website use real covers from freely licensed netlabel releases on
the Internet Archive (CC BY, CC BY-SA, CC0 and the Public Domain Mark), each shown once. Credits are in
`site/img/covers/CREDITS.md` and in the website's footer. Run `python design-system/scripts/site-screens/real_covers.py`
from the repo root to fetch and redraw them (needs Pillow).

The older invented covers live in `design-system/brand/invented-covers/` (`site_covers.py`, needs Pillow and fontTools).
The social card and the README hero still use them.
