"""Command line: ``python -m sonomill_cover thumb.jpg [more...] -o covers/``"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .cropper import PlaceholderThumbnail, draw_debug, make_square_cover
from .faces import FaceFinder
from .logos import LogoLibrary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sonomill-cover",
                                description="Turn thumbnails into square album covers (CPU only).")
    p.add_argument("inputs", nargs="+", type=Path, help="image files or folders")
    p.add_argument("-o", "--out", type=Path, default=Path("covers"), help="output folder")
    p.add_argument("--size", type=int, default=None, help="output side in px (default: native)")
    p.add_argument("--mode", choices=["smart", "center", "cover"], default="smart")
    p.add_argument("--logos", type=Path, default=None, help="folder of logo templates to avoid")
    p.add_argument("--no-faces", action="store_true", help="skip YuNet (no model download)")
    p.add_argument("--debug", action="store_true", help="also write *_debug.jpg overlays")
    p.add_argument("--json", action="store_true", help="print one JSON line per image")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING)

    files: list[Path] = []
    for i in a.inputs:
        if i.is_dir():
            files += sorted(f for f in i.iterdir()
                            if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
        else:
            files.append(i)
    a.out.mkdir(parents=True, exist_ok=True)
    faces = FaceFinder.disabled() if a.no_faces else FaceFinder()
    logos = LogoLibrary(a.logos) if a.logos else None

    failures = 0
    times = []
    for f in files:
        try:
            r = make_square_cover(f, size=a.size, mode=a.mode, face_finder=faces,
                                  logo_library=logos)
        except PlaceholderThumbnail:
            print(f"{f.name}: placeholder thumbnail, skipped", file=sys.stderr)
            failures += 1
            continue
        except Exception as e:  # keep going through a batch
            print(f"{f.name}: failed: {e}", file=sys.stderr)
            failures += 1
            continue
        dst = a.out / f"{f.stem}.jpg"
        r.save(dst)
        if a.debug:
            draw_debug(f, r).save(a.out / f"{f.stem}_debug.jpg", quality=85)
        times.append(r.total_ms)
        if a.json:
            print(json.dumps({"file": str(f), "out": str(dst), **r.to_dict()}))
        else:
            extra = f"  ({'; '.join(r.notes)})" if r.notes else ""
            print(f"{f.name}: {r.method:14s} {r.box} {r.total_ms:6.1f} ms{extra}")
    if times and not a.json:
        times.sort()
        print(f"{len(times)} covers, median {times[len(times) // 2]:.1f} ms, max {times[-1]:.1f} ms")
    return 1 if failures and not times else 0


if __name__ == "__main__":
    raise SystemExit(main())
