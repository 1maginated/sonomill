// prefs.js - applies the per-browser look settings (Q1 status colour, Q4 backdrop picture) to <html>
import { prefs } from './store.js';
import { applyGlassFx } from './refract.js';
import { setReflectSource, applyReflect } from './reflect.js';   // UI-02, 20 Nov 2026: highlight follows the wallpaper

let wallpaperVideo = null, wallpaperSeq = 0, paletteKey = '', reflectKey = null;

// 2 Dec 2026: a saved wallpaper is a dashboard path ("/app/user-backdrop.jpg"). Opened from the listener page's Admin tab
// (/sonomill/admin/...), that path pointed at the listener page itself and the wallpaper never loaded. The listener page's
// proxy rewrites quoted "/app/ starts in this file to its own prefix, so this constant always names the right folder.
const APP_BASE = '/app/';
export function wallpaperUrl(path) {
  // a regex, not a quoted string: the proxy would rewrite a quoted path here too and the test would never match
  return path && /^\/app\//.test(path) ? APP_BASE + path.replace(/^\/app\//, '') : (path || '');
}

function feedReflect(url, video) {
  if (reflectKey === url) return;               // applyPrefs runs often; only a real wallpaper change resets the sampler
  reflectKey = url;
  if (!url) setReflectSource(null, null);
  else if (video) setReflectSource(null, wallpaperVideo);
  else setReflectSource(url, null);
}

function clearWallpaperPalette() {
  const root = document.documentElement;
  ['--ink', '--ink-raised', '--chart-1', '--chart-2', '--on-ink', '--wallpaper-accent', '--wallpaper-secondary'].forEach(k => root.style.removeProperty(k));
  root.removeAttribute('data-wallpaper-palette');
  paletteKey = '';
}

// HSL (0..1 each) to [r, g, b] bytes, the same formula the palette always used.
function hslBytes(hue, saturation, lightness) {
  const chroma = (1 - Math.abs(2 * lightness - 1)) * saturation, x = chroma * (1 - Math.abs((hue * 6) % 2 - 1)), m = lightness - chroma / 2;
  const rgb = hue < 1/6 ? [chroma,x,0] : hue < 2/6 ? [x,chroma,0] : hue < 3/6 ? [0,chroma,x] : hue < 4/6 ? [0,x,chroma] : hue < 5/6 ? [x,0,chroma] : [chroma,0,x];
  return rgb.map(v => Math.round((v + m) * 255));
}

// WCAG 2 contrast ratio of two [r, g, b] byte colours.
function contrastRatio(a, b) {
  const lum = c => c.map(v => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); })
    .reduce((s, v, i) => s + v * [.2126, .7152, .0722][i], 0);
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + .05) / (y + .05);
}

// UI-04 (22 Nov 2026): the accent's lightness. Start where the palette always did (.36 light, .70 dark) and step away
// from the --on-ink text colour (white in light mode, #111214 in dark mode) until the pair reaches 4.5:1 (with a little
// margin for rounding), so every wallpaper hue gives readable button text.
function inkLightness(hue, saturation, dark) {
  const text = dark ? [17, 18, 20] : [255, 255, 255];
  let l = dark ? .70 : .36;
  for (let i = 0; i < 40 && contrastRatio(hslBytes(hue, saturation, l), text) < 4.6; i++) l += dark ? .01 : -.01;
  return l;
}

function setWallpaperPalette(source, seq, key) {
  if (seq !== wallpaperSeq || !source || prefs.wallpaperPalette() !== true) return;
  try {
    const c = document.createElement('canvas'); c.width = c.height = 24;
    const g = c.getContext('2d', { willReadFrequently: true });
    const sources = Array.isArray(source) ? source : [source], frames = [];
    for (const frame of sources) {
      if (frame instanceof Uint8ClampedArray) frames.push(frame);
      else { g.drawImage(frame, 0, 0, 24, 24); frames.push(g.getImageData(0, 0, 24, 24).data); }
    }
    const bins = Array.from({ length: 24 }, () => ({ weight: 0, sin: 0, cos: 0, sat: 0 }));
    let luminance = 0, n = 0;
    for (const px of frames) {
      for (let i = 0; i < px.length; i += 4) {
        if (px[i + 3] < 220) continue;
        const r = px[i] / 255, green = px[i + 1] / 255, b = px[i + 2] / 255;
        const hi = Math.max(r, green, b), lo = Math.min(r, green, b), d = hi - lo, sat = hi ? d / hi : 0;
        luminance += .2126 * r + .7152 * green + .0722 * b; n++;
        if (sat < .14) continue;
        let h = 0;
        if (d) h = hi === r ? ((green - b) / d + (green < b ? 6 : 0)) / 6 : hi === green ? ((b - r) / d + 2) / 6 : ((r - green) / d + 4) / 6;
        const weight = sat * Math.max(.2, 1 - Math.abs(hi - .55));
        const bin = bins[Math.floor(h * bins.length) % bins.length];
        bin.weight += weight; bin.sin += Math.sin(h * Math.PI * 2) * weight; bin.cos += Math.cos(h * Math.PI * 2) * weight; bin.sat += sat * weight;
      }
    }
    if (!n) return;
    const redSeam = { weight: bins[0].weight + bins[23].weight, sin: bins[0].sin + bins[23].sin, cos: bins[0].cos + bins[23].cos, sat: bins[0].sat + bins[23].sat };
    bins[0] = redSeam; bins.pop();
    const ranked = bins.slice().sort((a, b) => b.weight - a.weight);
    const dominant = ranked[0];
    const hueOf = bin => (Math.atan2(bin.sin, bin.cos) / (Math.PI * 2) + 1) % 1;
    const h = dominant.weight ? hueOf(dominant) : 215 / 360;
    const sat = dominant.weight ? Math.max(.38, Math.min(.66, dominant.sat / dominant.weight)) : .22;
    const dark = document.documentElement.dataset.theme === 'dark';
    const toRgb = (hue, saturation, lightness) => 'rgb(' + hslBytes(hue, saturation, lightness).join(' ') + ')';
    // 22 Nov 2026 (UI-04): the accent is a button background under --on-ink text, so it must reach WCAG 4.5:1. A fixed
    // lightness gave green and yellow wallpapers about 3 to 3.7:1; keep the hue and saturation and move the lightness instead.
    const l = inkLightness(h, sat, dark);
    const accent = toRgb(h, sat, l), root = document.documentElement;
    const secondary = ranked.slice(1).find(bin => bin.weight >= dominant.weight * .22 && Math.min(Math.abs(hueOf(bin) - h), 1 - Math.abs(hueOf(bin) - h)) >= .09);
    const secondAccent = secondary ? toRgb(hueOf(secondary), Math.max(.38, Math.min(.66, secondary.sat / secondary.weight)), l) : '';
    root.style.setProperty('--ink', accent);
    root.style.setProperty('--ink-raised', 'color-mix(in srgb, ' + accent + ', ' + (dark ? 'white' : 'black') + ' 12%)');
    root.style.setProperty('--chart-1', accent);
    if (secondAccent) { root.style.setProperty('--chart-2', secondAccent); root.style.setProperty('--wallpaper-secondary', secondAccent); }
    else { root.style.removeProperty('--chart-2'); root.style.removeProperty('--wallpaper-secondary'); }
    root.style.setProperty('--on-ink', dark ? '#111214' : '#ffffff');
    root.style.setProperty('--wallpaper-accent', accent);
    root.setAttribute('data-wallpaper-palette', '');
    paletteKey = key;
  } catch (e) { /* a format the browser cannot sample still works as a wallpaper */ }
}

function sampleVideoPalette(video, seq, key, frames = []) {
  if (seq !== wallpaperSeq || prefs.wallpaperPalette() !== true) return;
  try {
    const c = document.createElement('canvas'); c.width = c.height = 24;
    const g = c.getContext('2d', { willReadFrequently: true });
    g.drawImage(video, 0, 0, 24, 24); frames.push(g.getImageData(0, 0, 24, 24).data);
  } catch (e) { return; }
  if (frames.length >= 4) { setWallpaperPalette(frames, seq, key); return; }
  setTimeout(() => sampleVideoPalette(video, seq, key, frames), 850);
}

function applyWallpaper(url, forcePalette = false) {
  const root = document.documentElement;
  const video = /\.mp4(?:\?|$)|\.webm(?:\?|$)/i.test(url || '');
  if (wallpaperVideo && (!video || wallpaperVideo.src !== new URL(url, location.href).href)) {
    wallpaperVideo.pause(); wallpaperVideo.removeAttribute('src'); wallpaperVideo.load(); wallpaperVideo.remove(); wallpaperVideo = null;
  }
  root.style.removeProperty('--backdrop-image');
  if (!url) { wallpaperSeq++; clearWallpaperPalette(); feedReflect('', false); return; }
  if (forcePalette) clearWallpaperPalette();
  const key = url + '|' + root.dataset.theme;
  if (prefs.wallpaperPalette() && paletteKey && paletteKey !== key) clearWallpaperPalette();
  if (video) {
    if (!wallpaperVideo) {
      wallpaperVideo = document.createElement('video');
      wallpaperVideo.className = 'wallpaper-video'; wallpaperVideo.muted = true; wallpaperVideo.loop = true;
      wallpaperVideo.autoplay = true; wallpaperVideo.playsInline = true; wallpaperVideo.setAttribute('aria-hidden', 'true');
      document.body.insertBefore(wallpaperVideo, document.getElementById('app'));
    }
    if (wallpaperVideo.src !== new URL(url, location.href).href) { wallpaperVideo.src = url; wallpaperVideo.load(); }
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) wallpaperVideo.pause();
    else wallpaperVideo.play().catch(() => {});
    const seq = ++wallpaperSeq;
    if (prefs.wallpaperPalette() && paletteKey !== key) {
      if (wallpaperVideo.readyState >= 2) sampleVideoPalette(wallpaperVideo, seq, key);
      else wallpaperVideo.addEventListener('loadeddata', () => sampleVideoPalette(wallpaperVideo, seq, key), { once: true });
    }
  } else {
    root.style.setProperty('--backdrop-image', 'url("' + url.replace(/["\\]/g, '') + '")');
    const seq = ++wallpaperSeq;
    if (prefs.wallpaperPalette() && paletteKey !== key) {
      const img = new Image(); img.onload = () => setWallpaperPalette(img, seq, key); img.src = url;
    }
  }
  if (!prefs.wallpaperPalette()) clearWallpaperPalette();
  feedReflect(url, video);
}

export function applyPrefs(forceWallpaper = false) {
  const root = document.documentElement;
  const theme = prefs.theme();
  const dark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  root.setAttribute('data-theme', dark ? 'dark' : 'light');
  root.setAttribute('data-density', prefs.density() === 'compact' ? 'compact' : 'comfortable');
  root.setAttribute('data-text-size', prefs.textSize() === 'large' ? 'large' : 'normal');
  const scheme = document.querySelector('meta[name="color-scheme"]');
  if (scheme) scheme.content = dark ? 'dark' : 'light';
  if (prefs.signal() === 'hue') root.setAttribute('data-signal', 'hue'); else root.removeAttribute('data-signal');
  const bd = prefs.backdrop();
  const wallpaper = bd && /^\/app\/[\w./-]+\.(png|svg|jpg|mp4|webm)(\?v=\d+)?$/i.test(bd) ? bd : '';
  applyWallpaper(wallpaperUrl(wallpaper), forceWallpaper);
  if (wallpaper && prefs.wallpaperPalette()) root.setAttribute('data-wallpaper-palette', '');
  // liquid glass: 0 switches it off (old frosted look); the amount drives --lg (0 to 1) in css/glass.css
  const g = Math.max(0, Math.min(100, Number(prefs.glass()) || 0));
  const lens = Math.max(0, Math.min(64, Number(prefs.glassLens()) || 0));
  const reflection = Math.max(0, Math.min(100, Number(prefs.glassReflection()) || 0));
  const reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-transparency: reduce)').matches);
  if (g > 0 && !reduce) { root.setAttribute('data-glass', ''); root.style.setProperty('--lg', String(g / 100)); }
  else { root.removeAttribute('data-glass'); root.style.removeProperty('--lg'); }
  root.style.setProperty('--lg-reflect', String(reflection / 100));
  applyGlassFx(g > 0 && !reduce, g / 100, prefs.refract() !== false, lens);
  applyReflect(g > 0 && !reduce && reflection > 0 && !!wallpaper);
}

const osTheme = window.matchMedia('(prefers-color-scheme: dark)');
if (osTheme.addEventListener) osTheme.addEventListener('change', () => { if (prefs.theme() === 'system') applyPrefs(); });
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
if (reduceMotion.addEventListener) reduceMotion.addEventListener('change', () => {
  if (!wallpaperVideo) return;
  if (reduceMotion.matches) wallpaperVideo.pause(); else wallpaperVideo.play().catch(() => {});
});
