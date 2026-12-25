- Settings > Navidrome: change 15 of Navidrome's own settings from Sonomill, among them downloads in apps, share links, Jellyfin
  apps, how often it looks for songs, and the Last.fm key. Navidrome restarts once for each save. If it doesn't come back, Sonomill
  puts the old settings back by itself and says why. This works where Sonomill runs beside Navidrome's Docker container;
  everywhere else the page gives you the exact lines to paste.
- Docker: `SONO_ND_SCANNER_SCHEDULE` and `SONO_ND_ENABLESHARING` in `.env` set how often Navidrome looks through the whole
  folder and whether people can make share links. Nothing changes until you set them.
