"""covers_checker.py (31 Oct 2026): scores the outpainted covers in D:\\Music\\covers\\out by pixel features, to help the owner skip the review of
obviously good or obviously bad ones. READ ONLY: it never writes a music file, a tag, a cover or a review decision; it only writes its own
feature/score files (checker-features.json, checker-scores.json) in D:\\Music\\covers.
Features are built for the faults the owner listed on 30 Oct (covers-skip-lessons.md): off-centre real picture, black block, top and bottom painted
differently, blurry fill, bars left in the input. The geometry follows covers_gen.py: the real picture is a centred band of the trimmed original
scaled to the canvas width (the 'wide' frame; tall pictures are transposed), the fill is the strip above and below it."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os, sys
import numpy as np
import cv2
from PIL import Image
sys.path.insert(0, str(_sp.NAV))
from sonomill.covers import common as CC
import covers_precheck as PRE

COVERS = str(_sp.COVERS)
OUT = COVERS + r"\out"
ORIG = COVERS + r"\orig"
FEATS = COVERS + r"\checker-features.json"


def _lap(g):
    l = cv2.Laplacian(g, cv2.CV_32F, ksize=3)
    return float(l.var())


def _hist(a):
    hsv = cv2.cvtColor(a, cv2.COLOR_RGB2HSV)
    h = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256]).flatten()
    return h / max(h.sum(), 1.0)


def _chi(p, q):
    return float(0.5 * np.sum((p - q) ** 2 / (p + q + 1e-9)))


def _edge_corr(fill_edge, pic_edge):
    """correlation between the column-mean colour profile of the fill next to the seam and the real picture's edge rows (1.0 = the fill continues the picture)."""
    a = fill_edge.mean(0).mean(1); b = pic_edge.mean(0).mean(1)
    if a.std() < 1e-3 or b.std() < 1e-3: return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def _largest_blob(mask):
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=4)
    if n <= 1: return 0.0, 0.0
    i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA])); area = st[i, cv2.CC_STAT_AREA]
    box = st[i, cv2.CC_STAT_WIDTH] * st[i, cv2.CC_STAT_HEIGHT]
    return float(area), float(area / max(box, 1))        # blob area (px), how rectangular it is


def _side_flat(band):
    """widths (px) of flat columns at the left and right edge of the real-picture band (band: h x w x 3, float)."""
    g = band.mean(2); sd = g.std(0); mn = g.mean(0)
    def run(sd_, mn_):
        n = 0
        while n < len(sd_) and sd_[n] < 4.0 and abs(mn_[n] - mn_[0]) < 6: n += 1
        return n
    return run(sd, mn), run(sd[::-1], mn[::-1])


def features(vid, S=None):
    """dict of numbers for one cover, or None when files are missing."""
    op = f"{OUT}\\{vid}.png"; ip = f"{ORIG}\\{vid}.jpg"
    if not (os.path.exists(op) and os.path.exists(ip)): return None
    out = Image.open(op).convert("RGB"); orig = Image.open(ip).convert("RGB")
    S = out.size[0]
    box, _ = CC.trim_bars(orig); bw, bh = box[2] - box[0], box[3] - box[1]
    box5, _ = PRE.trim_bars_v5(orig)
    f = {}
    tall = bh > bw
    if tall: out = out.transpose(Image.TRANSPOSE); bw, bh = bh, bw
    thw = int(round(S * bh / bw)); y0 = (S - thw) // 2; yb = y0 + thw
    f["tall"] = float(tall); f["fill_px"] = float(y0); f["aspect"] = float(bw / max(bh, 1))
    # bars the live trim leaves in that v5 would remove (grey pillars): extra trimmed px per side, in original pixels
    f["bar_miss"] = float(max(box5[0] - box[0], box[2] - box5[2], box5[1] - box[1], box[3] - box5[3], 0))
    f["bar_miss_asym"] = float(abs((box5[0] - box[0]) - (box[2] - box5[2])) + abs((box5[1] - box[1]) - (box[3] - box5[3])))
    if y0 < 12 or S - yb < 12: return f | {"no_fill": 1.0}
    a = np.asarray(out).astype(np.float32); u8 = np.asarray(out)
    top, bot, mid = a[:y0], a[yb:], a[y0:yb]
    tu, bu = u8[:y0], u8[yb:]
    f["no_fill"] = 0.0
    tl, bl = _lap(top.mean(2)), _lap(bot.mean(2)); band = min(48, thw // 4)
    ref = max(_lap(mid[:band].mean(2)), _lap(mid[-band:].mean(2)), 1.0)
    f["lap_top_log"] = float(np.log1p(tl)); f["lap_bot_log"] = float(np.log1p(bl))
    f["lap_ratio_abs"] = float(abs(np.log1p(tl) - np.log1p(bl)))
    f["blur_min"] = float(np.log((min(tl, bl) + 1) / ref)); f["blur_max"] = float(np.log((max(tl, bl) + 1) / ref))
    f["std_top"], f["std_bot"] = float(top.std()), float(bot.std())
    f["std_ratio_abs"] = float(abs(np.log((top.std() + 0.5) / (bot.std() + 0.5))))
    f["tb_color"] = float(np.abs(top.mean((0, 1)) - bot.mean((0, 1))).mean())
    f["tb_hist_chi"] = _chi(_hist(tu), _hist(bu))
    f["tb_hist_chi_mirror"] = _chi(_hist(tu), _hist(bu[::-1]))
    ed = lambda x: float((cv2.Canny(cv2.cvtColor(x, cv2.COLOR_RGB2GRAY), 40, 120) > 0).mean())
    et, eb = ed(tu), ed(bu)
    f["edge_dens_top"], f["edge_dens_bot"] = et, eb; f["edge_dens_diff"] = abs(et - eb)
    f["fill_vs_pic_edge"] = float(abs((et + eb) / 2 - ed(u8[y0:yb])))
    # seams and continuation
    f["jump_top"] = float(abs(top[-8:].mean() - mid[:2].mean())); f["jump_bot"] = float(abs(bot[:8].mean() - mid[-2:].mean()))
    f["jump_max"] = max(f["jump_top"], f["jump_bot"])
    f["ecorr_top"] = _edge_corr(top[-24:], mid[:4]); f["ecorr_bot"] = _edge_corr(bot[:24], mid[-4:])
    f["ecorr_min"] = min(f["ecorr_top"], f["ecorr_bot"]); f["ecorr_diff"] = abs(f["ecorr_top"] - f["ecorr_bot"])
    # black block and flat block inside the fill
    mu = float(mid[:2].mean() + mid[-2:].mean()) / 2
    for nm, st, ed_ in (("top", tu, None), ("bot", bu, None)):
        blk = st.max(2) < 12
        f["black_frac_" + nm] = float(blk.mean()) if mu >= 40 else 0.0
        ar, rect = _largest_blob(blk) if mu >= 40 else (0.0, 0.0)
        f["black_blob_" + nm] = ar / st[:, :, 0].size; f["black_rect_" + nm] = rect
        g = cv2.cvtColor(st, cv2.COLOR_RGB2GRAY).astype(np.float32)
        m = cv2.blur(g * g, (9, 9)) - cv2.blur(g, (9, 9)) ** 2
        flat = m < 2.0
        far, _ = _largest_blob(flat)
        f["flat_frac_" + nm] = float(flat.mean()); f["flat_blob_" + nm] = far / flat.size
    f["black_blob_max"] = max(f["black_blob_top"], f["black_blob_bot"]); f["flat_blob_max"] = max(f["flat_blob_top"], f["flat_blob_bot"])
    f["flat_diff"] = abs(f["flat_frac_top"] - f["flat_frac_bot"])
    # centring: flat side columns of the real picture
    fl, fr = _side_flat(mid)
    f["flat_left"], f["flat_right"] = float(fl), float(fr); f["flat_asym"] = float(abs(fl - fr)); f["flat_max"] = float(max(fl, fr))
    f["lum"] = float(a.mean()); f["sat"] = float(cv2.cvtColor(u8, cv2.COLOR_RGB2HSV)[:, :, 1].mean())
    return f


if __name__ == "__main__":
    import time
    sys.path.insert(0, str(_sp.NAV / r"dashboard"))
    import cover_review as CR
    ids = CR._ids()
    old = {}
    if os.path.exists(FEATS) and "--force" not in sys.argv:
        old = json.load(open(FEATS, encoding="utf-8"))
    t0 = time.time(); n = 0
    for i, v in enumerate(ids):
        p = f"{OUT}\\{v}.png"
        stamp = os.path.getmtime(p) if os.path.exists(p) else 0
        if v in old and old[v].get("_mtime") == stamp: continue
        try:
            r = features(v)
        except Exception as e:
            r = None; print("ERR", v, repr(e)[:120])
        if r is not None:
            r["_mtime"] = stamp; old[v] = r; n += 1
    tmp = FEATS + ".tmp"
    json.dump(old, open(tmp, "w", encoding="utf-8")); os.replace(tmp, FEATS)
    print("features: %d computed, %d total, %.0f s" % (n, len(old), time.time() - t0))
