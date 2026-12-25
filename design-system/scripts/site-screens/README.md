# Website screenshots

The pictures in `site/img/` are the real dashboard and listener page drawn with demo data (no one's listening history or
server details reach the website). The listener page shows real, freely licensed releases and their covers.

1. From the repo root: `python design-system/scripts/site-screens/demo.py`. It serves both real pages with demo data and
   needs nothing but Python, so any browser can take the pictures.
2. `/dash/` in a window of 1440 by 900, light: `dashboard-today.webp`, 1600 by 1000.
3. `/phone`, the top left 390 by 780, dark: `listener-home.webp`; then Find, a search for "dream": `listener-find.webp`. Both 660 by 1320.
   Take them at double density, or the text is soft.
4. `python design-system/scripts/readme-banner/banner.py` draws the README banner from the three.

## Mockup covers

The player, library, phone and mix mockups on the website use real covers from freely licensed netlabel releases on
the Internet Archive (CC BY, CC BY-SA, CC0 and the Public Domain Mark), each shown once. Credits are in
`site/img/covers/CREDITS.md` and in the website's footer. Run `python design-system/scripts/site-screens/real_covers.py`
from the repo root to fetch and redraw them (needs Pillow).

The older invented covers live in `design-system/brand/invented-covers/` (`site_covers.py`, needs Pillow and fontTools).
The README hero still uses them.
