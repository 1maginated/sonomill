- Health: the check that keeps listeners apart no longer stops now and then with "check failed: ValueError". Two parts of the
  dashboard cleared away the same old copy of Navidrome's database, and the second one's reading failed before it began. No song or
  list was ever shared by it. The same fault could stop any other page that reads Navidrome's songs.
- The dashboard makes one temporary copy of Navidrome's database when many parts of it read at once, instead of one each.
