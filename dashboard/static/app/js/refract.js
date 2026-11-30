// refract.js - the two "true liquid glass" extras that plain blur cannot do (14 Nov 2026):
//  1. edge refraction: the picture behind a panel bends near the panel's rounded edge, like a thick glass lens. Done with an SVG
//     displacement map used inside backdrop-filter, which only Chromium browsers (Chrome, Edge, Android Chrome) draw. Everything else
//     keeps the plain glass from glass.css, so nothing breaks.
//  2. panel shimmer and rim are handled with static CSS gradients in glass.css.
// Called from prefs.js applyPrefs(). Cost note: each refracting panel is a GPU filter, so Settings has an Edge refraction on/off switch.
const NS = 'http://www.w3.org/2000/svg';
const SEL = '.card, .side';
const items = new Map();            // panel element -> { id, filter, img, w, h }
let defs = null, ro = null, mo = null, seq = 0, scan = 0;
let refractOn = false, strength = 24;

export function refractSupported() {
  try {
    const b = navigator.userAgentData && navigator.userAgentData.brands;
    if (b && b.length) return b.some(x => /Chromium|Chrome|Edge|Brave|Opera/i.test(x.brand));
    return /Chrome|Chromium|Edg|Brave|OPR/i.test(navigator.userAgent || '');
  }
  catch (e) { return false; }
}

// the displacement map: neutral grey (128,128) inside, and near the rounded edge a push toward the inside (red = x, green = y)
function mapUrl(w, h, radius, bevel) {
  const k = Math.min(1, 360 / Math.max(w, h));
  const cw = Math.max(8, Math.round(w * k)), ch = Math.max(8, Math.round(h * k));
  const rr = Math.min(radius * k, cw / 2, ch / 2), bv = Math.max(2, bevel * k);
  const c = document.createElement('canvas'); c.width = cw; c.height = ch;
  const g = c.getContext('2d'), im = g.createImageData(cw, ch), d = im.data;
  const hx = cw / 2 - rr, hy = ch / 2 - rr;
  for (let y = 0; y < ch; y++) {
    for (let x = 0; x < cw; x++) {
      const px = x + .5 - cw / 2, py = y + .5 - ch / 2;
      const qx = Math.abs(px) - hx, qy = Math.abs(py) - hy;
      const ox = Math.max(qx, 0), oy = Math.max(qy, 0), len = Math.hypot(ox, oy);
      const depth = -(len + Math.min(Math.max(qx, qy), 0) - rr);   // > 0 inside the shape
      let nx, ny;                                                    // outward normal
      if (len > 0) { nx = Math.sign(px) * ox / len; ny = Math.sign(py) * oy / len; }
      else if (qx > qy) { nx = Math.sign(px) || 1; ny = 0; } else { nx = 0; ny = Math.sign(py) || 1; }
      const t = Math.max(0, Math.min(1, 1 - depth / bv)), s = t * t;
      const i = (y * cw + x) * 4;
      d[i] = Math.round(128 - 127 * nx * s); d[i + 1] = Math.round(128 - 127 * ny * s); d[i + 2] = 128; d[i + 3] = 255;
    }
  }
  g.putImageData(im, 0, 0);
  return c.toDataURL('image/png');
}

function ensureDefs() {
  if (defs && defs.isConnected) return;
  const s = document.createElementNS(NS, 'svg');
  s.setAttribute('width', '0'); s.setAttribute('height', '0'); s.setAttribute('aria-hidden', 'true');
  s.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden;pointer-events:none';
  defs = document.createElementNS(NS, 'defs'); s.appendChild(defs); document.body.appendChild(s);
}

function drawMap(el, it) {
  const r = el.getBoundingClientRect(), w = Math.round(r.width), h = Math.round(r.height);
  if (w < 24 || h < 24 || (w === it.w && h === it.h)) return;
  it.w = w; it.h = h;
  const radius = parseFloat(getComputedStyle(el).borderTopLeftRadius) || 16;
  it.img.setAttribute('href', mapUrl(w, h, radius, Math.min(32, Math.min(w, h) / 2.2)));
}

function track(el) {
  if (items.has(el)) return;
  ensureDefs();
  const id = 'lgf' + (++seq);
  const f = document.createElementNS(NS, 'filter');
  f.setAttribute('id', id); f.setAttribute('x', '0'); f.setAttribute('y', '0'); f.setAttribute('width', '100%'); f.setAttribute('height', '100%');
  f.setAttribute('color-interpolation-filters', 'sRGB');
  const img = document.createElementNS(NS, 'feImage');
  img.setAttribute('preserveAspectRatio', 'none'); img.setAttribute('result', 'lgmap');
  const disp = document.createElementNS(NS, 'feDisplacementMap');
  disp.setAttribute('in', 'SourceGraphic'); disp.setAttribute('in2', 'lgmap'); disp.setAttribute('scale', String(strength));
  disp.setAttribute('xChannelSelector', 'R'); disp.setAttribute('yChannelSelector', 'G');
  f.appendChild(img); f.appendChild(disp); defs.appendChild(f);
  const it = { id, filter: f, img, disp, w: 0, h: 0 };
  items.set(el, it);
  drawMap(el, it);
  el.style.setProperty('--lg-refract', 'url(#' + id + ')');
  if (ro) ro.observe(el);
}

function untrack(el) {
  const it = items.get(el); if (!it) return;
  if (it.filter.parentNode) it.filter.parentNode.removeChild(it.filter);
  items.delete(el); el.style.removeProperty('--lg-refract');
  if (ro) ro.unobserve(el);
}

function rescan() {
  scan = 0;
  if (!refractOn) return;
  items.forEach((it, el) => { if (!el.isConnected) untrack(el); });
  document.querySelectorAll(SEL).forEach(track);
}
function queueScan() { if (!scan) scan = setTimeout(rescan, 250); }

function startRefract() {
  if (refractOn) { items.forEach(it => it.disp.setAttribute('scale', String(strength))); return; }
  refractOn = true;
  document.documentElement.setAttribute('data-refract', '');
  ro = new ResizeObserver(es => es.forEach(e => { const it = items.get(e.target); if (it) drawMap(e.target, it); }));
  mo = new MutationObserver(queueScan);
  mo.observe(document.getElementById('app') || document.body, { childList: true, subtree: true });
  rescan();
}
function stopRefract() {
  if (!refractOn) return;
  refractOn = false;
  if (ro) { ro.disconnect(); ro = null; }
  if (mo) { mo.disconnect(); mo = null; }
  if (scan) { clearTimeout(scan); scan = 0; }
  Array.from(items.keys()).forEach(untrack);
  document.documentElement.removeAttribute('data-refract');
}

// glass: false when liquid glass is off; amount 0 to 1; refract: the Settings switch
export function applyGlassFx(glass, amount, refract, lensStrength = 36) {
  strength = Math.max(0, Math.min(64, Math.round(Number(lensStrength) || 0)));
  if (glass && refract && refractSupported()) startRefract(); else stopRefract();
}
