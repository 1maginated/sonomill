// sections.js - shared building blocks for the fixed pages (dashboard redesign, 21 Nov 2026).
// The pages no longer stack generic panel cards. Each page draws its own sections; the Python panels are only data sources.
// A section is a plain card with a title, an optional one-line summary, and a body the page fills. No menu, no collapse, no footer.
import { esc, age as fmtAge } from '../util.js';
import { getJSON, watch } from '../api.js';
import { icon } from './icon.js';
import { skeleton } from './skeleton.js';
import { renderBlock } from '../blocks/index.js';
import { hydrate } from '../blocks/hydrate.js';

export const num = n => (n == null || n === '' || !Number.isFinite(Number(n)) ? 'n/a' : Number(n).toLocaleString());
export const pct = (a, b) => (b ? Math.round((100 * a) / b) + '%' : 'n/a');
export const plural = (n, one, many) => (Number(n) === 1 ? one : many);
export const unavailable = what => `<div class="errstate"><div><b>Unavailable</b><br>${esc(what)}</div></div>`;
export const put = (el, html) => { if (el && el.__h !== html) { el.innerHTML = html; el.__h = html; hydrate(el); } };
export const text = (el, s) => { if (el && el.textContent !== s) el.textContent = s; };

export function dur(s) {
  if (s == null) return 'n/a';
  const m = Math.round(s / 60);
  if (m < 90) return m + ' min';
  const h = Math.floor(m / 60);
  return h < 48 ? h + ' h ' + String(m % 60).padStart(2, '0') + ' min' : Math.round(h / 24) + ' d';
}
export const ago = s => (s == null ? '' : fmtAge(s) + ' ago');

// a section. `panel` puts data-panel on it, so action buttons inside (blocks/actions.js) reach that panel's act().
export function section({ id, ic, title, sub = '', cls = '', panel = '', body = '' }) {
  return `<section class="card sx ${cls}" id="sx-${esc(id)}"${panel ? ` data-panel="${esc(panel)}"` : ''} aria-labelledby="sx-${esc(id)}-t">
    <div class="chead">${ic ? `<span class="ico">${icon(ic)}</span>` : ''}<div class="ct"><h3 id="sx-${esc(id)}-t">${esc(title)}</h3><div class="sum" id="sx-${esc(id)}-s">${esc(sub)}</div></div><span class="sx-meta" id="sx-${esc(id)}-m"></span></div>
    <div class="sx-body" id="sx-${esc(id)}-b">${body || skeleton(2)}</div></section>`;
}
export const bodyOf = (root, id) => root.querySelector('#sx-' + id + '-b');
export const subOf = (root, id) => root.querySelector('#sx-' + id + '-s');
export const metaOf = (root, id) => root.querySelector('#sx-' + id + '-m');

// one of a panel's own blocks, drawn as a component inside a designed section. Panels still return blocks; a fixed page picks the
// ones it wants by type (and title when there are several). Returns '' when the panel no longer sends that block.
export function pick(res, type, title) {
  const bs = (res && Array.isArray(res.blocks) ? res.blocks : []).filter(b => b && b.type === type);
  if (title === undefined) return bs[0] || null;
  return bs.find(b => (b.title || '') === title) || bs.find(b => String(b.title || '').toLowerCase().startsWith(String(title).toLowerCase())) || null;
}
export const block = b => (b ? renderBlock(Object.assign({}, b, { title: b.title && !b.keepTitle ? '' : b.title })) : '');
export const blockTitled = b => (b ? renderBlock(b) : '');

// how old the data is, honestly: "updated 2 min ago", with "refreshing" while the server is fetching a newer copy
export function freshness(res) {
  if (!res) return '';
  const t = res.updated ? Date.now() / 1000 - res.updated : null;
  const bits = [t != null ? 'updated ' + ago(t) : ''];
  if (res.stale_s) bits.push('refreshing');
  return bits.filter(Boolean).join(' · ');
}

// watch a panel's data while `el` is on screen. onData(res) draws; onError(e) shows the error state. A panel that comes back stale
// (the server is refreshing it) is asked again after 4 s instead of waiting a whole period.
export function watchPanel(el, id, every, onData, onError) {
  let quick = 0;
  const w = watch(el, async () => {
    try {
      const res = await getJSON('/api/panel/' + encodeURIComponent(id));
      onData(res);
      clearTimeout(quick);
      if (res && res.stale_s) quick = setTimeout(() => w.refresh(), 4000);
    } catch (e) { if (onError) onError(e); }
  }, every);
  return { refresh: () => w.refresh(), stop() { clearTimeout(quick); w.stop(); } };
}

// loading feedback that counts, so a slow source never looks like a broken page
export function waiting(label = 'Loading') {
  return `<div class="sx-wait" data-since="${Date.now()}" role="status"><span class="spin" aria-hidden="true"></span><span class="w-t">${esc(label)}...</span></div>`;
}
export function tickWaits(root) {
  const t = setInterval(() => {
    root.querySelectorAll('.sx-wait').forEach(w => {
      // a card further down loads when you scroll to it (api.js watch), so its wait starts when it is first on screen
      if (!w.dataset.seen) {
        const r = w.getBoundingClientRect();
        if (r.bottom <= 0 || r.top >= window.innerHeight) return;
        w.dataset.seen = '1'; w.dataset.since = String(Date.now());
      }
      const s = Math.round((Date.now() - Number(w.dataset.since)) / 1000), el = w.querySelector('.w-t');
      if (s >= 3 && el) el.textContent = el.textContent.replace(/(\.\.\.|, \d+ s\.\.\.)$/, '') + ', ' + s + ' s...';
      if (s >= 20 && !w.dataset.slow) { w.dataset.slow = '1'; w.insertAdjacentHTML('beforeend', '<span class="muted"> The server is slow to answer; it keeps trying.</span>'); }
    });
  }, 1000);
  return () => clearInterval(t);
}

// segmented control (a radio group) with keyboard support; onPick(id) when it changes
export function seg(label, items, cur, attr = 'seg') {
  return `<div class="seg" role="radiogroup" aria-label="${esc(label)}">${items.map(([id, t]) =>
    `<button type="button" role="radio" data-${attr}="${esc(id)}" aria-checked="${id === cur}" tabindex="${id === cur ? 0 : -1}">${esc(t)}</button>`).join('')}</div>`;
}
export function wireSeg(bar, attr, onPick) {
  bar.addEventListener('click', e => {
    const b = e.target.closest('[data-' + attr + ']'); if (!b || b.getAttribute('aria-checked') === 'true') return;
    bar.querySelectorAll('[role="radio"]').forEach(x => { const on = x === b; x.setAttribute('aria-checked', String(on)); x.tabIndex = on ? 0 : -1; });
    onPick(b.dataset[attr]);
  });
  bar.addEventListener('keydown', e => {
    const all = Array.from(bar.querySelectorAll('[role="radio"]')); let i = all.indexOf(document.activeElement);
    if (i < 0) return;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') i = (i + 1) % all.length; else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') i = (i - 1 + all.length) % all.length;
    else if (e.key === 'Home') i = 0; else if (e.key === 'End') i = all.length - 1; else return;
    e.preventDefault(); all[i].focus(); all[i].click();
  });
}

// a panel's stats block as a compact list (label, value, note): for values that are sentences, such as a commit message,
// which the big-number tiles would blow up
export function statList(b) {
  const items = (b && b.items) || [];
  if (!items.length) return '';
  return `<dl class="meta-list stat-list">${items.map(i => `<dt>${esc(i.label)}</dt><dd><b>${esc(i.value)}</b>${i.sub ? ` <span class="muted">${esc(i.sub)}</span>` : ''}</dd>`).join('')}</dl>`;
}

// plain names for the feedhealth checks, shared by Today and System > Backups
const CHECK_NAME = { 'Navidrome DB backup': 'Music database backup', 'Google Drive backup': 'Cloud backup', 'Google Drive uploads': 'Drive uploads',
  'AmpSonic starts': 'Phone plays recorded', 'browser listens': 'Browser listens recorded', 'scheduled tasks': 'Scheduled tasks', dependencies: 'Dependencies',
  'feed checks': 'Safety checks', 'listener isolation': 'Listeners kept apart', 'plugin starts': 'Plugin plays recorded', 'public link': 'Public link', 'direct link': 'Direct link', 'dashboard access': 'Dashboard access', 'system drive': 'System drive' };

// a checklist row: dot + name + one line of text, and under it the technical part when the check has one (detail; not on a row that links on). Used by Safety (Today) and Backups (System).
export function checkRow(c, href) {
  c = Object.assign({}, c, { name: CHECK_NAME[c.name] || String(c.name || '').replace(/^listener /, 'Listener ') });
  const lv = c.level === 'bad' ? 'bad' : c.level === 'warn' ? 'warn' : c.level === 'ok' ? 'ok' : 'off';
  const word = { ok: 'OK', warn: 'Check', bad: 'Problem', off: 'Unknown' }[lv];
  const t = String(c.text || '').replace(/\bsnapshot [0-9a-f]{12,}:\s*/i, '').replace(/\s*\(navidrome_backup_[^)]*\)/, '');   // ids and file names add nothing here
  const inner = `<span class="dot" data-s="${lv}" aria-hidden="true"></span><span class="ck-n">${esc(c.name)}</span><span class="ck-t">${esc(t)}${c.detail && !href ? `<span class="ck-d">${esc(c.detail)}</span>` : ''}</span><span class="sr-only">${word}</span>`;
  return href ? `<a class="ck" data-l="${lv}" href="${esc(href)}">${inner}</a>` : `<div class="ck" data-l="${lv}">${inner}</div>`;
}
