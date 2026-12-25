r"""The slow work of the blind listening test (25 Dec 2026, roadmap 79b): listening_test.py has the rules and the files.

The dashboard starts this as a program of its own, for the listener whose test it is (SONO_UID). It looks at test.json and does
whatever comes next:

  1. draw     seed songs from every taste, and the public Mix of each
  2. lists    once every seed's own Mix is saved: both sides' queues, by the same filter (newsongs.Filter), the same limit per
              artist and channel, and Sonomill's side in the weekly plan's own order (newsongs.mix_points and by_sound)
  3. songs    the songs of a sitting, fetched the same way for both sides, set to one loudness and stripped of their names

Reads YouTube the way Discovery does, without an account. Writes only digest\listening-test\ and <ai>\tmp\listening-test.

    python -m sonomill.discovery.listening_test_run [--sitting N]
"""
import argparse
import datetime
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import sonomill.discovery  # noqa: F401  (puts the app folder on the import path)
from sonomill.discovery import engine, listening_test as T, newsongs

SAME_DAY_S = 20 * 3600       # public Mixes older than this are read again when the lists are made
SOUND_PER_SEED = 4           # the best songs of each seed that get a sound check
SOUND_BUDGET_S = 1800
WORKERS = 3
LOUD, PEAK = -16.0, -1.0     # every song is played at this loudness (LUFS), its peaks under this
FREE_GB = 2.0
REFUSED = re.compile(r"not a bot|429|too many requests|sign in to confirm you", re.I)
SAME = ("same", "ambiguous", "id")


class Problem(Exception):
    """The work can't go on; the text says why, for the page."""


class Job:
    """job.json: how far this is. A beat every few seconds tells the page that it is still alive."""
    def __init__(self, what):
        self.d = {"what": what, "state": "running", "text": "Starting", "done": None, "total": None, "pid": os.getpid()}
        self.lock, self.stop = threading.Lock(), threading.Event()
        self._save()
        threading.Thread(target=self._beat, daemon=True).start()

    def _save(self):
        with self.lock:
            T.write("job.json", dict(self.d, at=time.time()))

    def _beat(self):
        while not self.stop.wait(10):
            if T.read("test.json"):
                self._save()

    def say(self, text, done=None, total=None):
        self.d.update(text=text, done=done, total=total)
        self._save()

    def close(self, error=""):
        self.stop.set()
        self.d.update(state="failed" if error else "done", error=error)
        self._save()


# ------------------------------------------------------------------------------------------------ 1. seeds
def known(test, now):
    """(the filter both sides use, Discovery's state). Songs of earlier tests count as heard."""
    eng = engine.DiscoveryEngine(now, uid=test["uid"])
    lib = eng.get_library_tracks()
    if not lib:
        raise Problem("Your library came back empty, so nothing can tell which songs are new to you.")
    ids = {os.path.splitext(os.path.basename(str(r[3]).replace("\\", "/")))[0] for r in lib if r[3]}
    heard_ids, names = newsongs.heard_before(test["uid"])
    used = T.read("used.json", [])
    return newsongs.Filter(eng.state, lib, ids, now, (set(heard_ids) | {u[0] for u in used}, list(names) + [(u[1], u[2]) for u in used])), eng.state


def names_of(ids, uid):
    """{video id: a name to show} for the seeds."""
    from sonomill.tags import songid
    out = {r[3]: "%s - %s" % (r[2], r[1]) if r[2] else r[1] for r in songid.load_library() if r[3] in ids}
    try:
        from sonomill.listening import ytlistens
        for r in ytlistens.read_listens(uid=uid):
            v = songid.video_id(r.get("origin_url"))
            if v in ids and v not in out:
                out[v] = " - ".join(x for x in (r.get("artist"), r.get("title")) if x)
    except Exception as e:
        print("Browser listens not used for names (%s)" % type(e).__name__)
    return out


def new_ones(rows, F, limit=None, look_up=None):
    """The songs of a Mix that are new to the listener, in the Mix's order. rows: (video id, seconds or None, channel, title).
    look_up(id) fills in what a saved page didn't say."""
    out = []
    for vid, dur, channel, title in rows:
        if limit and len(out) >= limit:
            break
        if F.known_video(vid) or vid in F.heard_ids:
            continue
        if look_up and (dur is None or not title):
            dur, channel, title = look_up(vid) or (None, channel, title)
        artist, name = F.split(title, channel)
        artist = artist or channel
        if title and not F.why_not(vid, artist, name, title, dur):
            out.append({"vid": vid, "artist": artist, "title": name, "channel": channel, "dur": dur})
    return out


def read_public(ids, job):
    """{seed: rows} of the public Mixes that could be read."""
    out, done = {}, 0
    with ThreadPoolExecutor(WORKERS) as ex:
        for seed, (rows, _why) in zip(ids, ex.map(engine.mix_rows, ids)):
            done += 1
            job.say("Reading YouTube's public Mixes", done, len(ids))
            if rows:
                out[seed] = [list(r) for r in rows]
    return out


def one_version(found, uid, F):
    """found without a second version of a song that is already in it: the first, played most, stays. Library songs go by their
    family, songs only played on YouTube by their name."""
    from sonomill.tags import songid
    names, out = names_of({s for s, _w, _r in found}, uid), []
    F.picked = []
    for s in songid.one_per_family(found, songid.family_map(uid), key=lambda r: r[0]):
        name = names.get(s[0], "")
        if name and F.picked_already("", name):
            continue
        F.pick(s[0], "", name)
        out.append(s)
    F.picked = []
    return out


def choose_seeds(uid, F, now, kept):
    """The seeds and the spare ones, one version of each song (25 Dec 2026: a test had two versions of one song among its 18)."""
    n = want = T.SEEDS + T.SPARE_SEEDS
    while True:
        got = engine.seed_ladder(now.timestamp(), n=want, kept=kept)
        out = one_version(got, uid, F)
        if len(out) >= n or len(got) < want:                     # enough, or there are no more songs to ask for
            return out
        want += n - len(out)


def draw(test, job, now):
    job.say("Choosing songs you play from each of your tastes")
    F, state = known(test, now)
    from sonomill.discovery import choices
    found = choose_seeds(test["uid"], F, now, choices.plan_signals(state["tracks"], now)["kept"])
    if len(found) < T.SEEDS:
        raise Problem("The test needs %d songs you play from YouTube to start from, and found %d. Play some more music first." % (T.SEEDS, len(found)))
    public = read_public([s for s, _w, _r in found], job)
    if not public:
        raise Problem("YouTube didn't answer. Try again later.")
    names = names_of({s for s, _w, _r in found}, test["uid"])
    seeds = []
    for sid, w, rung in found:
        s = {"id": sid, "name": names.get(sid) or sid, "weight": w, "rung": rung}
        if sid not in public:
            s["out"] = "its public Mix couldn't be read"
        elif len(new_ones(public[sid], F, T.NEED)) < T.NEED:
            s["out"] = "its public Mix has too few songs that are new to you"
        seeds.append(s)
    test.update(seeds=seeds, public=public, drawn=time.time())
    if len(T.asked(test)) < T.SEEDS:
        raise Problem("Only %d of your songs have a Mix with enough new songs, and the test needs %d." % (len(T.asked(test)), T.SEEDS))
    T.write("test.json", test)


# ------------------------------------------------------------------------------------------------ 2. the two sides
def look_up(vid):
    """(seconds, channel, title) of one video, or None."""
    code, out = engine.run_ytdlp(["--skip-download", "--no-playlist", "--print", "%(duration)s|%(channel)s|%(title)s", "--", vid])
    parts = out.strip().split("\n")[-1].split("|", 2) if code == 0 else []
    try:
        return float(parts[0]), "" if parts[1] == "NA" else parts[1], parts[2]
    except (IndexError, ValueError):
        return None


def queues(seeds, options, F, held_back=()):
    """{seed: its songs, best first}. options: {seed: [song, best first]}. The seeds take turns, so no seed takes the good ones
    from the others; one song in any version, and one per artist and channel in a sitting (held_back: artists said "Not for me" to)."""
    F.picked = []
    at = {s: T.sitting_of(i) for i, s in enumerate(seeds)}
    names = {n: set() for n in at.values()}
    norm, held = engine.normalize_string, {engine.normalize_string(a) for a in held_back}
    left, out = {s: list(options[s]) for s in seeds}, {s: [] for s in seeds}
    for _turn in range(T.PER_SEED + T.SPARES):
        for s in seeds:
            while left[s]:
                c = left[s].pop(0)
                who = {norm(c["artist"] or ""), norm(c["channel"] or "")} - {""}
                if who & (names[at[s]] | held) or F.known_video(c["vid"]) or F.picked_already(c["artist"], c["title"]):
                    continue
                out[s].append(c)
                F.pick(c["vid"], c["artist"], c["title"])
                names[at[s]] |= who
                break
    F.picked = []
    return out


def recipe(test, seeds, F, job):
    """({seed: Sonomill's songs, best first}, what the sound check said): the weekly plan's order over the same seeds' public Mixes."""
    weighted = [(s["id"], s["weight"], s["rung"]) for s in seeds]
    cands, _failed = engine.mix_candidates(weighted, read=lambda sid: ([tuple(r) for r in test["public"].get(sid) or ()], ""))
    ranked = []
    for vid, c in sorted(cands.items(), key=lambda kv: (-kv[1]["score"], kv[1]["best_rank"])):
        got = new_ones([(vid, c["dur"], c["channel"], c["title"])], F)
        if got:
            ranked.append(dict(got[0], score=c["score"], seeds=set(c["by_seed"])))
    best, count = [], {}
    for c in ranked:                                             # the best few of every seed are worth a sound check
        if any(count.get(s, 0) < SOUND_PER_SEED for s in c["seeds"]):
            best.append(c)
            for s in c["seeds"]:
                count[s] = count.get(s, 0) + 1
    job.say("Listening to %d of Sonomill's songs" % len(best))
    sound, note, _v = engine.listen_scores(best, weighted, engine.taste_groups(), budget_s=SOUND_BUDGET_S)
    if sound:
        ranked, _unlike = newsongs.by_sound(ranked, sound)
    return {s["id"]: [c for c in ranked if s["id"] in c["seeds"]] for s in seeds}, note


def freeze(test, seeds, yours, sono, note):
    """test["plan"]: a name nobody can read for every song, one for a song both sides chose, and a random place in its sitting."""
    from sonomill.tags import songid
    songs, by_vid, index = {}, {}, []
    lists = {"youtube": {}, "sonomill": {}}
    for side, got in (("youtube", yours), ("sonomill", sono)):
        same = songid.Library([(k, c["title"], c["artist"], c["vid"], 0, i) for i, (k, c) in enumerate(index)]) if index else None
        for s in seeds:
            lists[side][s["id"]] = []
            for c in got[s["id"]]:
                key = by_vid.get(c["vid"])
                if not key and same:
                    hit = same.match(c["title"], c["artist"])
                    key = hit["item"]["id"] if hit["how"] in SAME else None
                if not key:
                    key = T.new_key()
                    songs[key] = {"vid": c["vid"], "artist": c["artist"] or "", "title": c["title"], "order": random.SystemRandom().random()}
                    by_vid[c["vid"]] = key
                    if side == "youtube":
                        index.append((key, c))
                if key not in lists[side][s["id"]]:
                    lists[side][s["id"]].append(key)
    test["plan"] = {"at": time.time(), "rank": newsongs.RANK, "sound": note, "songs": songs, "queues": lists,
                    "sitting": {s["id"]: T.sitting_of(i) for i, s in enumerate(seeds)}}


def lists(test, job, now):
    """Check what was saved; True once both sides' lists are made."""
    job.say("Looking for songs that are new to you")
    F, state = known(test, now)
    options, waiting = {}, 0
    while True:                                                  # a seed set aside brings the next one in, which may be saved already
        fresh = [s for s in T.asked(test) if s["id"] not in options]
        waiting, changed = 0, False
        for i, s in enumerate(fresh):
            mix = T.read("mixes/%s.json" % s["id"])
            if not mix:
                waiting += 1
                continue
            job.say("Looking for songs that are new to you", i + 1, len(fresh))
            got = new_ones([(r["id"], r["seconds"], r["channel"], r["title"]) for r in mix["rows"]], F, look_up=look_up)
            enough = len(got) >= T.NEED
            if not enough and len(test["seeds"]) - sum(1 for x in test["seeds"] if x.get("out")) > T.SEEDS:
                s.update(out="Its Mix has %d song%s that %s new to you, and %d are needed." % (len(got), "" if len(got) == 1 else "s", "is" if len(got) == 1 else "are", T.NEED), told=True)
                changed = True
                continue
            s["state"] = "ok"                                    # no spare seed left: use what there is
            options[s["id"]] = got
        if not changed:
            break
    T.write("test.json", test)
    if waiting:
        return False
    seeds = T.asked(test)
    if time.time() - test["drawn"] > SAME_DAY_S:
        test["public"].update(read_public([s["id"] for s in seeds], job))
        test["drawn"] = time.time()
    from sonomill.discovery import choices
    no = choices.plan_signals(state["tracks"], now)["artists"]
    ids = [s["id"] for s in seeds]
    ranked, note = recipe(test, seeds, F, job)
    freeze(test, seeds, queues(ids, options, F, no), queues(ids, ranked, F, no), note)
    T.write("test.json", test)
    return True


# ------------------------------------------------------------------------------------------------ 3. songs
def ffmpeg():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise Problem("ffmpeg isn't installed on the server.")
    return exe


def loudness(src):
    """(loudness in LUFS, peak in dB) of a file."""
    r = subprocess.run([ffmpeg(), "-nostdin", "-hide_banner", "-i", str(src), "-map", "0:a:0", "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr or "")
    d = json.loads(m.group()) if m else {}
    i, tp = float(d.get("input_i", "nan")), float(d.get("input_tp", "nan"))
    if not (-70 < i < 20 and -100 < tp < 40):
        raise ValueError("no sound could be measured")
    return i, tp


def make(src, dst):
    """One MP3 at the test's loudness, with no name, picture or other tag in it."""
    i, tp = loudness(src)
    gain = min(LOUD - i, PEAK - tp)
    part = dst.with_suffix(".part")
    r = subprocess.run([ffmpeg(), "-nostdin", "-hide_banner", "-v", "error", "-y", "-i", str(src), "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
                        "-af", "volume=%.2fdB" % gain, "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-q:a", "3", "-id3v2_version", "0", "-write_xing", "1", "-f", "mp3", str(part)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    if r.returncode != 0 or not part.is_file() or part.stat().st_size < 20_000:
        part.unlink(missing_ok=True)
        raise ValueError((r.stderr or "").strip()[-160:] or "ffmpeg failed")
    T.replace_retry(part, dst)


def fetch(key, vid):
    """({"date", "views"}, "") once the song is ready, or (None, why not)."""
    to = T.songs_folder()
    code, out = engine.run_ytdlp(["-f", "bestaudio/best", "--no-playlist", "--no-simulate", "--socket-timeout", "20", "--retries", "3",
                                  "--print", "%(upload_date)s|%(view_count)s", "-o", str(to / (key + ".src.%(ext)s")), "--", vid])
    src = next((p for p in to.glob(key + ".src.*") if p.suffix != ".part"), None)
    try:
        if code != 0 or not src:
            return None, engine.ytdlp_reason(out)
        make(src, to / (key + ".mp3"))
        date, views = (out.strip().split("\n")[-1].split("|") + [""])[:2]
        return {"date": "%s-%s-%s" % (date[:4], date[4:6], date[6:8]) if re.fullmatch(r"\d{8}", date) else None, "views": int(views) if views.isdigit() else None}, ""
    except (ValueError, OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)[:200] or type(e).__name__
    finally:
        for p in to.glob(key + ".src.*"):
            p.unlink(missing_ok=True)


def songs(test, job, n):
    """Fetch what a sitting still needs. A song that can't be fetched makes way for its side's next one, and so does a song the
    listener turned out to know meanwhile, so this looks again until nothing is missing."""
    to = T.songs_folder()
    to.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(str(to)).free < FREE_GB * 1024 ** 3:
        raise Problem("The server has less than %d GB free, and the songs need some room for a while." % FREE_GB)
    while True:
        p = T.progress(test, T.answers(), n)
        if not p["missing"]:
            break
        failed = {}
        with ThreadPoolExecutor(WORKERS) as ex:
            todo = p["missing"]
            for i, (key, (facts, why)) in enumerate(zip(todo, ex.map(lambda k: fetch(k, test["plan"]["songs"][k]["vid"]), todo))):
                job.say("Getting the songs ready", p["total"] - len(todo) + i + 1, p["total"])
                if facts is None:
                    failed[key] = why
                else:
                    test["plan"]["songs"][key].update(facts)
        if len(failed) == len(todo) and (len(todo) >= 5 or any(REFUSED.search(w) for w in failed.values())):    # this server, not these songs
            raise Problem("YouTube didn't let the server fetch the songs (%s). Try again later." % next(iter(failed.values())))
        for key, why in failed.items():
            test["plan"]["songs"][key]["failed"] = why
        T.write("test.json", test)
    test["open"] = max(test.get("open") or 0, n)
    T.write("test.json", test)


def run(sitting=None, now=None):
    test = T.read("test.json")
    if not test:
        raise SystemExit("There is no listening test. Start one in the dashboard.")
    now = now or engine.get_now()
    job = Job("songs" if test.get("plan") else "lists" if test["seeds"] else "draw")
    try:
        if not test["seeds"]:
            draw(test, job, now)
        elif test.get("plan") or lists(test, job, now):
            job.d["what"] = "songs"
            songs(test, job, min(T.SITTINGS, sitting or test.get("open") or 1))
    except Problem as e:
        job.close(str(e))
        return 1
    except BaseException as e:
        job.close("Something went wrong (%s: %s)." % (type(e).__name__, str(e)[:160]))
        raise
    job.close()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sitting", type=int, choices=range(1, T.SITTINGS + 1), help="get this sitting's songs ready")
    return run(ap.parse_args(argv).sitting)


if __name__ == "__main__":
    sys.exit(main())
