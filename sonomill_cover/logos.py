"""Find corner logos and corner text ("forbidden zones") the square should avoid.

Two cheap detectors, both limited to the corners, where channel marks sit:

* **Template matching** against a small logo library (PNG files in a folder
  you choose). Sonomill ships no logo images; each install builds its own
  library by cropping a few real examples (trademarks stay out of the repo).
* **Corner overlay marks**: compact clusters of near-white or near-black,
  low-colour pixels with dense edges, which is what burned-in watermarks and
  "Official Video" labels look like. This is a heuristic and can fire on real
  art, which is why its result only nudges the crop, never erases anything big.

Song titles in the middle of the art are treated as part of the design and are
never marked.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .types import Box


@dataclass(frozen=True)
class LogoConfig:
    corner_w: float = 0.26          # corner region size as a share of width/height
    corner_h: float = 0.24
    overlay_bright: int = 215       # V above this and S below overlay_sat -> white mark
    overlay_dark: int = 35          # V below this -> black mark
    overlay_sat: int = 45
    max_mark_area: float = 0.04     # a mark larger than this share of the frame is art
    min_mark_area: float = 0.0008
    min_fill: float = 0.12          # mark pixels / mark bbox
    max_fill: float = 0.75          # solid blocks are not text
    min_edge_density: float = 0.08
    min_contrast: float = 55.0      # mark vs. its surroundings (gray levels)
    template_threshold: float = 0.62
    template_scales: tuple[float, ...] = (0.6, 0.75, 0.9, 1.0, 1.15, 1.3, 1.5)


def corner_regions(w: int, h: int, cfg: LogoConfig) -> list[Box]:
    cw, ch = round(w * cfg.corner_w), round(h * cfg.corner_h)
    return [Box(0, 0, cw, ch), Box(w - cw, 0, cw, ch),
            Box(0, h - ch, cw, ch), Box(w - cw, h - ch, cw, ch)]


def find_overlay_marks(rgb: np.ndarray, cfg: LogoConfig = LogoConfig()) -> list[Box]:
    h, w = rgb.shape[:2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    s, v = hsv[..., 1], hsv[..., 2]
    frame_area = w * h
    marks: list[Box] = []
    for reg in corner_regions(w, h, cfg):
        sl = (slice(reg.y, reg.y1), slice(reg.x, reg.x1))
        rs, rv, rg = s[sl], v[sl], gray[sl]
        edges = cv2.Canny(rg, 80, 160)
        for mask in ((rv >= cfg.overlay_bright) & (rs <= cfg.overlay_sat),
                     # Saturation is meaningless for near-black pixels, so V alone.
                     rv <= cfg.overlay_dark):
            m = mask.astype(np.uint8)
            if m.sum() < cfg.min_mark_area * frame_area:
                continue
            # Merge letters of one word into one blob.
            k = max(3, round(0.012 * w)) | 1
            merged = cv2.morphologyEx(m, cv2.MORPH_CLOSE,
                                      cv2.getStructuringElement(cv2.MORPH_RECT, (k, max(3, k // 2))))
            n, _, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
            for i in range(1, n):
                x, y, bw, bh, _ = stats[i]
                area = bw * bh
                if not (cfg.min_mark_area * frame_area <= area <= cfg.max_mark_area * frame_area):
                    continue
                # Must sit inside the corner region, not run off its inner edge.
                touches_inner = ((reg.x == 0 and x + bw >= reg.w - 1) or (reg.x > 0 and x <= 0)
                                 or (reg.y == 0 and y + bh >= reg.h - 1) or (reg.y > 0 and y <= 0))
                if touches_inner:
                    continue
                sub = m[y:y + bh, x:x + bw]
                fill = float(sub.mean())
                if not (cfg.min_fill <= fill <= cfg.max_fill):
                    continue
                if float((edges[y:y + bh, x:x + bw] > 0).mean()) < cfg.min_edge_density:
                    continue
                g = rg[y:y + bh, x:x + bw].astype(np.float32)
                inside = g[sub > 0]
                outside = g[sub == 0]
                if len(outside) == 0 or abs(inside.mean() - outside.mean()) < cfg.min_contrast:
                    continue
                marks.append(Box(reg.x + int(x), reg.y + int(y), int(bw), int(bh)).grown(0.25))
    return marks


class LogoLibrary:
    """Multi-scale edge-template matching against PNG/JPG files in a folder."""

    def __init__(self, folder: str | Path | None, cfg: LogoConfig = LogoConfig()):
        self.cfg = cfg
        self.templates: list[tuple[str, np.ndarray]] = []
        if folder is None:
            return
        for p in sorted(Path(folder).glob("*")):
            if p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                continue
            img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if img is not None and min(img.shape) >= 8:
                self.templates.append((p.stem, cv2.Canny(img, 80, 160)))

    def find(self, rgb: np.ndarray, ref_width: int = 1280) -> list[Box]:
        """Templates are assumed cropped from ``ref_width``-wide thumbnails."""
        if not self.templates:
            return []
        h, w = rgb.shape[:2]
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        found: list[Box] = []
        base = w / ref_width
        for reg in corner_regions(w, h, self.cfg):
            edges = cv2.Canny(gray[reg.y:reg.y1, reg.x:reg.x1], 80, 160)
            for _name, tpl in self.templates:
                best = (0.0, None)
                for sc in self.cfg.template_scales:
                    f = base * sc
                    t = cv2.resize(tpl, (max(4, round(tpl.shape[1] * f)), max(4, round(tpl.shape[0] * f))),
                                   interpolation=cv2.INTER_AREA)
                    if t.shape[0] > edges.shape[0] or t.shape[1] > edges.shape[1] or not t.any():
                        continue
                    res = cv2.matchTemplate(edges, t, cv2.TM_CCOEFF_NORMED)
                    _, mx, _, loc = cv2.minMaxLoc(res)
                    if mx > best[0]:
                        best = (mx, Box(reg.x + loc[0], reg.y + loc[1], t.shape[1], t.shape[0]))
                if best[1] is not None and best[0] >= self.cfg.template_threshold:
                    found.append(best[1].grown(0.2))
        return found
