// settingsearch.js - the command bar's single settings (24 Dec 2026, roadmap 78a). The list comes from the settings_list panel
// (sonomill/settings/catalogue.py): name, the other words people use for it, where it is, how to land on it and its value.
import { getJSON } from './api.js';
import { prefs, ls } from './store.js';
import { pageDef, tabsFor } from './pages.js';
import { hrefFor } from './router.js';

// "Two-step", "two step" and "TWO STEP" are the same words
export const norm = s => String(s == null ? '' : s).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f'\u2019]/g, '').replace(/[^a-z0-9%+]+/g, ' ').trim();

// How well an entry fits what was typed: 0 is best, -1 is no match. Every typed word has to be in the name, the place or the
// other words; a name that starts with it comes before one that holds it, and both before a match in the other words.
export function rank(item, typed) {
  const q = norm(typed), name = norm(item.label), rest = norm(item.sub) + ' ' + norm(item.key);
  if (!q) return -1;
  if (name === q) return 0;
  if (name.startsWith(q)) return 1;
  if ((' ' + name).includes(' ' + q)) return 2;
  const words = q.split(' ');
  if (words.every(w => (' ' + name).includes(' ' + w))) return 3;
  const all = ' ' + name + ' ' + rest;
  if (words.every(w => all.includes(' ' + w))) return (' ' + rest).includes(' ' + q) ? 4 : 5;
  if ((name + ' ' + rest).includes(q)) return 6;   // inside a word: "mixes" in "remixes"
  const run = s => s.replace(/ /g, '');
  return q.length > 3 && run(name + ' ' + rest).includes(run(q)) ? 7 : -1;   // "timezone", "2step"
}
export const search = (items, typed, max = 12) => items.map((x, i) => [rank(x, typed), i, x]).filter(r => r[0] >= 0)
  .sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, max).map(r => r[2]);

// settings kept in this browser: the page reads the value itself
function look(e) {
  const k = e.key.slice(5), v = k === 'home' ? ls.get('navdash.ui.home', 'overview') : prefs[k] && prefs[k]();
  if (e.show === 'set') return v ? 'Set' : 'Not set';
  if (e.show) return e.show[v] || '';
  return typeof v === 'boolean' ? (v ? 'On' : 'Off') : typeof v === 'object' ? '' : String(v);
}

// one row of the command bar for each setting this person can open
export function rows(entries) {
  return (entries || []).filter(e => pageDef(e.page) && tabsFor(e.page).some(t => t.id === e.tab)).map(e => {
    const tabs = tabsFor(e.page), t = tabs.find(x => x.id === e.tab);
    return { label: e.name, sub: pageDef(e.page).title + ', ' + t.title, key: e.words, value: e.key.startsWith('look.') ? look(e) : e.value,
      href: hrefFor(e.page, tabs[0].id === e.tab ? '' : e.tab), find: e.find, setting: true };
  });
}

let last = [];
export async function load() {
  const r = await getJSON('/api/panel/settings_list');
  last = (r && r.data && r.data.entries) || last;
  return rows(last);
}
export const known = () => rows(last);

/* ---------- landing on the control ---------- */
const CONTROL = 'input:not([type=hidden]), select, textarea, button';
const ROW = 'label, .switchrow, .cs-check, .lx-num, .lx-feat, .cx-field, .al-row, .sc-row, .glassctl, .field, li';
const WORDS = 'b, h3, h4, label, legend, summary, button';

export function spot(root, what) {
  if (/^[#.[]/.test(what)) return root.querySelector(what);
  return Array.from(root.querySelectorAll(WORDS)).find(x => x.textContent.trim().startsWith(what)) || null;
}

function show(el) {
  for (let d = el.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) if (el.parentElement !== d || el.tagName !== 'SUMMARY') d.open = true;
  let c = el.matches(CONTROL) ? el : el.tagName === 'LABEL' && el.htmlFor ? document.getElementById(el.htmlFor) : el.querySelector(CONTROL);
  const row = el.matches('.card, h3, h4, summary') ? el : (c || el).closest(ROW) || el;
  // a phone would open its keyboard over the page, so there the row takes the focus
  if (c && (c.disabled || !row.contains(c) || globalThis.matchMedia && matchMedia('(pointer: coarse)').matches)) c = null;
  row.scrollIntoView({ block: 'center' });
  const f = c || row;
  if (!c) f.tabIndex = -1;
  f.focus({ preventScroll: true });
  row.classList.remove('found'); void row.offsetWidth; row.classList.add('found');
  setTimeout(() => row.classList.remove('found'), 2600);
  return row;
}

// The page draws itself after its data arrives, so look again for a few seconds. The first choice gets a head start; then the
// next best will do (AI cover settings are hidden while AI is off, so the AI heading stands in). alive() stops it when
// the person has moved on.
export function land(root, find, alive = () => true, wait = { every: 100, first: 1200, all: 8000 }) {
  return new Promise(done => {
    const t0 = Date.now();
    const look1 = () => {
      if (!alive()) return done(null);
      const spent = Date.now() - t0, el = (spent < wait.first ? find.slice(0, 1) : find).map(w => spot(root, w)).find(Boolean);
      if (el) return done(show(el));
      if (spent > wait.all) return done(null);
      setTimeout(look1, wait.every);
    };
    look1();
  });
}
