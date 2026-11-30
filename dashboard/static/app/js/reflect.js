// reflect.js - UI-02 (20 Nov 2026): the glass highlight on each panel comes from the wallpaper behind it.
// A tiny canvas holds the wallpaper exactly as the screen shows it (centre, cover, fixed to the viewport, like base.css and
// .wallpaper-video). For every glass panel the patch of that canvas behind the panel is read: the highlight moves toward the
// brightest part of the patch and takes its colour (lifted toward white, as a light reflection would be). glass.css uses the
// per-panel variables --sheen-x, --sheen-y, --sheen-rgb and --sheen-i only on panels marked data-sheen, so anything this file
// has not sampled (no wallpaper, an SVG it cannot measure, a browser error) keeps the old fixed corner gradient.
// Cost: one 96 px wide canvas. Pictures are sampled on load, resize and scroll; videos about once a second while the tab is
// visible and the video plays (once only with reduced motion). A panel's style is touched only when its values really changed.
// Driven from prefs.js: setReflectSource() when the wallpaper changes, applyReflect() from applyPrefs().
const SEL = '.card, .side';
const CW = 96;
let source = null;          // { kind: 'image', img } or { kind: 'video', el }
let on = false, canvas = null, ctx = null, frame = null, ch = 0;
let raf = 0, timer = 0, mo = null, last = new WeakMap();

function ensureCanvas() {
  if (!canvas) { canvas = document.createElement('canvas'); ctx = canvas.getContext('2d', { willReadFrequently: true }); }
  const vw = Math.max(1, window.innerWidth), vh = Math.max(1, window.innerHeight);
  const want = Math.max(16, Math.min(320, Math.round(CW * vh / vw)));
  if (canvas.width !== CW || canvas.height !== want) { canvas.width = CW; canvas.height = want; }
  ch = want;
}

// draw the wallpaper into the canvas the way "background: center / cover fixed" and "object-fit: cover" place it
function grab() {
  frame = null;
  if (!source) return false;
  const el = source.kind === 'video' ? source.el : source.img;
  const sw = source.kind === 'video' ? el.videoWidth : el.naturalWidth;
  const sh = source.kind === 'video' ? el.videoHeight : el.naturalHeight;
  if (!sw || !sh || (source.kind === 'video' && el.readyState < 2)) return false;
  ensureCanvas();
  const k = Math.max(CW / sw, ch / sh), dw = sw * k, dh = sh * k;
  try {
    ctx.clearRect(0, 0, CW, ch);
    ctx.drawImage(el, (CW - dw) / 2, (ch - dh) / 2, dw, dh);
    frame = ctx.getImageData(0, 0, CW, ch).data;
  } catch (e) { frame = null; }
  return !!frame;
}

function measure(el) {
  const r = el.getBoundingClientRect();
  const vw = window.innerWidth, vh = window.innerHeight;
  const x0 = Math.max(0, r.left), y0 = Math.max(0, r.top), x1 = Math.min(vw, r.right), y1 = Math.min(vh, r.bottom);
  if (x1 - x0 < 8 || y1 - y0 < 8) return null;                         // off screen: keep what it had
  const sx = CW / vw, sy = ch / vh;
  const cx0 = Math.floor(x0 * sx), cy0 = Math.floor(y0 * sy);
  const cx1 = Math.max(cx0 + 1, Math.ceil(x1 * sx)), cy1 = Math.max(cy0 + 1, Math.ceil(y1 * sy));
  const lumAt = i => (.2126 * frame[i] + .7152 * frame[i + 1] + .0722 * frame[i + 2]) / 255;
  let n = 0, mean = 0;
  for (let y = cy0; y < cy1 && y < ch; y++) for (let x = cx0; x < cx1 && x < CW; x++) { mean += lumAt((y * CW + x) * 4); n++; }
  if (!n) return null;
  mean /= n;
  // only the parts brighter than this patch's own average pull the highlight, so it really moves toward the light
  let wsum = 0, wx = 0, wy = 0, br = 0, bg = 0, bb = 0;
  for (let y = cy0; y < cy1 && y < ch; y++) {
    for (let x = cx0; x < cx1 && x < CW; x++) {
      const i = (y * CW + x) * 4, d = lumAt(i) - mean;
      if (d <= 0) continue;
      const w = d * d;
      wsum += w; wx += w * (x + .5); wy += w * (y + .5);
      br += frame[i] * w; bg += frame[i + 1] * w; bb += frame[i + 2] * w;
    }
  }
  if (!wsum) { wsum = 1; wx = (cx0 + cx1) / 2; wy = (cy0 + cy1) / 2; br = bg = bb = 255; }   // flat patch: centre, white
  // centroid in canvas pixels -> percent of the panel's full box (not just its visible part)
  const px = ((wx / wsum) / sx - r.left) / r.width * 100, py = ((wy / wsum) / sy - r.top) / r.height * 100;
  const push = v => Math.max(-10, Math.min(110, 50 + (v - 50) * 1.6));    // toward the edges, where a glass rim catches light
  const lift = v => Math.round(v + (255 - v) * .55);
  const col = [br / wsum, bg / wsum, bb / wsum];
  return { x: push(px), y: push(py), rgb: col.map(lift), i: .45 + .9 * mean };   // weaker sheen over dark picture, stronger over bright
}

function paint() {
  raf = 0;
  if (!on || !frame) return;
  document.querySelectorAll(SEL).forEach(el => {
    const m = measure(el); if (!m) return;
    const p = last.get(el);
    if (p && Math.abs(p.x - m.x) < 2 && Math.abs(p.y - m.y) < 2 && Math.abs(p.i - m.i) < .04 &&
        Math.abs(p.rgb[0] - m.rgb[0]) + Math.abs(p.rgb[1] - m.rgb[1]) + Math.abs(p.rgb[2] - m.rgb[2]) < 12) return;
    last.set(el, m);
    el.style.setProperty('--sheen-x', m.x.toFixed(1) + '%');
    el.style.setProperty('--sheen-y', m.y.toFixed(1) + '%');
    el.style.setProperty('--sheen-rgb', m.rgb.join(' '));
    el.style.setProperty('--sheen-i', m.i.toFixed(2));
    if (!el.hasAttribute('data-sheen')) el.setAttribute('data-sheen', '');
  });
}
function queuePaint() { if (on && !raf) raf = requestAnimationFrame(paint); }
function refresh() { if (on && grab()) queuePaint(); }

function clearPanels() {
  document.querySelectorAll('[data-sheen]').forEach(el => {
    el.removeAttribute('data-sheen');
    ['--sheen-x', '--sheen-y', '--sheen-rgb', '--sheen-i'].forEach(k => el.style.removeProperty(k));
  });
  last = new WeakMap();
}

function tick() {
  timer = 0;
  if (!on || !source || source.kind !== 'video') return;
  const v = source.el;
  if (!document.hidden && !v.paused) refresh();
  timer = setTimeout(tick, 1000);
}

function onResize() { refresh(); }
function onScroll() { queuePaint(); }
function onVisible() { if (!document.hidden) refresh(); }

function start() {
  if (on) { refresh(); return; }
  on = true;
  window.addEventListener('resize', onResize, { passive: true });
  document.addEventListener('scroll', onScroll, { capture: true, passive: true });
  document.addEventListener('visibilitychange', onVisible);
  mo = new MutationObserver(() => queuePaint());
  mo.observe(document.getElementById('app') || document.body, { childList: true, subtree: true });
  refresh();
  if (source && source.kind === 'video' && !timer) timer = setTimeout(tick, 1000);
}

function stop() {
  if (!on) return;
  on = false;
  window.removeEventListener('resize', onResize);
  document.removeEventListener('scroll', onScroll, { capture: true });
  document.removeEventListener('visibilitychange', onVisible);
  if (mo) { mo.disconnect(); mo = null; }
  if (raf) { cancelAnimationFrame(raf); raf = 0; }
  if (timer) { clearTimeout(timer); timer = 0; }
  frame = null; clearPanels();
}

// prefs.js: the wallpaper changed. img = picture URL, or video = the wallpaper <video> element, or neither (no wallpaper).
export function setReflectSource(img, video) {
  if (timer) { clearTimeout(timer); timer = 0; }
  frame = null; clearPanels();
  if (video) {
    source = { kind: 'video', el: video };
    if (video.readyState >= 2) refresh(); else video.addEventListener('loadeddata', refresh, { once: true });
    if (on) timer = setTimeout(tick, 1000);
  } else if (img) {
    const im = new Image();
    source = { kind: 'image', img: im };
    im.onload = () => { if (source && source.img === im) refresh(); };
    im.src = img;
  } else {
    source = null;
  }
}

// prefs.js applyPrefs(): follow the wallpaper only while liquid glass is on and the reflection slider is above 0
export function applyReflect(enabled) { if (enabled) start(); else stop(); }
