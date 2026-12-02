"""Fetch the public sample photos used by the face tests into tests/data/.

These are OpenCV's own sample images (opencv/samples/data, shipped with the
Apache-2.0 OpenCV repo). They are downloaded on demand, not committed, so the
Sonomill repo ships no third-party pictures.
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

BASE = "https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/"
FILES = ["lena.jpg", "messi5.jpg", "baboon.jpg", "fruits.jpg", "starry_night.jpg", "home.jpg"]


def main() -> int:
    out = Path(__file__).parent / "data"
    out.mkdir(exist_ok=True)
    bad = 0
    for f in FILES:
        dst = out / f
        if dst.is_file():
            continue
        try:
            req = urllib.request.Request(BASE + f, headers={"User-Agent": "Sonomill-cover-tests/0.1"})
            with urllib.request.urlopen(req, timeout=30) as r:
                dst.write_bytes(r.read())
            print("fetched", f)
        except OSError as e:
            print("failed", f, e, file=sys.stderr)
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
