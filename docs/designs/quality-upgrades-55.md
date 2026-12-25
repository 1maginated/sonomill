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
3. **Built** (25 Dec): better copies by themselves, off by default (`sonomill/ops/better_night.py`, the card on Library >
   File check, a step of the nightly run before ReplayGain). Whatever brought the album, Lidarr or not, step 2 runs for a song
   Sonomill added when the owner's album has a clearly better file of the same recording. The owner's own files are never
   replaced. Nobody listens first, so the sound itself is compared (below), and everything unsure is only listed. At most 10
   songs a night unless changed, held by the storage guard, and Undo for a song or a whole night. A song somebody put back is not
   swapped again by itself. The switch goes on only from a list of what it would do, less than a week old.

## Is it the same recording? (measured 25 Dec 2026)

`sonomill/audio/same_recording.py` lays the old file's sound over the new one's and compares the waveform every quarter
second. Measured with 22 pieces (8 rock songs from Frets on Fire whose guitar is a separate track, 8 from Endgame: Singularity, 6
MIDI files) and 481 made-up versions of them, every one against its lossless original. The guitar stands in for a singer. "YouTube" is Opus 130 kbps
turned into an MP3, as Sonomill's downloads are.

| Version of the song | same | unsure | different |
|---|---|---|---|
| YouTube copy: plain, started later or earlier, louder, evened out, mono, wider, upside down (AAC too) | 182 | 16 | 0 |
| YouTube copy at a very low 50 kbps | 8 | 14 | 0 |
| YouTube copy of another mastering (more bass and treble, squeezed) | 16 | 6 | 0 |
| half a second of the guitar gone, twice | 0 | 23 | 0 |
| a third of a second of the guitar gone, twice | 4 | 20 | 0 |
| no guitar at all | 0 | 24 | 0 |
| a third of a second of silence, twice | 0 | 22 | 0 |
| 2.3 seconds cut out | 0 | 0 | 22 |
| the same notes played again (MIDI) | 0 | 0 | 6 |
| 0.3 %, 0.5 % or 2 % faster | 0 | 6 | 60 |
| echo added | 0 | 21 | 1 |
| guitar 4 dB quieter | 8 | 0 | 0 |
| two seconds of quiet noise on top, as in a music video | 19 | 3 | 0 |

So no song that was cut, played again, sped up or missing its guitar passed. What did pass: another balance of the same
recording, and a gap of a third of a second in a place where the guitar was quiet. The 16 unsure YouTube copies are two songs whose wide stereo Opus changes a lot.

Chromaprint (fpcalc) was tried first: it rated the songs with half a second missing 98 to 99.9 % alike, the same as plain
copies, and a new take (up to 92 %) above some other masterings (from 86 %). It can't decide this.

A better file that is really a small one made bigger keeps the cliff its first compression left in the high tones. A drop of 30 dB
within about 1 kHz, up to 20.4 kHz, sends a lossless file to the owner's list (up to 18.5 kHz for a bigger MP3). On six test
songs it caught every FLAC-like copy from MP3 at 128 to 320 kbps, Opus, and AAC with the usual 16 kHz limit. It missed half of those from MP3 at
its best variable bitrate and all from AAC without a limit, and a quiet, dark song shows nothing.

Real songs with singers, and real pairs of a YouTube copy and an album, were not at hand: the first list on a real library is the
test that counts.
