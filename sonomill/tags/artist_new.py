r"""artist-new.py - gives songs that arrive later real artists, with no one lifting a finger (library-sync job, step "artists").

Idle runs cost a directory listing and a few timestamp checks. It only does work when something changed:
  * a song is in the library but not in artist-evidence.jsonl (a new arrival), or the genre results changed while new songs
    are still waiting -> rebuild the evidence (artist-evidence.py, about 25 s; it reads the UPLOADER frame, so files already
    written give the same answer)
  * the evidence, the web-lookup answers, your corrections or review sheet, or artist-write-tiers.txt changed, or there are
    new songs -> artist-tagger.py --apply --new-only (only files that have no UPLOADER frame yet), restricted to the tiers
    in artist-write-tiers.txt
Songs the tiers do not cover keep the uploader as Artist and wait; they are listed in artist-new-state.json ("waiting") and
written on a later run once an answer exists in a signed-off tier.

Does nothing until artist-tagger-approved.json exists: an admin checks a sample of artist-tagger.py's plan first and signs it
off (see docs/ARTIST_TAGS.md). Never touches a file the writer has already processed.
Exit 0 = fine (including "nothing to do"), 1 = a sub-step failed.
"""
import json
import os
import re
import subprocess
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import sonomill.tags  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
from sonomill.tags import app_folder  # noqa: E402
from sonomill.core import durable    # noqa: E402
import sonopaths  # noqa: E402

ROOT, LIB = str(sonopaths.NAV), str(sonopaths.LIB)
P = lambda n: os.path.join(ROOT, n)
SCRIPT = lambda n: ("-m", "sonomill.tags." + n)   # 16 Dec 2026: the steps run as modules (cleanup stage 4)
STATE = P("artist-new-state.json")
EVID, WEB, CORR, REVIEW, GENRE = P("artist-evidence.jsonl"), P("artist-web.jsonl"), P("artist-corrections.tsv"), P("artist-web-review.tsv"), P("genre-results.jsonl")
# your own artist-write-tiers.txt wins; a fresh install falls back to the shipped safe default
TIERF = P("artist-write-tiers.txt") if os.path.exists(P("artist-write-tiers.txt")) else str(app_folder() / "artist-write-tiers.default.txt")
APPROVED = P("artist-tagger-approved.json")
LIMIT = 40          # files written per run; a bigger backlog continues on the next runs


def mt(p):
    try:
        return os.path.getmtime(p)
    except OSError:
        return 0.0


def load_state():
    try:
        st = json.load(open(STATE, encoding="utf-8"))
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}          # damaged or missing: starts clean; the tagger only touches files with no UPLOADER frame, so a repeat is harmless


def lib_index():
    idx = {}
    for dp, _, fs in os.walk(LIB):
        for f in fs:
            if f.lower().endswith(".mp3"):
                idx[os.path.splitext(f)[0]] = os.path.join(dp, f)
    return idx


def evidence_ids():
    out = set()
    if os.path.exists(EVID):
        for line in open(EVID, encoding="utf-8"):
            m = re.match(r'\{"id": "((?:[^"\\]|\\.)*)"', line)
            if m:
                out.add(json.loads('"' + m.group(1) + '"'))
    return out


def run(args, timeout):
    try:
        r = subprocess.run([sys.executable] + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, cwd=str(app_folder()))
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "timed out after %d s (the next run tries again)" % timeout


def unwritten(ids, idx):
    from mutagen.id3 import ID3
    out = []
    for i in ids:
        p = idx.get(i)
        if not p:
            continue
        try:
            has = bool(ID3(p).getall("TXXX:UPLOADER"))
        except Exception:
            has = False
        if not has:
            out.append(i)
    return sorted(out)


def main():
    if {"-h", "--help"} & set(sys.argv[1:]):    # asking what it does must not do it
        print("usage: artist-new.py\n\n" + __doc__)
        return 0
    if not os.path.exists(APPROVED):
        print("artist-new: no sign-off yet (artist-tagger-approved.json), nothing to do.")
        return 0
    st = load_state()
    idx = lib_index()
    new = set(idx) - evidence_ids()
    waiting = set(st.get("waiting", [])) | new
    rebuilt = False
    if new or (waiting and mt(GENRE) > mt(EVID)):
        t0 = time.time()
        rc, out = run([*SCRIPT("artist_evidence")], 240)
        if rc != 0:
            print("artist-new: artist-evidence.py failed (exit %d):\n%s" % (rc, out[-600:]))
            return 1
        rebuilt = True
        print("artist-new: evidence rebuilt in %d s (%d new songs)" % (time.time() - t0, len(new)))
    started = time.time()
    need = bool(new) or rebuilt or max(mt(f) for f in (EVID, WEB, CORR, REVIEW, TIERF)) > st.get("last_write", 0)
    wrote = 0
    if need:
        rc, out = run([*SCRIPT("artist_tagger"), "--apply", "--new-only", "--from-pipeline", "--no-db-backup",
                       "--tiers-file", TIERF, "--limit", str(LIMIT)], 300)
        for line in [x for x in out.splitlines() if x.strip()][-6:]:
            print("  " + line)
        if rc == 2:
            print("artist-new: another writer run is active, retry next run.")
            return 0
        if rc != 0:
            print("artist-new: artist-tagger.py exit %d" % rc)
            return 1
        more = False
        m = re.search(r"Done: (\d+) written, (\d+) failed", out)
        if m:
            wrote = int(m.group(1))
            more = wrote >= LIMIT
            if int(m.group(2)):
                print("artist-new: %s failed writes (restored from backup); see artist-tagger-log.jsonl" % m.group(2))
                return 1
        if not more:
            st["last_write"] = started
    st["waiting"] = unwritten(waiting, idx)
    durable.atomic_write_json(STATE, st)
    if need or rebuilt:
        print("artist-new: wrote %d, still waiting for an answer: %d" % (wrote, len(st["waiting"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
