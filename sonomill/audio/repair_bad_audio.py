#!/usr/bin/env python3
r"""Nightly repair pass: re-download songs that replaygain-scan.py found silent or unreadable.

replaygain-scan.py writes replaygain-bad.json (id -> reason, tries, status). For each pending song this script downloads a
fresh copy into a temp folder with the same yt-dlp settings as the playlist sync, measures it, and only if the new file is
good swaps it in (the old file goes to the bad-audio-quarantine folder next to the library). A song is tried at most
MAX_TRIES times, at least MIN_GAP_H hours apart. A video YouTube reports as unavailable, or one that is still bad after the
last try, is marked gave_up and left alone (delete the file by hand, or remove its entry from the json to retry).
yt-dlp uses the cookie setting from config.json ("ytdlp_cookies": a browser name, a cookies.txt, or none), like the sync.

  --dry-run   list what would be tried
  --force     ignore the spacing between tries and the pipeline locks
  --id ID     only this song

Library > File check's "Download again" (roadmap 48f step 3b part 2, sonomill/ops/redownload.py) puts a broken song on
the same list with 3 fresh tries and marks it "asked"; asked songs are tried first, and the page can start this pass for
that one song at once (--id).
"""
import argparse, importlib.util, re, shutil, subprocess, sys, time
from pathlib import Path

import sonomill.audio  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths  # noqa: E402
from sonomill.fetch import ytwait  # noqa: E402

spec = importlib.util.spec_from_file_location("rg", str(Path(__file__).with_name("replaygain_scan.py")))
rg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rg)

MAX_TRIES, MIN_GAP_H, PER_RUN = 3, 20, 5
TMP = Path(sonopaths.MUSIC) / "repair-tmp"
QUAR = Path(sonopaths.MUSIC) / "bad-audio-quarantine"
LOG = Path(sonopaths.NAV) / "repair-bad-audio.log"
DEAD = re.compile(r"Video unavailable|Private video|has been removed|terminated|not available in your country|"
                  r"blocked it|copyright", re.I)


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    print(line, flush=True)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def download_cmd(sid, folder):
    return ([shutil.which("yt-dlp") or "yt-dlp"] + sonopaths.ytdlp_cookie_args() +
            ["--encoding", "utf-8", "-x", "--audio-format", "mp3", "--audio-quality", "0", "--embed-metadata",
             "--embed-thumbnail", "--convert-thumbnails", "jpg", "--ppa", "ThumbnailsConvertor+FFmpeg_o:-c:v mjpeg -vf crop=ih:ih",
             "--sleep-requests", "1.5", "--parse-metadata", "title:%(album)s", "--parse-metadata", "uploader:%(artist)s",
             "--no-playlist", "-o", str(folder / "%(id)s.%(ext)s"), f"https://www.youtube.com/watch?v={sid}"])


def download(sid, folder):
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(download_cmd(sid, folder), capture_output=True, text=True, errors="replace", timeout=600,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"
    out = (r.stdout or "") + (r.stderr or "")
    f = folder / f"{sid}.mp3"
    return (f if f.exists() else None), out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--id")
    a = ap.parse_args(argv)

    bad = rg.load_bad()
    now = time.time()
    due = [sid for sid, e in bad.items()
           if (not a.id or sid == a.id)
           and e.get("status", "pending") == "pending" and e.get("tries", 0) < MAX_TRIES
           and (a.force or now - e.get("last", 0) > MIN_GAP_H * 3600)]
    # 20 Dec 2026 (roadmap 48f step 3b part 2): songs the admin asked for with "Download again" on Library > File check
    # (sonomill/ops/redownload.py) go first; the rest keep their order.
    due.sort(key=lambda sid: 0 if bad[sid].get("asked") else 1)
    gave_up = sum(e.get("status") == "gave_up" for e in bad.values())
    if a.dry_run:
        print(f"would try {len(due)}: {due[:PER_RUN]}; gave up on {gave_up}")
        return 0
    fixed = failed = 0
    for sid in due[:PER_RUN]:
        e = bad[sid]
        cur = next(iter(rg.LIB.rglob(f"{sid}.mp3")), None)
        if cur is None:
            bad.pop(sid)
            rg.save_bad(bad)
            log(f"{sid}: file no longer in the library, entry removed")
            continue
        if ytwait.left(bool(sonopaths.ytdlp_cookie_args())) and not a.force:
            log("YouTube asked this connection to sign in a while ago; repairs wait for the next run")
            break
        if rg.busy() and not a.force:
            log(f"{sid}: skipped, a pipeline step holds a lock (not counted as a try)")
            break
        e["tries"] = e.get("tries", 0) + 1
        e["last"] = int(time.time())
        rg.save_bad(bad)
        new, out = download(sid, TMP / sid)
        why = ""
        m = None
        if new is None and ytwait.is_bot_check(out):      # 22 Dec 2026: about this connection, not the song: no try used
            ytwait.note(out, bool(sonopaths.ytdlp_cookie_args()))
            e["tries"] -= 1
            rg.save_bad(bad)
            shutil.rmtree(TMP / sid, ignore_errors=True)
            log("YouTube wants this connection to sign in; the rest waits for the next run (not counted as a try)")
            break
        if new is None:
            if DEAD.search(out or ""):
                e["status"], e["note"] = "gave_up", "video unavailable on YouTube"
            err = re.search(r"ERROR:[^\r\n]*", out or "")
            why = "download failed: " + (err.group(0)[:160] if err else "no file")
        else:
            m, why = rg.measure_ex(new)
            if m is None:
                why = f"new copy is also {why}"
        if m is not None:
            if rg.busy() and not a.force:
                log(f"{sid}: good copy downloaded but a pipeline step holds a lock; will retry tomorrow")
                shutil.rmtree(TMP / sid, ignore_errors=True)
                continue
            QUAR.mkdir(parents=True, exist_ok=True)
            old_dest = QUAR / f"{sid}.{e.get('reason', 'bad')}.mp3"
            if old_dest.exists():
                old_dest = QUAR / f"{sid}.{e.get('reason', 'bad')}.{int(time.time())}.mp3"
            shutil.move(str(cur), str(old_dest))
            try:
                shutil.move(str(new), str(cur))
            except Exception as ex:   # never leave the song missing from the library
                log(f"{sid}: could not place the new file ({ex}); putting the old one back")
                try:
                    shutil.move(str(old_dest), str(cur))
                except Exception as ex2:
                    log(f"{sid}: RESTORE FAILED, old file is at {old_dest} ({ex2})")
                continue
            cache = rg.load_cache()
            cache[sid] = m
            rg.save_cache(cache)
            bad.pop(sid)
            fixed += 1
            log(f"{sid}: replaced (was {e.get('reason')}, try {e['tries']}); old file in {old_dest.name}")
        else:
            failed += 1
            if e.get("status") != "gave_up" and e["tries"] >= MAX_TRIES:
                e["status"], e["note"] = "gave_up", why
            log(f"{sid}: try {e['tries']} of {MAX_TRIES} failed ({why})" + ("; giving up" if e.get("status") == "gave_up" else ""))
        rg.save_bad(bad)
        shutil.rmtree(TMP / sid, ignore_errors=True)
    gave_up = sum(e.get("status") == "gave_up" for e in bad.values())
    pending = sum(e.get("status", "pending") == "pending" for e in bad.values())
    print(f"repaired {fixed}, failed {failed}, still pending {pending}, gave up {gave_up}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
