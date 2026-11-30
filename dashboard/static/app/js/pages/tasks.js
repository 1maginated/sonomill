// tasks.js - the Tasks page (plan 9.2): what is running, what is queued, what has stopped updating, what finished, plus the scheduled tasks.
// Data: /api/feed tasks (one entry per source, never ten covers). Read-only: the only controls here are the source filter and links to the owning page.
// A "stale" task is one whose status file has stopped changing while it still says it is running; it gets its own section so it is not mistaken for live work.
import { esc } from '../util.js';
import { store, ls } from '../store.js';
import { icon } from '../ui/icon.js';
import { mountCard } from '../ui/card.js';
import { taskRow, SOURCES } from '../blocks/tasks.js';

const SECS = [
  ['running', 'Running now', 'Work that is in progress and reporting', t => t.state === 'running'],
  ['waiting', 'Waiting', 'Queued, not started yet', t => t.state === 'waiting'],
  ['stale', 'Not updating', 'Marked as running, but the status file has stopped changing', t => t.state === 'stale'],
  ['done', 'Recently finished', 'Finished in the last 24 hours', t => t.state === 'done'],
];
const FILTERS = [['all', 'All']].concat(Object.entries(SOURCES));

export function mount(root) {
  const key = 'navdash.ui.tasks.src';
  let src = ls.get(key, 'all');
  if (!FILTERS.some(f => f[0] === src)) src = 'all';
  root.innerHTML = `<div class="tkbar"><div class="tabs"><div class="seg" role="radiogroup" aria-label="Filter by source">${FILTERS.map(([id, t]) =>
      `<button type="button" role="radio" data-src="${esc(id)}" aria-checked="${id === src}" tabindex="${id === src ? 0 : -1}">${esc(t)}</button>`).join('')}</div></div>
    <span class="meta" id="tk-meta" aria-live="polite"></span></div>
    <div id="tk-body"></div><div id="tk-sched"></div>`;
  const body = root.querySelector('#tk-body'), meta = root.querySelector('#tk-meta'), schedEl = root.querySelector('#tk-sched');
  let card = null;

  function draw() {
    const f = store.get('feed');
    if (!f) {
      meta.textContent = store.get('feedErr') ? 'The status feed did not answer.' : 'Loading...';
      const html = store.get('feedErr') ? '<div class="errstate"><div><b>Unavailable</b><br>The status feed did not answer.</div></div>' : '';
      if (body.__h !== html) { body.innerHTML = html; body.__h = html; }
      return;
    }
    const list = (f.tasks || []).filter(t => src === 'all' || t.source === src);
    const n = id => list.filter(SECS.find(s => s[0] === id)[3]).length;
    meta.textContent = `${n('running')} running · ${n('waiting')} waiting` + (n('stale') ? ` · ${n('stale')} not updating` : '');
    const parts = SECS.map(([id, title, sub, test]) => {
      const rows = list.filter(test);
      if (!rows.length) return '';
      return `<section class="tsec" aria-labelledby="ts-${id}"><div class="sechead"><h2 id="ts-${id}">${esc(title)} (${rows.length})</h2><span>${esc(sub)}</span></div><div class="trows">${rows.map(taskRow).join('')}</div></section>`;
    }).join('');
    const none = list.length ? '' : `<div class="empty center">${icon('circle-check', 'xl')}<div><b>Nothing running${src === 'all' ? '' : ' for ' + esc(SOURCES[src])}</b><br>Tasks appear here while they work and for a day after they finish.</div></div>`;
    const html = parts + none;
    if (body.__h !== html) { body.innerHTML = html; body.__h = html; }
  }

  // the scheduled-tasks panel is hosted here (its table and alerts are its own); it belongs to the Server source
  function syncSched() {
    const want = src === 'all' || src === 'server';
    const p = (store.get('panels') || []).find(x => x.id === 'tasks');
    if (want && p && !card) card = mountCard(schedEl, { ...p, wide: false });
    else if (!want && card) { card.stop(); card = null; }
  }

  const bar = root.querySelector('.seg');
  bar.addEventListener('click', e => {
    const b = e.target.closest('[data-src]'); if (!b || b.dataset.src === src) return;
    src = b.dataset.src; ls.set(key, src);
    bar.querySelectorAll('[role="radio"]').forEach(x => { const on = x.dataset.src === src; x.setAttribute('aria-checked', String(on)); x.tabIndex = on ? 0 : -1; });
    draw(); syncSched();
  });
  bar.addEventListener('keydown', e => {
    const all = Array.from(bar.querySelectorAll('[role="radio"]')); let i = all.indexOf(document.activeElement);
    if (i < 0) return;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') i = (i + 1) % all.length; else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') i = (i - 1 + all.length) % all.length;
    else if (e.key === 'Home') i = 0; else if (e.key === 'End') i = all.length - 1; else return;
    e.preventDefault(); all[i].focus(); all[i].click();
  });
  draw(); syncSched();
  const off = [store.on('feed', draw), store.on('feedErr', draw)];
  return () => { off.forEach(f => f()); if (card) card.stop(); };
}
