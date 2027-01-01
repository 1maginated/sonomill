// playerlook.js - the player's colours, its glass and its larger movements (31 Dec 2026, roadmap 79h). Fetched with the player only.
//
// Colours: three hues are read from the cover, and only the hue and how strong it is are taken over. How light they are is fixed here for
//   light and for dark mode, so the words on them read at 4.5:1 whatever the cover looks like (tests/test_player_look.py). A grey cover
//   stays grey. player.css paints the ground with them and crosses over when the song changes.
// Glass: near its edge a pane bends what is behind it, like a thick lens. Only Chromium draws that (an SVG displacement map inside
//   backdrop-filter, as on the dashboard: dashboard/static/app/js/refract.js); elsewhere the rim and the sheen are the glass.
// Movement: the bar grows into the full view and back, and rows of the queue glide to their new place. None of it with calm motion.
"use strict";
(() => {
  // [lightness, the most colour] of the two fields and the ground under them
  const LIGHT = [[.80, .125], [.87, .09], [.93, .05]], DARK = [[.38, .12], [.30, .10], [.20, .055]];
  const lin = (c) => { c /= 255; return c <= .04045 ? c / 12.92 : Math.pow((c + .055) / 1.055, 2.4); };
  // sRGB to OKLCH, as [chroma, hue in degrees]
  function hueOf(r, g, b) {
    r = lin(r); g = lin(g); b = lin(b);
    const l = Math.cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * b), m = Math.cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * b), s = Math.cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * b);
    const x = 1.9779984951 * l - 2.4285922050 * m + .4505937099 * s, y = .0259040371 * l + .7827717662 * m - .8086757660 * s;
    return [Math.hypot(x, y), (Math.atan2(y, x) * 180 / Math.PI + 360) % 360];
  }
  const apart = (a, b) => Math.abs(((a - b) % 360 + 540) % 360 - 180);
  // three [chroma, hue] of a picture's pixels ([r, g, b] each): the hue there is most of, then the next ones that really differ
  function hues(px) {
    const bins = Array.from({ length: 24 }, () => ({ w: 0, c: 0, x: 0, y: 0 })); let seen = 0;
    for (const p of px) {
      const [c, h] = hueOf(p[0], p[1], p[2]); if (c < .03) continue;
      const b = bins[Math.floor(h / 15) % 24], a = h * Math.PI / 180; seen++; b.w += c; b.c += c * c; b.x += c * Math.cos(a); b.y += c * Math.sin(a);
    }
    if (seen < px.length * .04) return [[0, 0], [0, 0], [0, 0]];                   // black and white
    const found = [];
    for (const b of bins.filter((x) => x.w).sort((a, b) => b.w - a.w)) {
      const h = (Math.atan2(b.y, b.x) * 180 / Math.PI + 360) % 360;
      if (found.length < 3 && (!found.length || (b.w > found[0].w * .1 && found.every((f) => apart(f.h, h) > 32)))) found.push({ w: b.w, c: b.c / b.w, h });
    }
    const one = found[0], away = one.h < 110 || one.h > 340 ? 332 : 28,                  // a neighbour, on the side that doesn't turn a red or a yellow into brown
      two = found[1] || { c: one.c * .8, h: (one.h + away) % 360 }, three = found[2] || one;
    return [one, two, three].map((f) => [Math.max(.05, f.c), f.h]);
  }
  const shades = (three, table) => three.map(([c, h], i) => `oklch(${table[i][0]} ${Math.min(c, table[i][1]).toFixed(4)} ${h.toFixed(1)})`);

  const known = new Map(); let turn = 0;
  function wear(els, three) {
    for (const el of els) for (const [mode, table] of [["l", LIGHT], ["d", DARK]]) {
      const got = three && shades(three, table);
      for (let i = 0; i < 3; i++) if (got) el.style.setProperty(`--s${mode}${i + 1}`, got[i]); else el.style.removeProperty(`--s${mode}${i + 1}`);
    }
  }
  // the parts of the player wear the colours of this cover ("" = none)
  function paint(url, els) {
    const mine = ++turn;
    if (!url || known.has(url)) return wear(els, known.get(url) || null);
    const img = new Image();
    img.onload = () => {
      let three = null;
      try {
        const c = document.createElement("canvas"); c.width = c.height = 32;
        const x = c.getContext("2d", { willReadFrequently: true }); x.drawImage(img, 0, 0, 32, 32);
        const d = x.getImageData(0, 0, 32, 32).data, px = []; for (let i = 0; i < d.length; i += 4) px.push([d[i], d[i + 1], d[i + 2]]);
        three = hues(px); if (known.size > 200) known.clear(); known.set(url, three);
      } catch (e) { /* a picture the browser can't read leaves the player grey */ }
      if (mine === turn) wear(els, three);
    };
    img.onerror = () => { if (mine === turn) wear(els, null); };
    img.src = url;
  }

  // ------------------------------------------------------------------------------------------ the lens
  const NS = "http://www.w3.org/2000/svg", RIM = 34, BEND = 96;                    // how wide the bent edge is and how far it pushes, px
  const chromium = (() => { const b = navigator.userAgentData && navigator.userAgentData.brands; return b && b.length ? b.some((x) => /Chromium/i.test(x.brand)) : /Chrome\//.test(navigator.userAgent || ""); })();
  // a picture whose red and green say how far each spot is pushed: nothing (128, 128) in the middle, inwards near the round edge
  function mapOf(w, h, r) {
    const k = Math.min(1, 320 / Math.max(w, h)), W = Math.max(8, Math.round(w * k)), H = Math.max(8, Math.round(h * k)), R = Math.min(r * k, W / 2, H / 2), rim = Math.max(2, Math.min(RIM, Math.min(w, h) / 2.4) * k);
    const c = document.createElement("canvas"); c.width = W; c.height = H; const x = c.getContext("2d"), im = x.createImageData(W, H), d = im.data;
    for (let j = 0, i = 0; j < H; j++) for (let n = 0; n < W; n++, i += 4) {
      const px = n + .5 - W / 2, py = j + .5 - H / 2, qx = Math.abs(px) - W / 2 + R, qy = Math.abs(py) - H / 2 + R, len = Math.hypot(Math.max(qx, 0), Math.max(qy, 0));
      const deep = R - len - Math.min(Math.max(qx, qy), 0), nx = len ? Math.sign(px) * Math.max(qx, 0) / len : qx > qy ? Math.sign(px) : 0, ny = len ? Math.sign(py) * Math.max(qy, 0) / len : qx > qy ? 0 : Math.sign(py);
      const t = Math.max(0, Math.min(1, 1 - deep / rim)), s = t * t;
      d[i] = 128 - 127 * nx * s; d[i + 1] = 128 - 127 * ny * s; d[i + 2] = 128; d[i + 3] = 255;
    }
    x.putImageData(im, 0, 0); return c.toDataURL();
  }
  let defs = null, made = 0;
  function lens(el) {
    if (!chromium || !window.ResizeObserver) return;
    if (!defs) { const s = document.createElementNS(NS, "svg"); s.setAttribute("class", "pldefs"); s.setAttribute("aria-hidden", "true"); defs = s; document.body.append(s); }
    const f = document.createElementNS(NS, "filter"), img = document.createElementNS(NS, "feImage"), push = document.createElementNS(NS, "feDisplacementMap"), id = "pllens" + ++made;
    for (const [n, v] of Object.entries({ id, x: 0, y: 0, width: "100%", height: "100%", "color-interpolation-filters": "sRGB" })) f.setAttribute(n, v);
    img.setAttribute("preserveAspectRatio", "none"); img.setAttribute("result", "map");
    for (const [n, v] of Object.entries({ in: "SourceGraphic", in2: "map", scale: BEND, xChannelSelector: "R", yChannelSelector: "G" })) push.setAttribute(n, v);
    f.append(img, push); defs.append(f);
    document.documentElement.setAttribute("data-refract", "");                     // glass.css has the rule
    let was = "";
    new ResizeObserver(() => {
      const w = el.offsetWidth, h = el.offsetHeight, now = w + "x" + h; if (w < 24 || h < 24 || now === was) return;
      was = now; img.setAttribute("href", mapOf(w, h, parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0)); el.style.setProperty("--refract", `url(#${id})`);
    }).observe(el);
  }

  // ------------------------------------------------------------------------------------------ the bar grows into the full view, and back
  const EASE = "cubic-bezier(.3, .75, .15, 1)"; let running = [];
  const still = () => calm() || !document.body.animate;
  const settle = () => { for (const a of running) a.cancel(); running = []; };
  // out: the bar and its small cover; into: the full view and its big one. shut = the way back. Then done(), at once with calm motion
  function grow({ bar, small, full, big, shut, done = () => {} }) {
    settle();
    if (still() || !bar || !bar.offsetWidth) return done();
    const b = bar.getBoundingClientRect(), W = innerWidth, H = innerHeight, r = parseFloat(getComputedStyle(bar).borderTopLeftRadius) || 24, ms = shut ? 340 : 480, o = { duration: ms, easing: EASE, fill: "both", direction: shut ? "reverse" : "normal" };
    if (shut) o.easing = "cubic-bezier(.6, 0, .7, .25)";                            // played backwards, so it still starts quickly and lands softly
    const main = full.animate([{ clipPath: `inset(${b.top}px ${W - b.right}px ${H - b.bottom}px ${b.left}px round ${r}px)`, opacity: 0 }, { opacity: 1, offset: .16 }, { clipPath: "inset(0px 0px 0px 0px round 0px)", opacity: 1 }], o); running = [main];
    if (small && big && small.offsetWidth && big.offsetWidth) {
      const s = small.getBoundingClientRect(), t = big.getBoundingClientRect();
      running.push(big.animate([{ translate: `${s.left + s.width / 2 - t.left - t.width / 2}px ${s.top + s.height / 2 - t.top - t.height / 2}px`, scale: String(s.width / t.width) }, { translate: "0px 0px", scale: "1" }], o));
    }
    main.onfinish = () => { settle(); done(); };
  }

  // rows that stay glide to where they are now, new ones come in. draw() puts the new rows there
  function glide(box, draw) {
    if (still() || !box.offsetWidth) return draw();
    const seen = () => {
      const m = new Map(), end = box.getBoundingClientRect().bottom, from = box.getBoundingClientRect().top;
      for (const li of box.querySelectorAll("li[data-k]")) { const r = li.getBoundingClientRect(); if (r.top > end) break; if (r.bottom >= from && !m.has(li.dataset.k)) m.set(li.dataset.k, [li, r.top]); }
      return m;
    };
    const was = seen(); draw();
    let n = 0;
    for (const [k, [li, y]] of seen()) {
      const w = was.get(k);
      if (w && Math.abs(w[1] - y) > 1) li.animate([{ transform: `translateY(${w[1] - y}px)` }, { transform: "none" }], { duration: 460, easing: "cubic-bezier(.2, .8, .2, 1)" });
      else if (!w && was.size) li.animate([{ opacity: 0, transform: "translateY(14px)" }, { opacity: 1, transform: "none" }], { duration: 380, delay: Math.min(n++, 8) * 25, easing: "cubic-bezier(.2, .8, .2, 1)", fill: "backwards" });
    }
  }
  // parts that stay glide to where change() puts them, and what it brings in rises
  function shift(els, change, added) {
    if (still()) return change();
    const box = (el) => el.getBoundingClientRect(), was = els.map(box), there = added.offsetWidth; change();
    els.forEach((el, i) => { const a = was[i], b = box(el); if (a.width && b.width) el.animate([{ transform: `translate(${a.left + a.width / 2 - b.left - b.width / 2}px, ${a.top + a.height / 2 - b.top - b.height / 2}px) scale(${a.width / b.width})` }, { transform: "none" }], { duration: 560, easing: "cubic-bezier(.2, .8, .2, 1)" }); });
    if (!there && added.offsetWidth) added.animate([{ opacity: 0, transform: "translateY(40px)" }, { opacity: 1, transform: "none" }], { duration: 560, delay: 90, easing: "cubic-bezier(.2, .8, .2, 1)", fill: "backwards" });
  }
  // one part takes the place of another: it comes in from the side (px)
  const swap = (el, from) => { if (el && !still()) el.animate([{ opacity: 0, transform: `translateX(${from}px)` }, { opacity: 1, transform: "none" }], { duration: 420, easing: "cubic-bezier(.2, .8, .2, 1)" }); };
  const pop = (el) => { if (el && !still()) el.animate([{ opacity: 0, transform: "scale(.4)" }, { opacity: 1, transform: "none" }], { duration: 260, easing: "cubic-bezier(.2, 1.4, .4, 1)" }); };

  window.SonoPlayerLook = { paint, lens, grow, glide, shift, swap, pop, _hues: hues, _shades: shades, _tables: { light: LIGHT, dark: DARK } };
})();
