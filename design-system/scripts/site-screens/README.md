# Website screenshots

The pictures in `site/img/` are the real dashboard and listener page drawn with invented demo data (fictional artists,
generated covers), so no one's listening history or server details reach the website.

1. `python covers.py` (makes `covers/`, needs Pillow)
2. Dashboard: start `DASH_PORT=4599 python dashboard/server.py`, then `node dashboard.cjs light dashboard.png`
3. Listener page: `node listener.cjs home dark home.png` and `node listener.cjs search dark search.png`
4. Convert to WebP (1600 px wide for the dashboard, 660 px for phones) into `site/img/`.

Needs Node with Playwright. Owner-only areas (Photos, Project, To do) are hidden, as on a public install's Admin tab.

## Mockup covers

The player, library, phone and mix mockups on the website use invented album covers in `site/img/covers/`.
Run `python design-system/scripts/site-screens/site_covers.py` from the repo root to redraw them (needs Pillow and fontTools).
