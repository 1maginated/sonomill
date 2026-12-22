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
2. **Built** (22 Dec): swap with history kept, "Use the better copy" on such an item (`sonomill/ops/better_copy.py`),
   asks first and has an Undo. The better file is **copied**, never moved, so an album stays whole. The copy gets the
   old file's tags and cover (`sonomill/tags/copytags.py`), the old file goes to the duplicates quarantine, the song's
   key is pinned to the new name (`songkey.pin`), and playlist files that name the old path are pointed at the new one
   (`sonomill/ops/list_paths.py`; renames use it too). What the copy is:
   - a song Sonomill added stays `<key>.mp3`, since its lists, covers, trials and listener libraries go by that name: a
     better MP3 is copied, anything else becomes a 320 kbps MP3. The lossless file stays in its album.
   - any other song takes the better copy's format; ALAC, WAV and AIFF become FLAC without loss.
   Checked on a real Navidrome 0.65.0 (release binary, 22 Dec) for MP3 to MP3, and MP3, M4A and Opus to FLAC, and undo:
   the song keeps its id, play count, star, rating and its places in playlists made in an app and in playlist files. It
   works because Navidrome sees one file missing and one new file with the same tags. Two things it needs: the playlist
   files must name the new path (a line with the old one drops the song), and a file put back in place needs a new
   file time, or Navidrome keeps showing the old one. The swap leaves the report; a pair already swapped isn't listed again.
   Listeners' own libraries and shared collections hold links to the same files. They follow in the same step
   (`sonomill/accounts/library.py`, `follow`), for the swap and its undo, and for a rename and its undo: only a file
   they already hold is linked again, an old name goes once the new one is there, and what fails waits for the next
   library sync, which also carries on when a song moves while it runs.
   A later option, if wanted: keep Sonomill's own songs lossless too, once nothing goes by the `.mp3` name.
3. Upgrades by themselves (off by default): when a followed artist's album arrives through Lidarr in a better format,
   step 2 runs for its songs after a check, with the same undo.
