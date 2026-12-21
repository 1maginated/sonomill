# README banner

`docs/media/sonomill-banner.webp` (1600 by 800) opens the README: the site's red sun scene with the three demo screenshots
the README used to show one by one (`site/img/dashboard-today.webp`, `listener-home.webp`, `listener-find.webp`) and the
brand line from the social card. Drawn 19 Dec 2026 (roadmap 31c, the owner's notes: "These pics need to be changed for a
proper designed card").

Run from the repo root after the screenshots change:

    python design-system/scripts/readme-banner/banner.py

Pillow only; FreeType reads the site's woff2 fonts directly. Same parts and colours as `design-system/social/card.html`;
seal appears only in the sun and the kana dot. No real library data.
