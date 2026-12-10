// store.js - tiny observable store plus the browser-storage keys (plan 13.5: new keys are navdash.ui.*; navdash.collapsed and navdash.agtok are read as before)
const mem = {};
const subs = {};

export const store = {
  get: k => mem[k],
  set(k, v) { mem[k] = v; (subs[k] || []).slice().forEach(f => { try { f(v); } catch (e) { console.error(e); } }); },
  on(k, f) { (subs[k] = subs[k] || []).push(f); return () => { subs[k] = (subs[k] || []).filter(x => x !== f); }; },
};

// 10 Dec 2026: opened through the listener page's Admin tab, every admin shares one address, so one browser used by two admins
// shared one wallpaper, theme and layout. There the proxy names the signed-in admin (SONO_ADMIN.uid) and every key gets
// "@<username>"; the old shared keys are not read there, so nothing of one admin shows for another. The owner's own
// dashboard on this PC (no proxy) keeps the plain keys.
const who = (() => { try { const u = globalThis.SONO_ADMIN && globalThis.SONO_ADMIN.uid; return u ? String(u) : ''; } catch (e) { return ''; } })();
const key = k => (who ? k + '@' + who : k);
export const ls = {
  get(k, d) { try { const v = JSON.parse(localStorage.getItem(key(k))); return v == null ? d : v; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(key(k), JSON.stringify(v)); } catch (e) { /* storage may be blocked; the UI still works */ } },
  del(k) { try { localStorage.removeItem(key(k)); } catch (e) { /* ignore */ } },
  has(k) { try { return localStorage.getItem(key(k)) != null; } catch (e) { return false; } },
};

// collapsed cards are shared with the classic page on purpose (same key, same shape: {panelId: true})
export const collapsed = {
  all() { const o = ls.get('navdash.collapsed', {}); return o && typeof o === 'object' ? o : {}; },
  is(id) { return !!this.all()[id]; },
  set(id, on) { const o = this.all(); if (on) o[id] = true; else delete o[id]; ls.set('navdash.collapsed', o); },
};

export const prefs = {
  signal: () => ls.get('navdash.ui.signal', 'hue'),        // Q1: monochrome look, green/amber/red only on dots and alert edges
  backdrop: () => ls.get('navdash.ui.backdrop', ''),       // Q4: optional picture for the backdrop slot
  refract: () => ls.get('navdash.ui.refract', true),       // edge refraction on the glass panels (Chromium browsers only)
  glass: () => ls.get('navdash.ui.glass', 70),             // liquid glass amount 0 to 100 (0 = the old frosted look)
  glassLens: () => ls.get('navdash.ui.glassLens', 36),
  glassReflection: () => ls.get('navdash.ui.glassReflection', 58),
  theme: () => ls.get('navdash.ui.theme', 'system'),
  density: () => ls.get('navdash.ui.density', 'comfortable'),
  textSize: () => ls.get('navdash.ui.textSize', 'normal'),
  overview: () => ls.get('navdash.ui.overview', {}),
  wallpaperPalette: () => ls.get('navdash.ui.wallpaperPalette', false),

};
