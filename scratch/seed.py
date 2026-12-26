# 48 short made-up songs with tags and covers, and two weeks of plays for the admin
import io, json, os, random, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image
from mutagen.id3 import ID3, TIT2, TPE1, TPE2, TALB, TCON, TRCK, APIC, TDRC
L = Path("music/library"); R = random.Random(4)
A = ["Paper Harbor", "Lune Kask", "Ночной Поезд", "Ada & The Tides", "MIRA 9", "Old Copper Road", "Juno Fell", "The Very Long Name Orchestra of Northern Something"]
G = ["Phonk", "Synthwave", "House", "Indie Rock", "Ambient"]
def make():
    base = "/tmp/base.mp3"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=330:duration=40", "-b:a", "128k", base], check=True)
    for i in range(48):
        a = A[i % 8]; t = ["Glass Rivers", "Low Tide", "Bright Machine", "Somewhere Else", "Night Bus", "Halogen"][i // 8] + (" (Slowed)" if i % 11 == 3 else "")
        vid = "".join(R.choice("abcdefghijkABCDEFGH0123456789_-") for _ in range(11))
        f = L / (vid + ".mp3") if i < 40 else L / a / "First Album" / ("%02d - %s.mp3" % (i - 39, t))
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(open(base, "rb").read())
        g = ID3(); g.add(TIT2(3, t)); g.add(TPE1(3, a)); g.add(TCON(3, G[i % 5])); g.add(TDRC(3, "2024"))
        if i % 4 == 0 or i >= 40: g.add(TALB(3, "First Album")); g.add(TPE2(3, a)); g.add(TRCK(3, str(i % 12 + 1)))
        if i % 7:
            im = Image.new("RGB", (500, 500) if i % 3 else (640, 360), tuple(R.randint(30, 220) for _ in range(3))); b = io.BytesIO(); im.save(b, "JPEG"); g.add(APIC(3, "image/jpeg", 3, "", b.getvalue()))
        g.save(f)
def sub(u, p, call, **k):
    q = urllib.parse.urlencode(dict(k, u=u, p=p, v="1.16.1", c="AmpSonic", f="json"), doseq=True)
    return json.load(urllib.request.urlopen("http://127.0.0.1:4533/rest/%s?%s" % (call, q), timeout=30))["subsonic-response"]
def plays(u, p, n=160, days=16):
    s = sub(u, p, "search3", query="", songCount=100).get("searchResult3", {}).get("song", [])
    print(u, "sees", len(s), "songs")
    if not s: return
    now = time.time()
    for i in range(n):
        x = s[min(len(s) - 1, int(abs(R.gauss(0, len(s) / 3))))]
        sub(u, p, "scrobble", id=x["id"], time=int((now - R.random() * days * 86400) * 1000), submission="true")
if __name__ == "__main__":
    make() if sys.argv[1] == "make" else plays(*sys.argv[2:4])
