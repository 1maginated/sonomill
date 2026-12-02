"""Synthetic thumbnails that copy the common YouTube music layouts.

Everything is drawn from a seeded RNG, so tests are repeatable and no
copyrighted art is involved.
"""

from __future__ import annotations

import cv2
import numpy as np


def art(w: int, h: int, seed: int = 0) -> np.ndarray:
    """Busy, sharp 'album art': gradient, shapes and fine texture."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    c0, c1 = rng.integers(40, 200, 3), rng.integers(40, 200, 3)
    t = (xx / max(w, 1) * 0.6 + yy / max(h, 1) * 0.4)[..., None]
    img = (c0 * (1 - t) + c1 * t).astype(np.uint8)
    for _ in range(18):
        colour = tuple(int(v) for v in rng.integers(0, 255, 3))
        cx, cy = int(rng.integers(0, w)), int(rng.integers(0, h))
        r = int(rng.integers(max(4, min(w, h) // 30), max(6, min(w, h) // 6)))
        if rng.random() < 0.5:
            cv2.circle(img, (cx, cy), r, colour, -1, cv2.LINE_AA)
        else:
            cv2.rectangle(img, (cx - r, cy - r), (cx + r, cy + r), colour, -1)
    noise = rng.normal(0, 9, img.shape)
    return np.clip(img + noise, 0, 255).astype(np.uint8)


def jpeg(img: np.ndarray, q: int = 85) -> np.ndarray:
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, q])
    return cv2.cvtColor(cv2.imdecode(buf, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def letterboxed_hq(seed: int = 1) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """480x360 hqdefault with a 16:9 picture and 45 px black bars."""
    frame = np.zeros((360, 480, 3), np.uint8)
    frame[45:315] = art(480, 270, seed)
    return jpeg(frame, 80), (0, 45, 480, 270)


def cover_on_blur(w: int = 1280, h: int = 720, side: int | None = None, seed: int = 2,
                  offset: int = 0) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Sharp square cover centred on a blurred, scaled-up copy of itself."""
    side = side or h
    cover = art(side, side, seed)
    bg = cv2.resize(cover, (w, w), interpolation=cv2.INTER_LINEAR)
    top = (w - h) // 2
    bg = cv2.GaussianBlur(bg[top:top + h], (0, 0), 25)
    bg = (bg * 0.7).astype(np.uint8)  # the usual darkened backdrop
    x0, y0 = (w - side) // 2 + offset, (h - side) // 2
    bg[y0:y0 + side, x0:x0 + side] = cover
    return jpeg(bg), (x0, y0, side, side)


def solid_pillarbox(colour=(120, 20, 30), seed: int = 3) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Square art on flat coloured side bars (1280x720)."""
    frame = np.zeros((720, 1280, 3), np.uint8)
    frame[:] = colour
    frame[:, 280:1000] = art(720, 720, seed)
    return jpeg(frame), (280, 0, 720, 720)


def draw_mark(img: np.ndarray, text: str, corner: str = "bl", colour=(255, 255, 255)) -> tuple[int, int, int, int]:
    """Burn a watermark-like word into a corner. Returns its box."""
    h, w = img.shape[:2]
    scale = w / 900
    thick = max(2, round(w / 400))
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, scale, thick)
    pad = round(w * 0.03)
    x = pad if corner[1] == "l" else w - pad - tw
    y = h - pad if corner[0] == "b" else pad + th
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_DUPLEX, scale, colour, thick, cv2.LINE_AA)
    return (x, y - th, tw, th + base)


def music_video_with_mark(seed: int = 4, corner: str = "bl") -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Mid-tone 16:9 frame with a white logo word in a corner."""
    img = art(1280, 720, seed)
    img = (img * 0.55 + 50).astype(np.uint8)  # keep the art clear of pure white
    box = draw_mark(img, "LOGO", corner)
    return jpeg(img), box


def dark_scene(seed: int = 5) -> np.ndarray:
    """Dark but textured frame with no bars (night-time video)."""
    img = (art(1280, 720, seed).astype(np.float32) * 0.18).astype(np.uint8)
    return jpeg(img)


def sharp_subject_on_bokeh(seed: int = 6) -> np.ndarray:
    """A tall sharp subject on a blurred background: must NOT count as a cover."""
    bg = cv2.GaussianBlur(art(1280, 720, seed + 100), (0, 0), 20)
    subj = art(300, 720, seed)
    bg[:, 490:790] = subj
    return jpeg(bg)


def placeholder() -> np.ndarray:
    return np.full((90, 120, 3), 205, np.uint8)


def place_photo(photo: np.ndarray, w: int = 1280, h: int = 720, x_frac: float = 0.15,
                seed: int = 7) -> tuple[np.ndarray, int]:
    """Put a real photo (scaled to frame height) off-centre on a busy 16:9 frame.

    Returns the frame and the photo's left x.
    """
    ph = h
    pw = round(photo.shape[1] * ph / photo.shape[0])
    p = cv2.resize(photo, (pw, ph), interpolation=cv2.INTER_AREA)
    frame = art(w, h, seed)
    x = round((w - pw) * x_frac)
    frame[:, x:x + pw] = p[:, : min(pw, w - x)]
    return jpeg(frame), x
