"""sonomill/covers/text.py, was cover_text.py (2 Dec 2026): a small vision check for lettering in a thumbnail, so the cover router can tell a text-only
lyric card or a big-title thumbnail from a plain picture.

It uses PP-OCRv3's text *detector* (PaddleOCR, Apache-2.0; 2.4 MB ONNX from the OpenCV model zoo) through OpenCV's
cv2.dnn.TextDetectionModel_DB. It finds where the text is but does not read it. CPU only, about 0.1 s a thumbnail. The
weights are not shipped: they are fetched once into the same cache as the YuNet face model, checked against a pinned
SHA-256, and reused. Without the model (offline install) every answer is None and the router behaves as before.

From the boxes:
  - has_title  : at least one big line (tall letters across a good part of the width)
  - text_only  : lettering covers a fair share of the picture and the rest is plain (few edges outside the text)
  - title_fits : every big line sits inside the square a crop would keep, so the crop keeps the title whole
"""
from __future__ import annotations

import hashlib
import logging
import os
import urllib.request
from pathlib import Path

import numpy as np
from sonomill.core.durable import replace_retry

try:
    import cv2
except Exception:                       # pragma: no cover
    cv2 = None

log = logging.getLogger(__name__)

MODEL_NAME = "text_detection_en_ppocrv3_2023may.onnx"
MODEL_SHA256 = "03f550c6b406fda8bf54bd8327815f6c7e2edd98cea02348c93d879254366587"
MODEL_URLS = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/text_detection_ppocr/" + MODEL_NAME,
    "https://github.com/opencv/opencv_zoo/raw/main/models/text_detection_ppocr/" + MODEL_NAME,
)
ENV_MODEL = "SONOMILL_TEXTDET_MODEL"    # explicit path to the .onnx

# Tuned 2 Dec 2026 on the owner's library (2313 wide/square thumbnails; scored against 437 model labels and 72 hand labels
# from the thumbnail taxonomy): the detector also boxes faces and graphic shapes, so stricter values cut false text cards
# and titles by a third to a half with recall nearly flat. Hand labels: text_only P 1.00 R 0.46, has_title P 0.82 R 0.92.
BIG_LINE_H, BIG_LINE_W = 0.06, 0.25     # a "title" line: letters at least this tall and wide (share of the picture)
CARD_TEXT_AREA = 0.08                   # text_only: lettering covers at least this share ...
CARD_PLAIN_EDGES = 0.015                # ... and the rest of the picture has fewer edge pixels than this
CARD_MIN_LINES = 2

_model = None
_tried = False


def resolve_model(allow_download=True):
    """A verified model path, downloading it once if allowed; None when it cannot be had."""
    if os.environ.get(ENV_MODEL):
        p = Path(os.environ[ENV_MODEL])
        return p if p.is_file() else None
    try:
        from sonomill_cover.faces import cache_dir
        target = cache_dir() / "models" / MODEL_NAME
    except Exception:
        target = Path.home() / ".cache" / "sonomill" / "models" / MODEL_NAME
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == MODEL_SHA256:
        return target
    if not allow_download:
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    for url in MODEL_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Sonomill-cover/0.1"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read(5_000_000)
            if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
                log.warning("text detector download from %s failed the checksum", url)
                continue
            tmp = target.with_suffix(".part")
            tmp.write_bytes(data)
            replace_retry(tmp, target)
            return target
        except OSError as e:
            log.warning("text detector download from %s failed: %s", url, e)
    return None


def _detector():
    global _model, _tried
    if _model is not None or _tried:
        return _model
    _tried = True
    if cv2 is None:
        return None
    path = resolve_model()
    if path is None:
        return None
    try:
        m = cv2.dnn.TextDetectionModel_DB(cv2.dnn.readNet(str(path)))
        m.setBinaryThreshold(0.3).setPolygonThreshold(0.5).setMaxCandidates(200).setUnclipRatio(2.0)
        _model = m
    except Exception as e:                      # an OpenCV build without dnn, a broken file
        log.warning("text detector unavailable: %s", e)
    return _model


def text_boxes(img, detector=None):
    """-> [(x, y, w, h)] axis-aligned boxes of text lines in the picture's pixels, or None without the detector."""
    det = detector or _detector()
    if det is None:
        return None
    rgb = np.asarray(img.convert("RGB"))
    h, w = rgb.shape[:2]
    k = 736.0 / max(w, h)                              # the network wants sides that are multiples of 32
    iw, ih = max(32, int(round(w * k / 32)) * 32), max(32, int(round(h * k / 32)) * 32)
    det.setInputParams(1.0 / 255.0, (iw, ih), (122.68, 116.67, 104.01), True)
    polys, _ = det.detect(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    out = []
    for p in polys:
        p = np.asarray(p).reshape(-1, 2)
        x0, y0 = np.clip(p.min(0), 0, [w, h])
        x1, y1 = np.clip(p.max(0), 0, [w, h])
        if x1 - x0 >= 2 and y1 - y0 >= 2:
            out.append((int(x0), int(y0), int(x1 - x0), int(y1 - y0)))
    return out


def hints_from_boxes(img, boxes, square=None):
    """The hints for one picture from its text boxes (split out so tests can feed boxes directly)."""
    w, h = img.size
    area = sum(bw * bh for _, _, bw, bh in boxes) / float(w * h)
    big = [b for b in boxes if b[3] >= BIG_LINE_H * h and b[2] >= BIG_LINE_W * w]
    g = np.asarray(img.convert("L").resize((min(w, 640), max(1, round(h * min(w, 640) / w)))))
    k = g.shape[1] / float(w)
    edges = cv2.Canny(g, 80, 160) > 0 if cv2 is not None else np.zeros(g.shape, bool)
    mask = np.ones(g.shape, bool)
    for x, y, bw, bh in boxes:
        pad = bh * 0.5
        mask[max(0, int((y - pad) * k)):int((y + bh + pad) * k) + 1, max(0, int((x - pad) * k)):int((x + bw + pad) * k) + 1] = False
    rest = float(np.count_nonzero(edges & mask)) / max(1, int(mask.sum()))
    text_only = bool(area >= CARD_TEXT_AREA and rest < CARD_PLAIN_EDGES and len(boxes) >= CARD_MIN_LINES)
    if square is None:
        s = min(w, h)
        square = ((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)
    sl, st, sr, sb = square
    fits = all(x >= sl and x + bw <= sr and y >= st and y + bh <= sb for x, y, bw, bh in big)
    return {"has_title": bool(big) or text_only, "text_only": text_only, "title_fits": bool(fits) if big else None,
            "text_area": round(area, 3), "rest_edges": round(rest, 4), "lines": len(boxes)}


def text_hints(img, square=None, detector=None):
    """-> {"has_title", "text_only", "title_fits", ...} or {} when the detector is unavailable (offline, no OpenCV dnn)."""
    try:
        boxes = text_boxes(img, detector)
    except Exception as e:
        log.warning("text check failed: %s", e)
        return {}
    if boxes is None:
        return {}
    return hints_from_boxes(img, boxes, square)
