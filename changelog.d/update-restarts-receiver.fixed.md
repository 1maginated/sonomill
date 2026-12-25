- Updates: with Windows scheduled tasks, an update now also restarts the listen receiver and the Now Playing poll. They used to
  keep running the version from before it, so Instant Mix kept its old, slower answers until the computer was restarted. The
  first update to this version does it within 15 minutes. If the receiver doesn't answer afterwards, the update goes back by
  itself. Restart Sonomill restarts them too.
- Listen receiver: on Linux it starts again at once after a restart. It used to wait up to a minute, and browser plays sent
  in that time were lost.
