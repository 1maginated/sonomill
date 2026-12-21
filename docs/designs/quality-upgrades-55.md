# Quality upgrades (roadmap 55)

21 Dec 2026. Roadmap 55: "when a better copy of a song turns up (higher bitrate or lossless), swap it in and keep its
play counts, likes and playlists. Done when an upgraded song keeps its history."

## Where better copies come from

Sonomill's own songs come from YouTube, SoundCloud and Bandcamp, where one source rarely has two qualities of the same
upload. Better copies turn up beside them: an album Lidarr fetched in FLAC (roadmap 54), a Bandcamp purchase, or the
music an owner already had (roadmap 48). The library health report already finds "the same song in two files"
(`sonomill/ops/library_health.py`, songid's rules, lengths within 3 s), so that is where an upgrade starts.

## Steps

1. **Built** (21 Dec): each "Same song in two files" item lists every file's quality ("FLAC, lossless", "MP3, 128
   kbps", ALAC inside .m4a counted as lossless) and, when one copy is clearly better, names it ("better") and says so on
   Library > Health. Clearly better means lossless against lossy, or a lossy bitrate at least half again higher and 64
   kbps more; anything closer is left to the ear. Nothing changes by itself.
2. **Swap with history kept.** "Keep the better copy" on such an item: Sonomill pins the worse copy's song key to the
   better file (`songkey.pin`, as renames do), so Sonomill's plays, tags, vectors, mixes and collections follow; then
   moves the worse file to the quarantine folder (`health_fix`, with undo). For Navidrome's own plays, stars and
   playlist places, the better file takes the worse one's place: it moves into the worse one's folder under its name
   (new extension) with the worse one's tags, so Navidrome's scanner sees one missing file and one new file with the same
   track PID and treats it as a move. To check on a real Navidrome first (the release binary runs in the cloud
   container, as for roadmap 51): that 0.65 keeps annotations and playlist entries across a move that changes the
   extension. If it doesn't, the step says before it asks that Navidrome's play counts start over.
3. Upgrades by themselves (off by default): when a followed artist's album arrives through Lidarr in a better format,
   step 2 runs for its songs after a check, with the same undo.
