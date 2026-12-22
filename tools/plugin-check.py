r"""plugin-check.py - checks the Sonomill Bridge Navidrome plugin end to end (30 Nov 2026, section C). Read-only on the library.

  python tools/plugin-check.py            ping with the owner's and the service logins, show the plugin's state in Navidrome
  python tools/plugin-check.py --play     also send one short test play as the SERVICE account (starting, then stopped after 1 s:
                                    no scrobble), and confirm the receiver wrote the start and the exact stop/skip
Prints no password or token. The test play is the service admin's, never a listener's, so no one's taste or skips change.
"""
import json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # repo root (this script lives in tools/)
sys.path.insert(0, str(ROOT))
import sonopaths                      # noqa: E402
from sonomill.accounts import navidrome as nd_admin  # noqa: E402
from sonomill.discovery.recommend_apply import ND       # noqa: E402


def tail(path, n=5):
    try:
        return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines()[-n:]]
    except (OSError, ValueError):
        return []


def main():
    ok = True
    url = os.environ.get("SONO_NAVIDROME_URL") or "http://%s:4533" % sonopaths.TAILSCALE_IP
    from sonomill.mixes import brain_radio
    for name, fn in (("owner login", lambda: brain_radio.server_login()),
                     ("service login", lambda: ND(url, *nd_admin.service_login()))):
        try:
            fn().call("ping")
            print("PASS %s: ping ok" % name)
        except Exception as e:
            ok = False
            print("FAIL %s: %s" % (name, str(e)[:120]))
    try:
        out = subprocess.run(["docker", "logs", "--since", "24h", "navidrome"], capture_output=True, timeout=60)
        text = (out.stdout + out.stderr).decode("utf-8", "replace")
        loaded = [l for l in text.splitlines() if "Loaded plugin" in l and "plugin=sonomill" in l]
        print(("PASS" if loaded else "WARN") + " plugin loaded in Navidrome: %s" % (loaded[-1].split("capabilities=")[-1][:80] if loaded else "no 'Loaded plugin' line in 24 h"))
        errs = [l for l in text.splitlines() if "plugin=sonomill" in l and ("level=error" in l or "level=warning" in l)]
        if errs:
            print("WARN last plugin warning: %s" % errs[-1][:200])
    except Exception as e:
        print("WARN docker logs not read: %s" % e)
    if "--play" in sys.argv:
        svc = ND(url, *nd_admin.service_login())
        song = (svc.call("getRandomSongs", size=1).get("randomSongs") or {}).get("song") or []
        if isinstance(song, dict):
            song = [song]
        if not song:
            print("FAIL no song to test with")
            return 1
        sid = song[0]["id"]
        t0 = time.time()
        svc.call("reportPlayback", mediaId=sid, mediaType="song", state="starting", positionMs=0)
        time.sleep(1.5)
        svc.call("reportPlayback", mediaId=sid, mediaType="song", state="stopped", positionMs=1000)
        time.sleep(4)
        starts = [r for r in tail(sonopaths.DIGEST / "nowplaying-plugin.jsonl", 20) if r.get("id") == sid and r.get("t", 0) >= t0 - 5]
        evs = [r for r in tail(sonopaths.DIGEST / "playback-events.jsonl", 20) if r.get("received", 0) >= t0 - 5]
        stop = [e for e in evs if (e.get("ended") or {}).get("navidrome_id") == sid]
        print(("PASS" if starts else "FAIL") + " receiver wrote the test start (%d row)" % len(starts))
        print(("PASS" if stop else "FAIL") + " exact stop point recorded: %s" % (
            "position %s ms, skipped=%s, reason=%s" % (stop[-1]["ended"].get("position_ms"), stop[-1]["ended"].get("skipped"),
                                                         stop[-1]["ended"].get("reason")) if stop else "none"))
        print("     events seen: %s" % ", ".join("%s/%s" % (e["kind"], e.get("state") or "-") for e in evs))
        ok = ok and bool(starts) and bool(stop)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
