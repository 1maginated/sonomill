"""
Discovery Engine for Navidrome.
Reads: navidrome.db (copy), yt-discovery-candidates.tsv, nowplaying.jsonl, similar artists (neighbours.py: Deezer, or Last.fm with a Pro key).
Writes: state.json, discovery-report.md, trial-mix.m3u, trial-mix.tsv, plan-<cohort>.tsv.
Rules: 20 tracks/week, 14-day trial, Thompson sampling mix, judging by scrobbles/skips.
"""

import os
import sys
import json
import re
import time
import sqlite3
import hashlib
import random
import argparse
import shutil
import datetime
import collections
import urllib.request
import urllib.parse
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

# Configuration
import sonomill.discovery  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp   # 27 Nov 2026 (REL-01): every location from sonopaths (same values on this server)
BASE_DIR = _sp.NAV
from sonomill.core import users as _users   # multi-user slice 3: per-user state and trial folder; the owner's paths are unchanged
from sonomill.fetch import sources as _sources, ytwait as _ytwait
from sonomill.discovery import newsongs as _new           # 24 Dec 2026 (roadmap 79a): how a new song is chosen
from sonomill.discovery import choices as _choices   # 20 Dec 2026 (roadmap 68): Keep / Not for me from the listener page
from sonomill.core.durable import read_text_retry, replace_retry  # noqa: E402
DIGEST_DIR = _users.state_dir() / "discovery"
SHARED_DIR = BASE_DIR / "digest" / "discovery"   # shared by every user: the similar-artists cache and the STOP switch
STATE_FILE = DIGEST_DIR / "state.json"
REPORT_FILE = DIGEST_DIR / "discovery-report.md"
DB_PATH = _sp.NDB
DB_COPY = BASE_DIR / "navidrome_read.db"
CANDIDATES_TSV = _users.state_dir() / "yt-discovery-candidates.tsv"
NOWPLAYING_JSONL = BASE_DIR / "digest" / "nowplaying.jsonl"
STREAMS_JSONL = BASE_DIR / "digest" / "streams.jsonl"

LIBRARY_DIR = _sp.LIB
TRIAL_DIR = _users.trial_dir()
KEEP_DIR = _users.store_dir()   # owner: library\FULL PLAYLIST V2 (unchanged); another user's keeps go to library\_store
ID_LOCK_DIR = LIBRARY_DIR / ".id-download-locks"
REMOVED_DIR = _sp.MUSIC / "trial-removed"
if _users.current() != _users.OWNER_UID:            # 23 Nov 2026 (DSC-02): each listener's removed songs apart; the owner's folder is unchanged
    REMOVED_DIR = REMOVED_DIR / _users.current()
PLAYS_QUIET_DAYS = 14   # DSC-02: streams but no scrobble from this listener for this long = their app does not report plays
STOP_FILE = SHARED_DIR / "STOP"
ID_LOCK_TTL = 2 * 60 * 60
STATE_LOCK_FILE = DIGEST_DIR / "state-write.lock"

TZ_OFFSET = _sp.TZ          # 10 Dec 2026: config "timezone" (was a fixed UTC-4, Trinidad)
# Trial songs per week: the owner's 20 (decision 15 Nov 2026); another user's budget from users.json (default 10).
WEEKLY_CAP = int(_users.get(_users.current())["budgets"].get("trial_per_week") or 20)
MIX_SONG_CAP = 5   # 22 Dec 2026 (roadmap 48i step 3): at most this many of a week's songs come from the video mixes you played
# 24 Nov 2026 (DSC-03 b): the judge read a hardcoded 14 days and ignored the Listeners card's "Trial length (days)".
SAME_PLAY_S = 600   # a browser listen this close to a Navidrome play of the same song is the same play (mixsongs.DUP_S)
TRIAL_DAYS = int(_users.get(_users.current())["budgets"].get("trial_days") or 14)

def get_now() -> datetime.datetime:
    return datetime.datetime.now(TZ_OFFSET)

def normalize_string(s: str) -> str:
    s = s.lower()
    s = re.sub(r'\(.*?\)|\[.*?\]', '', s)
    garbage = ['official', 'video', 'lyrics', 'audio', 'slowed', 'sped up', 'remastered', 'feat.', 'ft.']
    for word in garbage:
        s = s.replace(word, '')
    import unicodedata
    s = unicodedata.normalize("NFKC", s).casefold()
    # keep letters/digits of any script (Japanese, Korean, etc.), drop punctuation/spaces
    return re.sub(r'[\W_]+', '', s, flags=re.UNICODE)

def get_cohort(dt: datetime.datetime) -> str:
    return dt.strftime("%G-%V")

def atomic_write_json(path: Path, data: Any):
    temp = path.with_suffix(".tmp")
    bak = path.with_suffix(".bak")
    if path.exists():
        shutil.copy2(path, bak)
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)
    replace_retry(temp, path)

def settle_moved(state: Dict, now: datetime.datetime, choices: Optional[Dict] = None) -> List[str]:
    """Put right what a stopped judge left half done (22 Dec 2026): it moves a song first and records the decision after, so
    a save that failed in between left a song "on trial" whose file had already gone. The file's place says what was
    decided. -> the ids that were settled."""
    done = []
    for vid, t in (state.get("tracks") or {}).items():
        if t.get("status") != "trial" or (TRIAL_DIR / f"{vid}.mp3").exists():
            continue
        if (KEEP_DIR / f"{vid}.mp3").exists():
            t["status"] = "kept"
        elif (REMOVED_DIR / f"{vid}.mp3").exists():
            t["status"] = "removed"
            _cool_down(state, vid, t, now)
        else:
            continue
        t["decided"] = now.isoformat()
        t["reason"] = "Moved on an earlier check that stopped before it could record it"
        if vid in (choices or {}):
            t["choice"] = choices[vid]
        done.append(vid)
    return done


def _in_library(engine, vid: str) -> bool:
    """Does the listener's library hold this trial's song under another video (or as any other file)? Songid's rule, as when a
    week is planned: another version, such as a slowed one, is a different song. Other trials don't count."""
    from sonomill.tags import songid
    from sonomill.core import songkey
    tracks = engine.state["tracks"]
    rows = []
    for i, (artist, title, _genre, path) in enumerate(engine.get_library_tracks()):
        key = songkey.of(path)
        if key != vid and (tracks.get(key) or {}).get("status") != "trial":
            rows.append((str(i), title or "", artist or "", key, 0, i))
    if not rows:
        raise ValueError("the library list came back empty")
    t = tracks[vid]
    return songid.Library(rows).match(t.get("title", ""), t.get("artist", ""))["how"] in ("same", "ambiguous")


def gone(engine, vid: str) -> Optional[str]:
    """For a trial whose file isn't in the trial folder any more: "kept" when the library has it in another folder, "same"
    when the library has the song under another video, "removed" when it is nowhere (someone cleaned it up), None when that
    can't be told: no database copy, or a trial or song folder that is missing or empty, as on a drive that isn't there."""
    if not Path(DB_COPY).exists() or not TRIAL_DIR.is_dir() or not KEEP_DIR.is_dir() or not any(KEEP_DIR.glob("*.mp3")):
        return None
    conn = sqlite3.connect(DB_COPY)
    try:
        rows = conn.execute("SELECT path FROM media_file WHERE missing = 0 AND path LIKE ?", (f"%{vid}.mp3",)).fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    here = [p for (p,) in rows if Path(str(p).replace("\\", "/")).stem == vid and (LIBRARY_DIR / str(p)).exists()]
    if here:
        return "kept"
    try:
        return "same" if _in_library(engine, vid) else "removed"
    except Exception as ex:   # not known: better a trial that waits than a wrong wait of a year
        print(f"Couldn't look for {vid} by its name ({ex}); it stays a trial")
        return None


GONE = {"kept": "Your library has it in another folder", "same": "Your library has this song from another video",
        "removed": "Its file is gone from the trial folder and isn't in your library"}


def _cool_down(state: Dict, vid: str, t: Dict, now: datetime.datetime):
    state.setdefault("cooldown", []).append({"artist": t.get("artist", ""), "title": t.get("title", ""), "video_id": vid,
                                             "until": (now + datetime.timedelta(days=365)).isoformat()})


def save_discovery_state(data: Dict) -> Dict:
    """Serialize state writes and preserve playlist promotions made by a concurrent sync process."""
    DIGEST_DIR.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + 30
    acquired = False
    while not acquired:
        try:
            fd = os.open(str(STATE_LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, str(os.getpid()).encode("ascii"))
            finally:
                os.close(fd)
            acquired = True
        except FileExistsError:
            try:
                if time.time() - STATE_LOCK_FILE.stat().st_mtime > ID_LOCK_TTL:
                    STATE_LOCK_FILE.unlink()
                    continue
            except (FileNotFoundError, OSError):
                continue
            if time.time() >= deadline:
                raise TimeoutError("timed out waiting for Discovery state lock")
            time.sleep(0.05)
        except OSError:
            try:
                STATE_LOCK_FILE.unlink()
            except OSError:
                pass
            if time.time() >= deadline:
                raise
            time.sleep(0.05)
    try:
        existing = {"tracks": {}, "cooldown": [], "weeks": {}}
        if STATE_FILE.exists():
            try:
                existing.update(json.loads(read_text_retry(STATE_FILE)))
            except (OSError, ValueError):
                pass
        merged = dict(existing)
        merged.update(data)
        current_tracks = existing.get("tracks") or {}
        incoming_tracks = data.get("tracks") or {}
        combined_tracks = dict(current_tracks)
        combined_tracks.update(incoming_tracks)
        for vid, current in current_tracks.items():
            incoming = incoming_tracks.get(vid)
            if current.get("owner_playlist") and incoming and incoming.get("status") != "kept":
                combined_tracks[vid] = current
        merged["tracks"] = combined_tracks
        current_weeks = existing.get("weeks") or {}
        incoming_weeks = data.get("weeks") or {}
        merged["weeks"] = {key: max(int(current_weeks.get(key, 0)), int(incoming_weeks.get(key, 0)))
                            for key in set(current_weeks) | set(incoming_weeks)}
        cooldown = list(existing.get("cooldown") or [])
        known = {(c.get("video_id"), c.get("until")) for c in cooldown}
        for row in data.get("cooldown") or []:
            key = (row.get("video_id"), row.get("until"))
            if key not in known:
                known.add(key)
                cooldown.append(row)
        merged["cooldown"] = cooldown
        atomic_write_json(STATE_FILE, merged)
        return merged
    finally:
        try:
            STATE_LOCK_FILE.unlink()
        except FileNotFoundError:
            pass

def refresh_db_copy() -> bool:
    """Fresh read-only copy of the Navidrome DB including its -wal/-shm files (WAL mode: the newest scrobbles and
    stars live in the -wal file, so copying only navidrome.db silently misses them)."""
    if not DB_PATH.exists():
        return False
    for suf in ("", "-wal", "-shm"):
        dst = Path(str(DB_COPY) + suf)
        if dst.exists():
            dst.unlink()
    from sonomill.core import dbsnap   # audit: consistent snapshot via the SQLite backup API
    dbsnap.snapshot(DB_PATH, DB_COPY)
    return True

def run_ytdlp(args: List[str]) -> Tuple[int, str]:
    import subprocess
    # 21 Nov 2026: writing to a pipe, yt-dlp silently drops characters outside the Windows code page, so
    # "TK from 凛として時雨 『unravel』" arrived as "TK from  unravel" and the songid checks saw a mangled title.
    # --encoding utf-8 makes yt-dlp write UTF-8; decode it as such (errors replaced, never a crash).
    cmd = ["yt-dlp", "--encoding", "utf-8"] + args
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        return 0, res.stdout
    except subprocess.CalledProcessError as e:
        return e.returncode, e.stderr

def tag_trial_file(path: Path, artist: str, title: str, video_id: str) -> bool:
    """yt-dlp -x leaves no tags, so Navidrome would list the song as [Unknown Artist] / <video id>.
    Write clean artist/title (from the candidate), album 'Discovery Trial' and the video id as a comment."""
    try:
        from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TPE1, TALB, COMM
        try:
            tags = ID3(str(path))
        except ID3NoHeaderError:
            tags = ID3()
        tags.setall("TIT2", [TIT2(encoding=3, text=title)])
        tags.setall("TPE1", [TPE1(encoding=3, text=artist)])
        tags.setall("TALB", [TALB(encoding=3, text="Discovery Trial")])
        tags.setall("COMM", [COMM(encoding=3, lang="eng", desc="discovery", text=f"youtube:{video_id}")])
        cover = fetch_square_cover(video_id)
        if cover:
            from mutagen.id3 import APIC
            tags.delall("APIC")
            tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))
        tags.save(str(path), v2_version=3)
        return True
    except Exception as e:
        print(f"Tagging failed for {path.name}: {e}")
        return False

def fetch_square_cover(video_id: str):
    """YouTube thumbnail for the video, centre-cropped to a square JPEG (bytes), or None.
    maxresdefault is a clean 16:9 frame; hqdefault is the fallback (4:3 with black bars, which are trimmed)."""
    import io, urllib.request
    from PIL import Image
    for name, trim in (("maxresdefault", 0), ("hqdefault", 45)):
        try:
            req = urllib.request.Request(f"https://i.ytimg.com/vi/{video_id}/{name}.jpg", headers={"User-Agent": "Mozilla/5.0"})
            raw = urllib.request.urlopen(req, timeout=20).read()
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            if trim:
                im = im.crop((0, trim, im.width, im.height - trim))
            side = min(im.size)
            l, t = (im.width - side) // 2, (im.height - side) // 2
            im = im.crop((l, t, l + side, t + side)).resize((600, 600), Image.LANCZOS)
            out = io.BytesIO()
            im.save(out, "JPEG", quality=90)
            return out.getvalue()
        except Exception:
            continue
    return None

def _held_elsewhere(video_id: str) -> bool:
    """Multi-user slice 7: for a listener other than the owner, True when the song already exists anywhere in the shared
    library (either store or someone's trial folder), so Discovery never makes a second copy. Always False for the owner,
    whose fetch behaves exactly as before."""
    if _users.current() == _users.OWNER_UID:
        return False
    try:
        from sonomill.fetch import sources
        return sources._on_disk(video_id)
    except Exception:
        return True                 # cannot tell: do not download a possible duplicate


def move_file(src: Path, dst: Path, apply: bool) -> bool:
    """True when the file was moved. 23 Nov 2026 (DSC-02): returns False (and moves nothing) when the source is missing or
    the destination exists, so the judge does not record a decision that did not happen."""
    print(f"Moving {src} -> {dst}")
    if apply:
        if not src.exists():
            print(f"Warning: {src} is missing. Skipping.")
            return False
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            print(f"Warning: Destination {dst} already exists. Skipping.")
            return False
        shutil.move(str(src), str(dst))
        return True
    return False


def day_age(now: datetime.datetime, added: datetime.datetime) -> int:
    """23 Nov 2026 (DSC-02): whole calendar days between two times. The 16 Nov cohort is stamped 03:05:01.949 and the Monday
    judge starts about 03:05:01, so (now - added).days gave 13 and the cohort slipped a week."""
    if added.tzinfo is None:
        added = added.replace(tzinfo=TZ_OFFSET)
    return (now.astimezone(TZ_OFFSET).date() - added.astimezone(TZ_OFFSET).date()).days

def acquire_id_lock(video_id: str) -> Optional[Path]:
    """Coordinate a single YouTube id between the weekly fetch and the playlist sync."""
    ID_LOCK_DIR.mkdir(parents=True, exist_ok=True)
    lock = ID_LOCK_DIR / f"{video_id}.lock"
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            if time.time() - lock.stat().st_mtime > ID_LOCK_TTL:
                lock.unlink()
                fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            else:
                return None
        except (FileNotFoundError, FileExistsError, OSError):
            return None
    os.write(fd, str(os.getpid()).encode("ascii"))
    os.close(fd)
    return lock

def promote_to_main_playlist(video_id: str, now: datetime.datetime) -> int:
    """Mark a manually playlisted Discovery item kept without changing its Navidrome file path."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
        print("Invalid YouTube video id.")
        return 2
    state = {"tracks": {}, "cooldown": [], "weeks": {}}
    if STATE_FILE.exists():
        try:
            state = json.loads(read_text_retry(STATE_FILE))
        except (OSError, ValueError):
            print("Could not read Discovery state; left files unchanged.")
            return 1
    tracks = state.setdefault("tracks", {})
    track = tracks.get(video_id)
    trial = TRIAL_DIR / f"{video_id}.mp3"
    target = KEEP_DIR / f"{video_id}.mp3"
    if not track and not trial.exists():
        return 0

    if trial.exists():
        if target.exists():
            print(f"Both paths already exist for {video_id}; kept both in place to preserve Navidrome history.")
        else:
            print(f"Using the existing Discovery path for {video_id}; no second file was created.")

    if track is None:
        track = {"video_id": video_id, "artist": "", "title": "", "cohort": get_cohort(now),
                 "added": now.isoformat(), "slot": "core", "source": "owner-playlist", "status": "kept"}
        tracks[video_id] = track
    elif track.get("status") == "kept" and track.get("owner_playlist"):
        return 0           # 22 Dec 2026: the file stays in the trial folder, so every sync asks again; nothing is new
    track["status"] = "kept"
    track["decided"] = now.isoformat()
    track["reason"] = "Added to the owner's YouTube playlist"
    track["owner_playlist"] = True
    save_discovery_state(state)
    return 0

class DiscoveryEngine:
    def __init__(self, now: datetime.datetime, uid: Optional[str] = None):
        self.now = now
        self.uid = uid            # users.py uid; None = the owner. Plays, stars and skips are this user's only (multi-user slice 2)
        self._nd_uid = None
        refresh_db_copy()
        self.state = self._load_state()
        from sonomill.core import sonokeys                     # 2 Dec 2026: Settings > Services and keys, SONO_LASTFM_API_KEY, or the older lastfm.key
        from sonomill.discovery import neighbours       # 22 Dec 2026: Deezer first (free), Last.fm only with a Pro key
        self.near = neighbours.Neighbours(SHARED_DIR, sonokeys.get("lastfm_api_key")) if neighbours.wanted() else None

    def _load_state(self) -> Dict:
        if STATE_FILE.exists():
            return json.loads(read_text_retry(STATE_FILE))
        return {"tracks": {}, "cooldown": [], "weeks": {}}

    def save(self):
        self.state = save_discovery_state(self.state)

    def get_library_tracks(self) -> List[Tuple[str, str, str]]:
        if not Path(DB_COPY).exists(): return []   # audit: was checking DB_PATH, then opened DB_COPY (would create an empty DB)
        conn = sqlite3.connect(DB_COPY)  # copy already refreshed in __init__
        cursor = conn.cursor()
        
        cols = [c[1] for c in cursor.execute("PRAGMA table_info(media_file)").fetchall()]
        genre_col = "genre" if "genre" in cols else "NULL"
        
        from sonomill.core import ndread   # 21 Nov 2026: only this user's own library (listener isolation)
        lib, lib_args = ndread.lib_sql("", self.uid, conn)
        res = cursor.execute(f"SELECT artist, title, {genre_col}, path FROM media_file WHERE missing = 0 AND" + lib, lib_args).fetchall()
        conn.close()
        return res

    def nd_user(self, conn) -> str:
        if self._nd_uid is None:
            from sonomill.core import ndread
            self._nd_uid = ndread.user_id(self.uid, conn)
        return self._nd_uid

    def mine(self):
        from sonomill.core import users
        return users.feed_filter(self.uid)

    def plays_unreported(self) -> bool:
        """23 Nov 2026 (DSC-02): True when this listener streamed in the last PLAYS_QUIET_DAYS but Navidrome has no scrobble from
        them in that time: their player app does not report plays, so a stream without a scrobble says nothing about a skip.
        Cached per run. False when it cannot be read (the old behaviour)."""
        if getattr(self, "_unreported", None) is None:
            self._unreported = False
            try:
                since = time.time() - PLAYS_QUIET_DAYS * 86400
                mine = self.mine()
                streamed = False
                if STREAMS_JSONL.exists():
                    with open(STREAMS_JSONL, "r", encoding="utf-8") as f:
                        for line in f:
                            try:
                                r = json.loads(line)
                            except ValueError:
                                continue
                            if r.get("t", 0) >= since and mine(r):
                                streamed = True
                                break
                if streamed and DB_COPY.exists():
                    conn = sqlite3.connect(DB_COPY)
                    try:
                        hit = conn.execute("SELECT 1 FROM scrobbles WHERE user_id = ? AND submission_time >= ? LIMIT 1",
                                           (self.nd_user(conn), since)).fetchone()
                    finally:
                        conn.close()
                    self._unreported = hit is None
            except Exception:
                self._unreported = False
        return self._unreported

    def get_signals(self, video_id: str) -> Dict:
        signals = {"scrobbles": 0, "days": set(), "starred": False, "skips": 0}
        if not DB_COPY.exists(): return signals
        
        conn = sqlite3.connect(DB_COPY)
        cursor = conn.cursor()
        me = self.nd_user(conn)
        
        # Scrobbles
        path_like = f"%{video_id}.mp3"
        mf_ids = [r[0] for r in cursor.execute("SELECT id FROM media_file WHERE path LIKE ?", (path_like,)).fetchall()]
        if mf_ids:
            placeholders = ",".join("?" * len(mf_ids))
            scrob_rows = cursor.execute(f"SELECT submission_time FROM scrobbles WHERE media_file_id IN ({placeholders}) AND user_id = ?", (*mf_ids, me)).fetchall()
            signals["scrobbles"] = len(scrob_rows)
            signals["times"] = [ts for (ts,) in scrob_rows]
            for (ts,) in scrob_rows:
                dt = datetime.datetime.fromtimestamp(ts, TZ_OFFSET)
                signals["days"].add(dt.date().isoformat())
            
            # Starred
            star = cursor.execute(f"SELECT starred FROM annotation WHERE item_id IN ({placeholders}) AND item_type='media_file' AND starred=1 AND user_id = ?", (*mf_ids, me)).fetchone()
            signals["starred"] = bool(star)
        conn.close()

        # Skips from nowplaying.jsonl
        # 15 Nov 2026: the current AmpSonic sends no Now Playing pings, so skips come from the stream log instead:
        # a stream of this song with no scrobble within 15 minutes of it starting counts as a skip.
        if mf_ids and STREAMS_JSONL.exists():
            conn = sqlite3.connect(DB_COPY)
            tags = {(normalize_string(a or ""), normalize_string(t or "")) for a, t in
                    conn.execute(f"SELECT artist, title FROM media_file WHERE id IN ({placeholders})", mf_ids)}
            scrob_ts = sorted(r[0] for r in conn.execute(
                f"SELECT submission_time FROM scrobbles WHERE media_file_id IN ({placeholders}) AND user_id = ?", (*mf_ids, me)))
            conn.close()
            last_t = -1e18
            streams = []
            mine = self.mine()
            with open(STREAMS_JSONL, "r", encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                        if mine(r):
                            streams.append(r)
                    except Exception:
                        continue
            for s in sorted(streams, key=lambda x: x["t"]):
                if (normalize_string(s.get("artist", "")), normalize_string(s.get("title", ""))) not in tags:
                    continue
                if s["t"] - last_t < 120:  # re-buffer/seek of the same play, not a new start
                    last_t = s["t"]
                    continue
                last_t = s["t"]
                if not any(s["t"] <= ts <= s["t"] + 900 for ts in scrob_ts):
                    signals["skips"] += 1
            return signals

        if NOWPLAYING_JSONL.exists():
            starts = []
            mine = self.mine()
            with open(NOWPLAYING_JSONL, "r", encoding="utf-8") as f:
                for line in f:
                    try:
                        d = json.loads(line)
                        if mine(d):
                            starts.append(d)
                    except Exception: continue
            
            track_starts = []
            all_starts = sorted(starts, key=lambda x: x['t'])
            prev_t = 0
            for i, s in enumerate(all_starts):
                # Filter session starts
                is_session_start = (s['t'] - prev_t > 1800)
                prev_t = s['t']
                
                # Check if this is our track
                # Note: nowplaying doesn't have video_id, we'd need to match by title/artist
                # But the prompt says "match by video id", implying nowplaying might have it or we infer it.
                # Since nowplaying has artist/title, we match against state.
                t_info = self.state["tracks"].get(video_id)
                if t_info and normalize_string(s['artist']) == normalize_string(t_info['artist']) and normalize_string(s['title']) == normalize_string(t_info['title']):
                    if not is_session_start:
                        # Check for scrobble within 10 mins
                        scrobbled = False
                        if mf_ids:
                            conn = sqlite3.connect(DB_COPY)
                            res = conn.execute(f"SELECT 1 FROM scrobbles WHERE media_file_id IN ({placeholders}) AND submission_time >= ? AND submission_time <= ? AND user_id = ?", (*mf_ids, s['t'], s['t'] + 600, me)).fetchone()
                            scrobbled = bool(res)
                            conn.close()
                        if not scrobbled:
                            signals["skips"] += 1
        return signals

    def browser_plays(self, video_id: str, since: float, scrobbled=()) -> List[float]:
        """23 Dec 2026: when this listener played a trial song in the browser (YouTube, through Web Scrobbler) since `since`. The judge
        only knew Navidrome's plays, so a song replayed on YouTube counted as never played and was removed. A listen within
        SAME_PLAY_S of a Navidrome play of the song is that play, seen twice."""
        if getattr(self, "_browser", None) is None:
            from sonomill.listening import ytlistens
            self._browser = {}
            for t, vid in ytlistens.plays(uid=self.uid):          # [] when it is switched off (YT_PLAYS=0) or can't be read
                self._browser.setdefault(vid, []).append(t)
        return [t for t in sorted(self._browser.get(video_id, [])) if t >= since and not any(abs(t - x) <= SAME_PLAY_S for x in scrobbled)]

    def judge(self, video_id: str) -> Tuple[str, str]:
        t = self.state["tracks"][video_id]
        if t["status"] != "trial": return t["status"], "Already decided"
        # 20 Dec 2026 (roadmap 68): the listener's own Keep / Not for me from the listener page comes before any score
        choice = (getattr(self, "choices", None) or {}).get(video_id)
        if choice == "keep": return "kept", "Kept by you"
        if choice == "drop": return "removed", "Not for you"
        
        signals = self.get_signals(video_id)
        if signals["starred"]: return "kept", "Starred by user"
        
        added_dt = datetime.datetime.fromisoformat(t["added"])
        age_days = day_age(self.now, added_dt)
        if self.plays_unreported():
            # DSC-02: without reported plays every trial would read as never played and be removed; wait instead
            return "trial", "This listener's app reports no plays; trial waits (not judged)"
        
        # Global activity check for rollover
        if not Path(DB_COPY).exists(): return t["status"], "No database copy yet"   # audit: connect() would create an empty DB
        conn = sqlite3.connect(DB_COPY)
        total_scrobs = conn.execute("SELECT COUNT(*) FROM scrobbles WHERE submission_time >= ? AND user_id = ?", (added_dt.timestamp(), self.nd_user(conn))).fetchone()[0]
        conn.close()
        
        limit = TRIAL_DAYS
        if t.get("rollover"): limit = TRIAL_DAYS + 7
        
        if age_days >= limit:
            if total_scrobs < 6 and not t.get("rollover"):
                t["rollover"] = True
                return "trial", "Low activity rollover (+7 days)"
            
            browser = self.browser_plays(video_id, added_dt.timestamp(), signals.get("times", ()))
            scrobs = signals["scrobbles"] + len(browser)
            days = len(signals["days"] | {datetime.datetime.fromtimestamp(b, TZ_OFFSET).date().isoformat() for b in browser})
            plays = f"{scrobs} plays" + (f" ({len(browser)} in the browser)" if browser else "")
            skips = signals["skips"]
            ratio = scrobs / (scrobs + skips) if (scrobs + skips) > 0 else 0
            
            if scrobs >= 3 and days >= 2 and ratio >= 0.6:
                return "kept", f"Score: {plays}, {days} days, {ratio:.2f} ratio"
            else:
                return "removed", f"Failed: {plays}, {days} days, {ratio:.2f} ratio"
                
        return "trial", "Trial ongoing"

    def mix(self, count: int, seed: Optional[int]):
        random.seed(seed if seed is not None else int(self.now.strftime("%Y%m%d")))
        trial_tracks = [vid for vid, info in self.state["tracks"].items() if info["status"] == "trial"]
        
        scored = []
        for vid in trial_tracks:
            info = self.state["tracks"][vid]
            added_dt = datetime.datetime.fromisoformat(info["added"])
            signals = self.get_signals(vid)
            
            is_week1 = (self.now - added_dt).days < 7 or signals["scrobbles"] < 3
            
            if is_week1:
                # 12 hour rule
                conn = sqlite3.connect(DB_COPY)
                mf_ids = [r[0] for r in conn.execute("SELECT id FROM media_file WHERE path LIKE ?", (f"%{vid}.mp3",)).fetchall()]
                last_t = 0
                if mf_ids:
                    p = ",".join("?"*len(mf_ids))
                    res = conn.execute(f"SELECT MAX(submission_time) FROM scrobbles WHERE media_file_id IN ({p}) AND user_id = ?", (*mf_ids, self.nd_user(conn))).fetchone()[0]
                    last_t = res or 0
                conn.close()
                
                if (self.now.timestamp() - last_t) < 12 * 3600:
                    continue
                score = -signals["scrobbles"] # Least exposed first
            else:
                a = 1.5 + signals["scrobbles"]
                b = 1.5 + 0.5 * signals["skips"]
                score = random.betavariate(a, b)
            
            # 23 Nov 2026: with no trial song ever played every score tied at 0 and the stable sort kept state order, so
            # "Daily - Discovery" showed the same 14 oldest songs from 16 Nov on and no new pick ever reached it. Ties now go
            # to the newest batch, then a daily shuffle (the seed above) so a batch larger than the list rotates.
            scored.append((score, added_dt.timestamp(), random.random(), vid))

        scored.sort(key=lambda x: x[:3], reverse=True)
        selection = [x[3] for x in scored[:count]]
        
        m3u = ["#EXTM3U"]
        tsv = ["video_id\tartist\ttitle\tscore"]
        for vid in selection:
            info = self.state["tracks"][vid]
            m3u.append(f"#EXTINF:-1,{info['artist']} - {info['title']}")
            m3u.append(f"Discovery Trial/{vid}.mp3")
            # Find score
            s = next(x[0] for x in scored if x[3] == vid)
            tsv.append(f"{vid}\t{info['artist']}\t{info['title']}\t{s}")
            
        with open(DIGEST_DIR / "trial-mix.m3u", "w", encoding="utf-8") as f:
            f.write("\n".join(m3u))
        with open(DIGEST_DIR / "trial-mix.tsv", "w", encoding="utf-8") as f:
            f.write("\n".join(tsv))
        print(f"Mix generated with {len(selection)} tracks.")

# ------------------------------------------------------------------------------------------------ Discovery v2 (23 Nov 2026)
# docs/designs/discovery-v2.md (approved, eng-reviewed). Candidates come from the YouTube Mix radio of each listener's own seed
# songs: their plays of the last 14 days (radio.py weights), then their stars, then the newest songs added to their YouTube
# playlists. Browser listens are a bonus (repeated ones go first; matched ones already count as plays), never required, so a
# listener whose app sends no plays still gets seeds. Each Mix row is checked (duration, AMV, owned, held, same song) and, when the
# model Python and memory allow, heard: a 45 s preview is fingerprinted like the library and scored against the seeds. Slots are
# filled by role (matches, fresh channels, other versions of songs you have) with at most 3 picks per seed. Similar
# artists only fill what is left (14 Dec 2026: the owner's Google Takeout fallback was removed). The old Last.fm "frontier" tag picks are gone.
# Plain `plan` previews and writes nothing; `plan --apply` writes state, plan-<cohort>.tsv and plan-<cohort>-skipped.tsv.
MIX_SEEDS = 12                 # seed songs per listener (radio.N_SEEDS)
MIX_DEPTH = 25                 # first entries read from each seed's YouTube Mix
PER_SEED_CAP = 3               # eng review R2: one seed's Mix supplies at most 3 picks
FRESH_SHARE = 0.2              # a fifth of the weekly cap for channels the listener has no song from (4 at 20, 2 at 10)
VERSION_SHARE = 0.1            # a tenth for other versions (slowed, sped up ...) of songs the listener has (2 at 20)
SEARCH_BAD_WORDS = ["1 hour", "mix", "playlist", "full album", "mashup", "nightcore", "8d", "reaction"]  # ytsearch results only (R4)
YT_ID = re.compile(r"[A-Za-z0-9_-]{11}")
AI_PY = _sp.AI / "venv" / "Scripts" / "python.exe"      # torch and transformers live here (embed-songs.py)
EMBED_SONGS = "sonomill.audio.embed_songs"
SOUND_DATA = "sonomill.audio.sound_data"                # the same for CLAP alone, in Sonomill's own Python (roadmap 85)
PREVIEW_DIR = _sp.AI / "tmp" / "discovery-previews"  # 45 s clips, deleted after scoring
TRIAL_VEC_DIR = _sp.AI / "embed-cache"           # discovery-<model>.npz: trial songs' vectors, kept apart from the
                                                               # library's so Radio and the mixes never pick a trial path by mistake
# Measured 23 Nov 2026 (T15): previews 2.0 s each, 4 at a time; 10 fingerprints (CLAP + MERT) 111 s including model loads.
# 24 previews keep a listener's sound check near 4 min, so three listeners stay inside the task's 1 h limit.
LISTEN_TOP = 24                # candidates previewed per listener
LISTEN_BUDGET_S = 300          # seconds for previews + fingerprints per listener; past it the Mix ranking stands
PREVIEW_SECONDS = 45           # the middle 45 s, the same part embed-songs.py fingerprints for library songs
LISTEN_FREE_GB = 6.0           # free RAM to make (lmroom.py) before fingerprints: embed-songs.py --clips needs 5 GiB to start
# 30 Dec 2026: on 28 Dec all three listeners' songs were ranked without it, because at that very moment the 8-minute sync ran or a
# model was in use. It now waits for that to be over and tries again, instead of giving up at the first no.
LISTEN_WAIT_S = 360            # seconds a listener's sound check waits, on top of its budget ...
LISTEN_RETRY_S = 30            # ... and how often it asks. run-discovery.ps1 sets DISCOVERY_WAIT_UNTIL (unix time): no waiting after it,
                               # so the last listener still fits in the task's 1 h limit
CLIPS_SKIPPED = 3              # embed_songs.py's exit code for "the pipeline is busy or memory is short"
LAST_PLAN = "last-plan.json"   # what the page says about the newest plan (feedhealth.py)
# what a note of listen_scores() means in plain words, and whether it is an unlucky moment (True) or how this install is set up
SOUND_OFF = (("DISCOVERY_LISTEN=0", "it is switched off", False), ("--no-listen", "it is switched off", False),
             ("no seed song has a vector", "there is no sound data of their songs yet", False),
             ("library vectors unreadable", "there is no sound data of their songs yet", False),
             ("model Python not found", "the sound models aren't installed", False),
             ("pipeline run active", "another Sonomill job was running", True), ("memory short", "there wasn't enough free memory", True),
             ("budget", "it ran out of time", True), ("previews downloaded", "too few previews could be downloaded", True))


def sound_off(note):
    """(why the sound check didn't run, in plain words, was it only that moment) from its note, None when it ran."""
    if note.startswith("sound check on"):
        return None
    return next(((words, moment) for part, words, moment in SOUND_OFF if part in note), ("it failed", True))


def _wait_until(now):
    """The time until which a sound check may wait for a busy computer."""
    try:
        return min(now + LISTEN_WAIT_S, float(os.environ["DISCOVERY_WAIT_UNTIL"]))
    except (KeyError, ValueError):
        return now + LISTEN_WAIT_S


def ytdlp_reason(err: str) -> str:
    """The most useful line of a yt-dlp error output (its last ERROR line, else its last line)."""
    lines = [l.strip() for l in (err or "").splitlines() if l.strip()]
    why = next((l for l in reversed(lines) if "ERROR" in l or "error:" in l), lines[-1] if lines else "")
    return why[:200] or "no error text"


def _read_tsv(path: Path) -> List[Dict[str, str]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    if not lines:
        return []
    head = lines[0].split("\t")
    return [dict(zip(head, l.split("\t"))) for l in lines[1:] if l.strip()]


def _starred_ids() -> List[str]:
    """This run's listener's starred songs (file stems = video ids), newest star first, from their own library only."""
    from sonomill.core import ndread
    con = ndread.connect(row_factory=None)
    try:
        lib, args = ndread.lib_sql("m", None, con)
        rows = con.execute("select m.path from annotation a join media_file m on m.id = a.item_id where a.item_type = 'media_file' "
                           "and a.starred = 1 and a.user_id = ? and m.missing = 0 and" + lib + " order by a.starred_at desc",
                           [ndread.user_id(None, con)] + args).fetchall()
    finally:
        con.close()
    return [Path(str(p).replace("\\", "/")).stem for (p,) in rows]


def _playlist_adds() -> List[str]:
    """Video ids from this run's listener's own YouTube playlists, newest add first (sources.py keeps playlist order and new
    adds come last), taken in turn from each playlist."""
    from sonomill.fetch import sources
    uid = _users.current()
    recs = [s for s in (_users.get(uid).get("sources") or []) if isinstance(s, dict) and s.get("id")]
    lists = [sources.membership(uid, s["id"]) for s in recs]
    out = []
    for k in range(max((len(l) for l in lists), default=0)):
        for l in lists:
            if k < len(l):
                out.append(l[-1 - k])
    return out


def taste_groups() -> Dict[str, str]:
    """{song id: the taste group it is in} from the taste layer (listening/taste.py); {} while that is off or has nothing."""
    try:
        from sonomill.listening import taste
        return {sid: str(row[0]) for sid, row in ((taste.profile() or {}).get("tracks") or {}).items()}
    except Exception:
        return {}


def play_seeds(plays, browser, now_ts: float, n: int, groups: Dict[str, str]) -> List[Tuple[str, float, str]]:
    """[(song id, weight, rung)]: the songs played in the last radio.WINDOW_DAYS, spread over the listener's tastes (24 Dec
    2026, roadmap 79a). browser: (time, video id) of songs played on YouTube that aren't in the library; one played twice or
    more can be a seed too, and together they count as a taste of their own."""
    from sonomill.mixes import radio
    top, _recent, _distinct = radio.pick_seeds(plays, now_ts, n=500)
    extra, times = collections.defaultdict(float), collections.Counter()
    for t, vid in browser:
        age = max(0.0, (now_ts - t) / 86400.0)
        if age <= radio.WINDOW_DAYS:
            extra[vid] += 0.5 ** (age / radio.HALF_LIFE)
            times[vid] += 1
    extra = {v: w for v, w in extra.items() if times[v] >= 2 and v not in dict(top)}
    group = dict(groups, **{v: "youtube" for v in extra})
    return [(v, w, "youtube" if v in extra else "plays") for v, w in _new.spread_seeds(list(top) + list(extra.items()), group, n)]


def _browser_songs() -> List[Tuple[float, str]]:
    from sonomill.listening import ytlistens
    return ytlistens.unmatched_plays()


def seed_ladder(now_ts: float, n: int = MIX_SEEDS, sources_out: Optional[list] = None,
                kept: Optional[List[str]] = None) -> List[Tuple[str, float, str]]:
    """[(video id, weight, rung)] for this run's listener (users.current()), at most n, heaviest first within each rung.
    Rungs: plays (14 days, recency-weighted, from every taste: play_seeds), then Discovery picks the listener kept
    with Keep (20 Dec 2026, roadmap 68: `kept`, newest first), then stars, then newest playlist adds.
    A rung that cannot be read is skipped and named; ids that are not YouTube ids are skipped. 30 Nov 2026: SoundCloud /
    Bandcamp songs (sc-/bc- keys, extsources.py) go to sources_out instead (at most n), for plan_week's step 2a."""
    out, seen = [], set()

    def add(vid, w, rung):
        if (sources_out is not None and vid and not YT_ID.fullmatch(vid) and vid not in seen and len(sources_out) < n
                and _is_source_key(vid)):
            seen.add(vid)
            sources_out.append((vid, float(w), rung))
            return
        if len(out) < n and vid and YT_ID.fullmatch(vid) and vid not in seen:
            seen.add(vid)
            out.append((vid, float(w), rung))

    try:
        from sonomill.mixes import radio
        for vid, w, rung in play_seeds(radio.read_plays(uid=None), _browser_songs(), now_ts, n, taste_groups()):
            add(vid, w, rung)
    except Exception as e:
        print(f"Seed ladder: plays unreadable ({e!r}); using the next rungs")
    for vid in kept or []:
        add(vid, 1.0, "kept")
    if len(out) < n:
        try:
            for vid in _starred_ids():
                add(vid, 1.0, "stars")
        except Exception as e:
            print(f"Seed ladder: stars unreadable ({e!r})")
    if len(out) < n:
        try:
            for i, vid in enumerate(_playlist_adds()):
                add(vid, max(0.3, 1.0 - 0.05 * i), "playlist")
        except Exception as e:
            print(f"Seed ladder: playlists unreadable ({e!r})")
    return out


def _extsources():
    """extsources.py (SoundCloud / Bandcamp), or None when it cannot load (Discovery then works as before)."""
    try:
        from sonomill.fetch import extsources
        return extsources
    except Exception:
        return None


def _same_song(artist: str, title: str):
    """A check for resolve(): the YouTube title holds the platform song's title, and its title or channel holds the artist
    (or the channel name sits inside a URL-style artist such as 'alexproductionsmusic'). Platform picks only."""
    want_t, want_a = normalize_string(title), normalize_string(artist)

    def ok(vtit: str, ch: str) -> bool:
        nt, nc = normalize_string(vtit), normalize_string(re.sub(r"\s*-\s*Topic$", "", ch or "", flags=re.I))
        if not want_t or want_t not in nt:
            return False
        return (not want_a) or want_a in nt + nc or (len(nc) >= 4 and nc in want_a)
    return ok


def _is_source_key(vid) -> bool:
    ext = _extsources()
    return bool(ext and ext.is_source_key(vid))


def mix_rows(seed: str):
    """([(video id, duration s or None, channel, title)], "") from the first MIX_DEPTH entries of the seed's YouTube Mix, or
    (None, reason) when the read fails. Read without cookies for every listener."""
    code, out = run_ytdlp(["--flat-playlist", "--playlist-end", str(MIX_DEPTH), "--print",
                           "%(id)s|%(duration)s|%(channel)s|%(title)s",
                           f"https://www.youtube.com/watch?v={seed}&list=RD{seed}"])
    if code != 0:
        return None, ytdlp_reason(out)
    rows = []
    for line in out.splitlines():
        parts = line.split("|", 3)                      # the title is last, so a "|" inside it is kept
        if len(parts) < 4 or not YT_ID.fullmatch(parts[0]) or parts[0] == seed:
            continue
        try:
            dur = float(parts[1])
        except ValueError:
            dur = None
        rows.append((parts[0], dur, "" if parts[2] == "NA" else parts[2], parts[3]))
    return rows, ""


def mix_candidates(seeds, read=None):
    """({video id: {score, best_rank, by_seed {seed: points}, dur, channel, title}}, [(seed, reason) whose read failed]).
    24 Dec 2026 (roadmap 79a): points come from a song's place in each Mix and add up over the seeds (newsongs.mix_points);
    before, the place didn't count and one much played seed outvoted the rest."""
    cands, failed = {}, []
    weights = {seed: w for seed, w, _rung in seeds}
    for seed, _w, _rung in seeds:
        rows, why = (read or mix_rows)(seed)
        if rows is None:
            failed.append((seed, why))
            continue
        for rank, (vid, dur, ch, title) in enumerate(rows):
            c = cands.setdefault(vid, {"places": {}, "best_rank": rank, "dur": dur, "channel": ch, "title": title})
            c["places"].setdefault(seed, rank)
            c["best_rank"] = min(c["best_rank"], rank)
    for c in cands.values():
        c["by_seed"], c["score"] = _new.mix_points(c.pop("places"), weights)
    return cands, failed


def download_previews(cands, work: Path, deadline: float) -> Dict[str, Path]:
    """{video id: mp3} of the middle PREVIEW_SECONDS of each candidate (4 at a time, no cookies); stops at the deadline."""
    from concurrent.futures import ThreadPoolExecutor

    def one(e):
        if time.time() > deadline:
            return None
        mid = (e["dur"] or 120.0) / 2
        a, b = max(0.0, mid - PREVIEW_SECONDS / 2), mid + PREVIEW_SECONDS / 2
        code, _ = run_ytdlp(["-x", "--audio-format", "mp3", "--audio-quality", "5", "--download-sections", f"*{a:.0f}-{b:.0f}",
                             "-o", str(work / "%(id)s.%(ext)s"), "--", e["vid"]])
        p = work / f"{e['vid']}.mp3"
        return (e["vid"], p) if code == 0 and p.exists() else None

    with ThreadPoolExecutor(4) as ex:
        return dict(r for r in ex.map(one, cands) if r)


def listen_scores(cands, seeds, groups=None, budget_s=LISTEN_BUDGET_S):
    """Step 2: ({video id: sound score}, note, {model: {video id: raw vector}}). Each candidate's preview is fingerprinted with
    the library's models and settings (embed-songs.py --clips, model Python) and compared with the listener's seed songs the way
    radio.py compares library songs (CLAP/MERT blend, centred on the library mean, seed-weighted cosine), taste by taste: the
    score is the one for the closest taste (groups: {seed: taste}; a seed without one stands alone). While another job runs or
    memory is short it waits and tries again (LISTEN_WAIT_S). Any missing piece, a computer that stays busy or the time budget
    gives ({}, reason, {}): the Mix ranking stands and the run goes on."""
    t0 = time.time()
    if os.environ.get("DISCOVERY_LISTEN", "1") == "0":
        return {}, "sound check off (DISCOVERY_LISTEN=0)", {}
    try:
        import numpy as np
        from sonomill.discovery import similar
        weights, _ = similar.pick_models("auto", 0.5)
        raw = {m: similar.load_vecs(m) for m in weights}
    except Exception as e:
        return {}, f"sound check off: library vectors unreadable ({e!r})", {}
    if not AI_PY.exists() and set(weights) != {"clap_general"}:     # roadmap 85: CLAP alone needs no model Python
        return {}, "sound check off: model Python not found", {}
    seed_w = [(s, w) for s, w, _ in seeds if all(s in raw[m] for m in weights)]
    if not seed_w or not cands:
        return {}, "sound check off: no seed song has a vector yet", {}
    work = PREVIEW_DIR / _users.current()
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    try:
        clips = download_previews(cands, work, t0 + budget_s * 0.6)
        if len(clips) < max(3, len(cands) // 2):
            return {}, f"sound check off: only {len(clips)} of {len(cands)} previews downloaded", {}
        listf, vecf = work / "clips.json", work / "vectors.npz"
        listf.write_text(json.dumps([str(p) for p in clips.values()]), encoding="utf-8")
        import subprocess
        from sonomill import audio
        cmd = audio.venv_command(AI_PY, EMBED_SONGS, ["--clips", listf, "--out", vecf, "--models", ",".join(weights)])
        if not AI_PY.exists():
            cmd = [sys.executable, "-m", SOUND_DATA, "clips", "--clips", str(listf), "--out", str(vecf)]
        t1 = time.time()
        until, waited = _wait_until(t1), 0.0
        while True:
            # 23 Nov 2026: LM Studio's 17 GB model sat in RAM (free 1.0 GiB < 5), so the check skipped every time. Unload idle
            # server models first (lmroom.py records how they were loaded); put them back below, or at the end of run-discovery.ps1.
            try:
                from sonomill.models import lmroom
                room = lmroom.make_room(LISTEN_FREE_GB, by="discovery " + _users.current())
            except Exception as e:
                room = f"room check failed ({e!r})"
            room = f" ({room})" if room else ""
            left = int(t0 + budget_s + waited - time.time())
            if left < 30:
                return {}, f"sound check off: previews used the {budget_s} s budget{room}", {}
            try:
                r = subprocess.run(cmd, cwd=str(BASE_DIR), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=left)
            except subprocess.TimeoutExpired:
                return {}, f"sound check off: fingerprints ran past the {budget_s} s budget{room}", {}
            if r.returncode != CLIPS_SKIPPED or time.time() + LISTEN_RETRY_S > until:
                break
            time.sleep(LISTEN_RETRY_S)                          # busy: nothing was fingerprinted, so this isn't the budget's time
            waited = time.time() - t1
        if waited:
            room = f", waited {int(waited)} s{room}"
        if r.returncode != 0 or not vecf.exists():
            return {}, "sound check off: " + ytdlp_reason((r.stdout or "") + "\n" + (r.stderr or "")) + room, {}
        z = np.load(vecf, allow_pickle=False)
        ids = [str(i) for i in z["ids"].tolist()]
        new = {m: {i: v for i, v in zip(ids, z[m]) if not np.isnan(v).any()} for m in weights if m in z.files}
        lib_ids = sorted(set.intersection(*[set(raw[m]) for m in weights]))
        taste = [(groups or {}).get(s) or s for s, _ in seed_w]
        G = np.array([[w if t == g else 0.0 for (_s, w), t in zip(seed_w, taste)] for g in dict.fromkeys(taste)], dtype=np.float64)
        G = G / G.sum(axis=1, keepdims=True)               # one row per taste: its seeds' share
        score = {}
        for m, wm in weights.items():
            mu = np.array([raw[m][i] for i in lib_ids], dtype=np.float32).mean(0)

            def unit(v):
                v = np.asarray(v, dtype=np.float32) - mu
                return v / (np.linalg.norm(v) + 1e-9)

            S = np.array([unit(raw[m][s]) for s, _ in seed_w])
            for vid, v in new.get(m, {}).items():
                score[vid] = score.get(vid, 0.0) + wm * (G @ (S @ unit(v)))
        full = [v for v in score if all(v in new.get(m, {}) for m in weights)]
        score = {v: float(np.max(score[v])) for v in full}
        return score, f"sound check on: {len(score)} of {len(cands)} candidates heard in {int(time.time() - t0)} s{room}", new
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if os.environ.get("DISCOVERY_KEEP_ROOM") != "1":      # run-discovery.ps1 sets it and restores once, after every listener
            try:
                from sonomill.models import lmroom
                lmroom.restore()
            except Exception:
                pass


def save_trial_vectors(new, keep) -> None:
    """Add the planned songs' preview vectors to discovery-<model>.npz (daily-mixes.py places trial songs with them)."""
    import numpy as np
    for m, d in new.items():
        f = TRIAL_VEC_DIR / f"discovery-{m}.npz"
        old = {}
        if f.exists():
            z = np.load(f, allow_pickle=False)
            old = dict(zip([str(i) for i in z["ids"].tolist()], list(z["vecs"])))
        old.update({k: v for k, v in d.items() if k in keep})
        if not old:
            continue
        keys = sorted(old)
        tmp = TRIAL_VEC_DIR / f"discovery-{m}.tmp.npz"
        np.savez(tmp, ids=np.array(keys), vecs=np.array([old[k] for k in keys], dtype=np.float32))
        replace_retry(tmp, f)


def plan_week(engine, now: datetime.datetime, cohort: str, apply: bool = False, listen: bool = True) -> int:
    """Choose this week's trial songs for this run's listener. Preview unless apply (eng review R3)."""
    if engine.state["weeks"].get(cohort, 0) >= WEEKLY_CAP:
        print("Cap reached for this week.")
        return 0

    lib = engine.get_library_tracks()
    if not lib: raise SystemExit("Library list came back empty (database copy missing?). Not planning, so songs you already own are not picked.")   # audit
    library_ids = {Path(str(r[3]).replace("\\", "/")).stem for r in lib if r[3]}
    try:
        library_ids.update(p.stem for p in LIBRARY_DIR.rglob("*.mp3") if p.is_file())
    except OSError:
        pass
    # 24 Dec 2026 (roadmap 79a): one filter says what isn't new (newsongs.Filter), here and in the listening test.
    new = _new.Filter(engine.state, lib, library_ids, now, _new.heard_before(getattr(engine, "uid", None) or _users.current()))
    ident, known_song, split, held = new.songid, new.known_song, new.split, new.known_video

    # 20 Dec 2026 (roadmap 68): what the listener kept or dropped from the card lately (choices.plan_signals)
    told = _choices.plan_signals(engine.state["tracks"], now)
    told_artists = {normalize_string(a) for a in told["artists"]}
    in_cohort = [t for t in engine.state["tracks"].values() if t.get("cohort") == cohort]
    cap_left = max(0, WEEKLY_CAP - len(in_cohort))
    planned, skipped = [], []
    seen_artists = {normalize_string(t.get("artist") or "") for t in in_cohort if t.get("artist")}
    seen_channels = {normalize_string(t.get("channel") or "") for t in in_cohort if t.get("channel")}

    def skip(vid, art, tit, src, reason):
        skipped.append((vid or "", art or "", tit or "", src, reason))

    def take(vid, art, tit, src, slot, extra=None):
        p = {"video_id": vid, "artist": art, "title": tit, "cohort": cohort, "added": now.isoformat(),
             "slot": slot, "source": src, "status": "planned"}
        p.update(extra or {})
        planned.append(p)
        new.pick(vid, art, tit)
        if art:
            seen_artists.add(normalize_string(art))
        if p.get("channel"):
            seen_channels.add(normalize_string(p["channel"]))

    def resolve(art, tit, url, src, strict=None, heard=False):
        """A row from a TSV or a similar artist -> (video id, artist, title, channel) or None (reason recorded).
        strict(video title, channel) -> bool, when given, must accept the result (platform picks: the same song only).
        heard: also turn down a song the listener has played before (for sources that promise something new)."""
        known = known_song(art, tit, heard)
        if known:
            skip("", art, tit, src, "you have played it before" if known == "heard" else
                 "same song as one you have, on trial or cooling down"); return None
        if new.picked_already(art, tit):
            skip("", art, tit, src, "a version of this song is already picked this week"); return None
        if art and normalize_string(art) in seen_artists:
            skip("", art, tit, src, "artist already picked this week"); return None
        if art and normalize_string(art) in told_artists:
            skip("", art, tit, src, "you said Not for me to this artist lately"); return None
        query = url if url else f"ytsearch5:{art} {tit} audio"
        code, out = run_ytdlp(["--flat-playlist", "--print", "%(id)s|%(duration)s|%(channel)s|%(title)s", "--", query])
        if code != 0:
            skip("", art, tit, src, "lookup failed: " + ytdlp_reason(out)); return None
        last = "no usable result"
        for line in out.splitlines():
            parts = line.split("|", 3)
            if len(parts) < 4:
                continue
            vid, vdur, ch, vtit = parts[0], parts[1], ("" if parts[2] == "NA" else parts[2]), parts[3]
            try:
                dur = float(vdur)
            except ValueError:
                last = "unknown duration (live or premiere)"; continue
            if dur < 90 or dur > 600:
                last = f"duration {int(dur)} s (90 to 600 s only)"; continue
            if not url and any(b in vtit.lower() for b in SEARCH_BAD_WORDS):
                last = "search result looks like a mix, reaction or the like"; continue   # an exact video you replayed is trusted
            if ident and ident.is_amv_edit(vtit):
                last = "AMV edit (owner rule: not music)"; continue
            if held(vid):
                last = "video already in your library, on trial or planned"; continue
            if known_song("", vtit):
                last = "same song as one you have (another upload)"; continue
            if new.in_parts(art, tit, vtit):
                last = "same song as one you have or one picked this week (another upload)"; continue
            if heard and vid in new.heard_ids:
                last = "you have played it before"; continue
            if strict and not strict(vtit, ch):
                last = "no YouTube upload of this exact song"; continue
            a, t = art, tit
            if not a or not (ident and ident.brackets_balanced(a) and ident.brackets_balanced(t)):
                a, t = split(vtit, ch)                    # 23 Nov 2026 (R1/R5): names from the real video title and channel
            return vid, (a or ch), t, ch
        skip("", art, tit, src, last)
        return None

    def same_version(artist, title):
        """_same_song(), and the same version too: a slowed song heard in a mix isn't answered with the original."""
        same = _same_song(artist, title)
        if not ident:
            return same
        want = ident.version(ident.fold(title))[:2]
        return lambda vtit, ch: same(vtit, ch) and ident.version(ident.fold(vtit))[:2] == want

    # 1. Songs you replayed in the browser lately go first (the only source the owner liked on 23 Nov).
    # 22 Dec 2026 (roadmap 48i step 3): a song heard inside a video mix you played (the "from" column says "mix") is offered on
    # its own, as an upload of that same song only (a search for a chapter's name can land on the mix itself), a few a week.
    # 24 Dec 2026 (roadmap 79a): they take at most newsongs.LISTEN_SHARE of the week, so there are always places for songs you
    # don't know yet: they had filled every week since November. What is left of them fills a week that stays short (2d).
    replays = iter([d for d in _read_tsv(CANDIDATES_TSV) if d.get("title")])

    def take_replays(limit):
        """Offer replayed songs until this week holds `limit` of them, it is full, or none is left."""
        while len(planned) < cap_left and sum(1 for t in in_cohort + planned if t.get("slot") == "listen") < limit:
            d = next(replays, None)
            if d is None:
                return
            if d.get("from") == "mix":
                if sum(1 for t in in_cohort + planned if t.get("source") == "video-mix") >= MIX_SONG_CAP:
                    continue
                r = resolve(d.get("artist", ""), d["title"], None, "video-mix", strict=same_version(d.get("artist", ""), d["title"]))
                if r:
                    take(r[0], r[1], r[2], "video-mix", "listen", {"channel": r[3]})
                continue
            r = resolve(d.get("artist", ""), d["title"], d.get("url"), "youtube-live")
            if r:
                take(r[0], r[1], r[2], "youtube-live", "listen", {"channel": r[3]})

    take_replays(round(WEEKLY_CAP * _new.LISTEN_SHARE))

    # 2. YouTube Mix radios of your own seed songs.
    src_seeds: list = []
    seeds = seed_ladder(now.timestamp(), sources_out=src_seeds, kept=told["kept"]) if len(planned) < cap_left else []

    # 2a. (30 Nov 2026) SoundCloud / Bandcamp seed songs: the platform's own related songs first, each resolved to the same
    # song's YouTube upload (trials are YouTube downloads) and labelled with its platform; at most PER_SEED_CAP per seed.
    # A seed whose platform gives nothing usable seeds the YouTube Mix through its YouTube match instead (picks labelled
    # <platform>-mix). Switches: extsources "soundcloud_discovery" / "bandcamp_discovery" / "discovery_youtube_mix".
    via = {}                                              # YouTube match id -> the SoundCloud / Bandcamp seed it stands for
    ext = _extsources() if src_seeds else None
    for key, w, rung in src_seeds:
        if not ext or len(planned) >= cap_left:
            break
        rec = ext.source_record(key)
        got = 0
        try:
            rel = ext.related(key)
        except Exception as e:
            rel = []
            skip(key, "", "", "platform", f"related songs unreadable ({type(e).__name__})")
        for c in rel:
            if got >= PER_SEED_CAP or len(planned) >= cap_left:
                break
            r = resolve(c["artist"], c["title"], None, c["label"], strict=_same_song(c["artist"], c["title"]), heard=True)
            if r:
                take(r[0], r[1], r[2], c["label"], "platform", {"channel": r[3], "seed": key, "platform_url": c["url"]})
                got += 1
        if got:
            continue
        try:
            m = ext.discovery_match(key)
        except Exception:
            m = None
        if m and YT_ID.fullmatch(m["id"]) and m["id"] not in {s for s, _w, _r in seeds}:
            via[m["id"]] = (key, rec.get("platform") or "platform")
            seeds.append((m["id"], w, f"{rung}+{rec.get('platform') or 'platform'}"))
        else:
            skip(key, rec.get("artist", ""), rec.get("title", ""), "platform",
                 "no related songs on its platform and no YouTube match for the Mix")
    cands, failed = mix_candidates(seeds) if seeds else ({}, [])
    for seed, why in failed:
        skip(seed, "", "", "mix", "Mix read failed for this seed: " + why)
    def names(credit):                                    # each credited name, normalised ("A • B" -> {"a", "b"})
        credit = re.sub(r"\s*-\s*Topic$|VEVO$", "", (credit or "").strip(), flags=re.I)
        parts = ident.artist_names(credit) if ident else [credit]
        return {normalize_string(p) for p in parts} | {normalize_string(credit or "")}

    lib_channels = set()
    for r in lib:
        lib_channels |= names(r[0])
    try:
        from sonomill.discovery import similar
        meta = similar.read_jsonl(similar.META)
        for i, m in meta.items():
            if i in library_ids:
                lib_channels |= names(m.get("channel"))
    except Exception:
        pass
    lib_channels.discard("")
    eligible = []
    for vid, c in sorted(cands.items(), key=lambda kv: (-kv[1]["score"], kv[1]["best_rank"])):
        art, tit = split(c["title"], c["channel"])
        art = art or c["channel"]
        reason = new.why_not(vid, art, tit, c["title"], c["dur"]) or (
            "same song as one you have, on trial or cooling down" if new.in_parts(art, tit, c["title"]) in ("library", "held") else "")
        if reason:                                            # R4: no title word list for Mix rows
            skip(vid, art, tit, "mix", reason)
            continue
        version = new.is_version(art, tit)
        fresh = not ((names(c["channel"]) | names(art)) - {""}) & lib_channels   # no credited name is in your library
        eligible.append({"vid": vid, "artist": art, "title": tit, "channel": c["channel"], "score": c["score"],
                         "by_seed": c["by_seed"], "version": version, "fresh": fresh, "dur": c["dur"], "raw": c["title"]})

    # 2b. Step 2: hear the best candidates when possible. 24 Dec 2026 (roadmap 79a): the Mixes' order stands, and sound moves a
    # song a little or drops one that is like none of your tastes; before, sound alone decided the order.
    sound_note, new_vecs, wanted = "sound check off (--no-listen)", {}, bool(eligible) and len(planned) < cap_left
    if listen and wanted:
        # a YouTube-match seed is heard as the SoundCloud / Bandcamp song itself (that one has library vectors)
        sound, sound_note, new_vecs = listen_scores(eligible[:LISTEN_TOP], [(via[s][0] if s in via else s, w, r) for s, w, r in seeds],
                                                    taste_groups())
        if sound:
            eligible, unlike = _new.by_sound(eligible, sound)
            for e in unlike:
                skip(e["vid"], e["artist"], e["title"], "mix", "sounds like none of your tastes")

    # 2c. Slots by role: other versions of songs you have, fresh channels, then the best matches; at most 3 per seed.
    quota = {"version": round(WEEKLY_CAP * VERSION_SHARE), "fresh": round(WEEKLY_CAP * FRESH_SHARE)}
    room = cap_left - len(planned)
    quota["match"] = max(0, room - quota["version"] - quota["fresh"])
    per_seed = collections.Counter()

    def main_seed(e):
        return max(e["by_seed"], key=e["by_seed"].get)

    def seed_cap(seed):
        """PER_SEED_CAP, one less for each pick from this seed the listener said Not for me to lately (68)."""
        return max(0, PER_SEED_CAP - told["seed_drops"].get(seed, 0))

    def blocked(e):
        if per_seed[main_seed(e)] >= seed_cap(main_seed(e)):
            if told["seed_drops"].get(main_seed(e)):
                return "its seed gave picks you said Not for me to lately"
            return f"its seed already gave {PER_SEED_CAP} picks this week"
        if e["artist"] and normalize_string(e["artist"]) in told_artists:
            return "you said Not for me to this artist lately"
        if e["channel"] and normalize_string(e["channel"]) in seen_channels:
            return "channel already picked this week"
        if e["artist"] and normalize_string(e["artist"]) in seen_artists:
            return "artist already picked this week"
        if new.picked_already(e["artist"], e["title"]) or new.in_parts(e["artist"], e["title"], e["raw"]) == "picked":
            return "a version of this song is already picked this week"
        return ""

    def put(e, role):
        per_seed[main_seed(e)] += 1
        extra = {"channel": e["channel"], "seed": main_seed(e), "mix_score": round(e["score"], 3)}
        if e.get("sound") is not None:
            extra["sound"] = round(e["sound"], 4)
        src = "mix"
        if main_seed(e) in via:                            # 2a's fallback: the Mix of a SoundCloud / Bandcamp seed's match
            extra["seed"], src = via[main_seed(e)][0], via[main_seed(e)][1] + "-mix"
            extra["seed_match"] = main_seed(e)
        take(e["vid"], e["artist"], e["title"], src, role, extra)

    later = []
    for e in eligible:
        if len(planned) >= cap_left:
            later.append(e)
            continue
        why = blocked(e)
        if why:
            skip(e["vid"], e["artist"], e["title"], "mix", why)
            continue
        role = next((r for r, ok in (("version", e["version"]), ("fresh", e["fresh"]), ("match", True)) if ok and quota[r] > 0), None)
        if role is None:
            later.append(e)
            continue
        quota[role] -= 1
        put(e, role)
    for e in later:                                   # role quotas left slots open: fill them in rank order
        if len(planned) >= cap_left:
            skip(e["vid"], e["artist"], e["title"], "mix", "ranked below this week's picks")
            continue
        why = blocked(e)
        if why:
            skip(e["vid"], e["artist"], e["title"], "mix", why)
            continue
        put(e, "match")

    # 2d. Still room: more of the songs you replayed (see 1).
    take_replays(WEEKLY_CAP)

    # 3. Only if the week is still short: songs the listener plays elsewhere and doesn't have, from the taste sources they
    # connected themselves (15 Dec 2026, roadmap 42a, taste_sources.py), at most a quarter of the weekly trial songs; then
    # songs by similar artists (neighbours.py: Deezer, and Last.fm for a key with Pro).
    try:
        from sonomill.listening import taste_sources
        room = min(cap_left - len(planned), taste_sources.discovery_limit(WEEKLY_CAP))
        for art, tit, why, src in taste_sources.discovery_picks(engine.uid, lambda a, t: bool(known_song(a, t)), room):
            if len(planned) >= cap_left:
                break
            r = resolve(art, tit, None, "taste-" + src, strict=_same_song(art, tit))
            if r:
                take(r[0], r[1], r[2], "taste-" + src, "fallback", {"channel": r[3], "why": why})
    except Exception as e:
        print(f"Taste sources not used for Discovery ({type(e).__name__}: {e})")
    if len(planned) < cap_left and engine.near:
        artist_counts = collections.Counter(r[0] for r in lib if r[0])
        for artist, _n in artist_counts.most_common(10):
            if len(planned) >= cap_left:
                break
            for name, titles in engine.near.around(artist):
                if len(planned) >= cap_left:
                    break
                for title in titles:
                    r = resolve(name, title, None, "similar", heard=True)
                    if r:
                        take(r[0], r[1], r[2], "similar", "fallback", {"channel": r[3], "why": "similar to %s" % artist})
                        break

    # Report: what was used, what was picked, why the rest was not.
    rungs = collections.Counter(r for _, _, r in seeds)
    print(f"Seeds: {len(seeds)} ({', '.join(f'{k} {v}' for k, v in rungs.items()) or 'none'}); "
          f"Mix reads failed: {len(failed)}; Mix songs seen: {len(cands)}, usable: {len(eligible)}; {sound_note}")
    replayed = sum(1 for p in planned if p["slot"] == "listen")
    print(f"Songs you replayed: {replayed}; new ones: {len(planned) - replayed}")
    print("Picks per seed: " + (", ".join(f"{s} {n}" for s, n in per_seed.most_common()) or "none"))
    for p in planned:
        print(f"  {p['slot']:8} {p['source']:12} {p['video_id']}  {p['artist']} - {p['title']}")
    reasons = collections.Counter(r[4].split(":")[0] for r in skipped)
    print(f"Skipped {len(skipped)}: " + ("; ".join(f"{k} {v}" for k, v in reasons.most_common(8)) or "none"))
    if not apply:
        for s in skipped[:15]:
            print(f"  skipped {s[3]:12} {s[0] or '-':11}  {s[1]} - {s[2]}: {s[4]}")
        print(f"Preview only: {len(planned)} tracks would be planned for {cohort}; nothing written (add --apply to write).")
        return 0

    clean = lambda s: str(s or "").replace("\t", " ").replace("\n", " ")
    with open(DIGEST_DIR / f"plan-{cohort}.tsv", "w", encoding="utf-8") as f:
        f.write("video_id\tartist\ttitle\tslot\tsource\tseed\tsound\n")
        for p in planned:
            f.write("\t".join(clean(x) for x in (p["video_id"], p["artist"], p["title"], p["slot"], p["source"],
                                                  p.get("seed", ""), p.get("sound", ""))) + "\n")
            engine.state["tracks"][p["video_id"]] = p
    with open(DIGEST_DIR / f"plan-{cohort}-skipped.tsv", "w", encoding="utf-8") as f:
        f.write("video_id\tartist\ttitle\tsource\treason\n")
        for s in skipped:
            f.write("\t".join(clean(x) for x in s) + "\n")
    if new_vecs:
        try:
            save_trial_vectors(new_vecs, {p["video_id"] for p in planned})
        except Exception as e:
            print(f"Trial vectors not saved ({e!r}); the mixes place these songs the old way")
    off = sound_off(sound_note) if wanted else None
    try:
        atomic_write_json(DIGEST_DIR / LAST_PLAN, {"t": int(time.time()), "cohort": cohort, "planned": len(planned), "sound": wanted and not off,
                                                  "why": off[0] if off else "", "moment": bool(off and off[1])})
    except OSError:
        pass                                              # only the page's words are lost
    engine.save()
    if off and off[1]:
        print(f"These songs were ranked without the sound check, because {off[0]}")
    print(f"Planned {len(planned)} tracks for {cohort}")
    return 0



def main():
    if os.environ.get("DISCOVERY") == "0":
        print("disabled")
        return 0
        
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["status", "plan", "fetch", "judge", "mix", "report", "promote"])
    parser.add_argument("video_id", nargs="?", help="YouTube id for the promote command")
    parser.add_argument("--apply", action="store_true",
                        help="write the result (plan, fetch, judge); without it each command only shows what it would do")
    parser.add_argument("--no-listen", action="store_true",
                        help="plan: skip the sound check (45 s previews) and rank by the YouTube Mix alone")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--now")
    parser.add_argument("--count", type=int, default=12)
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    now = datetime.datetime.fromisoformat(args.now) if args.now else get_now()
    if now.tzinfo is None: now = now.replace(tzinfo=TZ_OFFSET)
    
    DIGEST_DIR.mkdir(parents=True, exist_ok=True)
    if args.command == "promote":
        if not args.video_id:
            parser.error("promote requires a YouTube video id")
        return promote_to_main_playlist(args.video_id, now)
    engine = DiscoveryEngine(now)
    cohort = get_cohort(now)

    if args.command == "status":
        stats = collections.Counter(t["status"] for t in engine.state["tracks"].values())
        used = engine.state["weeks"].get(cohort, 0)
        print(f"Cohort: {cohort}")
        print(f"Cap used this week: {used}/{WEEKLY_CAP}")
        for s, c in stats.items():
            print(f"{s.capitalize()}: {c}")

    elif args.command == "plan":
        # 23 Nov 2026 (Discovery v2): plain `plan` previews and writes nothing; `plan --apply` writes (eng review R3).
        return plan_week(engine, now, cohort, apply=args.apply, listen=not args.no_listen)

    elif args.command == "fetch":
        planned = [vid for vid, t in engine.state["tracks"].items() if t["status"] == "planned"]
        used = engine.state["weeks"].get(cohort, 0)
        failed = []   # 23 Nov 2026 (DX review): a failed download makes fetch exit 1, so run.log no longer shows "exit 0"

        for vid in planned:
            if used >= WEEKLY_CAP: break
            if STOP_FILE.exists():
                print("STOP file detected. Aborting.")
                break
                
            t = engine.state["tracks"][vid]
            print(f"Downloading {t['artist']} - {t['title']} ({vid})")
            if args.apply:
                keep_path = KEEP_DIR / f"{vid}.mp3"
                trial_path = TRIAL_DIR / f"{vid}.mp3"
                if keep_path.exists() or _held_elsewhere(vid):
                    t["status"] = "kept"
                    t["decided"] = now.isoformat()
                    t["reason"] = "Already present in the main library before Discovery fetch"
                    if _users.current() == _users.OWNER_UID:
                        t["owner_playlist"] = True
                    engine.save()
                    print(f"Already in the main library; marked kept: {vid}")
                    continue
                if trial_path.exists():
                    if t.get("status") == "planned":
                        used += 1
                    t["status"] = "trial"
                    engine.state["weeks"][cohort] = used
                    engine.save()
                    print(f"Trial file already exists; skipped duplicate download: {vid}")
                    continue

                lock = acquire_id_lock(vid)
                if lock is None:
                    print(f"Another sync owns {vid}; deferred this download.")
                    continue
                try:
                    # Recheck after taking the shared id lock: the playlist sync may have won the race.
                    if keep_path.exists():
                        t["status"] = "kept"
                        t["decided"] = now.isoformat()
                        t["reason"] = "Added to the owner's main YouTube playlist during Discovery fetch"
                        engine.save()
                        print(f"Now in the main library; marked kept: {vid}")
                        continue
                    if trial_path.exists():
                        if t.get("status") == "planned":
                            used += 1
                        t["status"] = "trial"
                        engine.state["weeks"][cohort] = used
                        engine.save()
                        print(f"Trial file appeared during fetch; skipped duplicate download: {vid}")
                        continue
                    # 23 Nov 2026 (DX review): "--" ends the options, so an id that starts with "-" is not read as flags.
                    # "-Fp0aTedjwI" (Gorillaz, Feel Good Inc.) failed on 16 and 23 Nov with "account username missing".
                    # 30 Nov 2026 (packaging): cookies from config "ytdlp_cookies"; the output path is built portably (it was "\\").
                    ck = _sp.ytdlp_cookie_args()
                    cmd = ck + ["-x", "--audio-format", "mp3",
                           "--audio-quality", "0", "-o", str(TRIAL_DIR / "%(id)s.%(ext)s"), "--", vid]
                    if _users.current() != _users.OWNER_UID:
                        cmd = cmd[len(ck):]    # never the owner's cookies for another listener (plan 7 q2)
                        TRIAL_DIR.mkdir(parents=True, exist_ok=True)
                    mine = bool(ck) and _users.current() == _users.OWNER_UID
                    if _ytwait.left(mine):       # 22 Dec 2026: YouTube asked this connection to sign in a while ago
                        print("Downloads wait: YouTube wants this connection to sign in. The songs stay planned for the next run.")
                        failed.append(vid)
                        break
                    code, err = run_ytdlp(cmd)
                    if code and mine and _sources.cookie_trouble(err):    # no Firefox on this PC: like the sync, once without
                        code, err = run_ytdlp(cmd[len(ck):])
                    if code and _ytwait.is_bot_check(err):
                        _ytwait.note(err, mine)
                        print(f"Failed to download {vid}: YouTube wants this connection to sign in. The rest stays planned for the next run.")
                        failed.append(vid)
                        break
                    if code == 0 and trial_path.exists():
                        tag_trial_file(trial_path, t["artist"], t["title"], vid)
                        t["status"] = "trial"
                        used += 1
                        engine.state["weeks"][cohort] = used   # persist per song so a crash cannot lose the weekly cap
                        engine.save()
                        time.sleep(5)
                    else:
                        why = ytdlp_reason(err) if code else "yt-dlp exited 0 but no file appeared at %s" % trial_path
                        print(f"Failed to download {vid} (yt-dlp exit {code}): {why}")
                        failed.append(vid)
                finally:
                    try:
                        lock.unlink()
                    except FileNotFoundError:
                        pass
            else:
                if (KEEP_DIR / f"{vid}.mp3").exists():
                    print("[DRY RUN] Already in the main library; would mark kept")
                elif (TRIAL_DIR / f"{vid}.mp3").exists():
                    print("[DRY RUN] Trial file already exists; would skip duplicate download")
                else:
                    print("[DRY RUN] Would download")
                
        engine.state["weeks"][cohort] = used
        engine.save()
        if failed:
            print(f"{len(failed)} download(s) failed: {', '.join(failed)}. They stay planned and are retried next run.")
            return 1

    elif args.command == "judge":
        engine.choices = _choices.pending(DIGEST_DIR, engine.state["tracks"])   # 68: the listener's Keep / Not for me
        if args.apply:
            for vid in settle_moved(engine.state, now, engine.choices):
                print(f"Recorded now: {vid} was {engine.state['tracks'][vid]['status']} by an earlier check that stopped half way")
        trial_tracks = [vid for vid, t in engine.state["tracks"].items() if t["status"] == "trial"]
        for vid in trial_tracks:
            new_status, reason = engine.judge(vid)
            t = engine.state["tracks"][vid]
            if new_status != "trial":
                print(f"Result for {t['artist']} - {t['title']}: {new_status} ({reason})")
                src = TRIAL_DIR / f"{vid}.mp3"
                dst = (KEEP_DIR if new_status == "kept" else REMOVED_DIR) / f"{vid}.mp3"
                where = None if src.exists() or dst.exists() else gone(engine, vid)
                if where:                          # its file was cleaned up by hand: this trial would never end
                    new_status, reason = ("removed" if where == "removed" else "kept"), GONE[where]
                    print(f"No file for {vid} in the trial folder; {new_status}: {reason}")
                if args.apply:
                    if not where and not move_file(src, dst, True):
                        # DSC-02: the file did not move, so the decision is not recorded; the next judge tries again
                        print(f"Not recorded: {vid} stays a trial because its file was not moved")
                        continue
                    if new_status != "kept":
                        _cool_down(engine.state, vid, t, now)
                    t["status"] = new_status
                    t["decided"] = now.isoformat()
                    t["reason"] = reason
                    if vid in engine.choices:
                        t["choice"] = engine.choices[vid]   # 68: the next plans read this (choices.plan_signals)
                    engine.save()   # audit: the file is already moved, so record the decision now, not at the end
                else:
                    print(f"[DRY RUN] Would set to {new_status}")
        if args.apply:          # 23 Nov 2026 (DSC-02): a dry run writes no state (judge() may set a rollover in memory)
            engine.save()

    elif args.command == "mix":
        engine.mix(args.count, args.seed)

    elif args.command == "report":
        stats = collections.Counter(t["status"] for t in engine.state["tracks"].values())
        lines = [f"# Discovery Report - {now.date()}", f"Total Tracks: {len(engine.state['tracks'])}"]
        for s, c in stats.items(): lines.append(f"- {s.capitalize()}: {c}")
        with open(REPORT_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        print("Report written.")

    return 0

if __name__ == "__main__":
    sys.exit(main())
