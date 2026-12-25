// bettercopies.js - Library > File check, the card "Better copies by themselves" (25 Dec 2026, roadmap 55 step 3).
// Data and actions: panels/better_copies.py. The switch, how many a night, the list of what it would do, and the nights it
// worked with an Undo for each song and for the whole night.
import { esc, stamp } from '../util.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, num, plural } from '../ui/sections.js';
import { ask, whyNot } from './listenershared.js';

const POLL_MS = 3000;
const LIMITS = [5, 10, 25, 50];
const GROUPS = [
  ['same', 'Ready to swap', 'The same recording from start to end.'],
  ['check', 'For you to listen to', 'These stay as they are. If both sound right to you, press Use the better copy under Same song in two files.'],
  ['different', 'Not the same recording', 'These stay as they are.'],
];
const CSS = `
.bc-top { display: flex; flex-wrap: wrap; gap: var(--s3) var(--s5); align-items: center; }
.bc-top label { display: inline-flex; gap: var(--s2); align-items: center; }
.bc-list { list-style: none; margin: 0; padding: 0; }
.bc-list li { display: flex; gap: var(--s3); align-items: center; justify-content: space-between; padding: var(--s2) 0; border-bottom: 1px solid var(--line); }
.bc-list li:last-child { border-bottom: 0; }
.bc-list li > div { min-width: 0; overflow-wrap: anywhere; }
.bc-list .btn { flex: none; }
.bc-group { margin-top: var(--s4); }
.bc-group > summary { cursor: pointer; }
.bc-top select.inp { width: auto; }
@media (max-width: 767px) { .bc-list li { flex-direction: column; align-items: stretch; } .bc-top label, .bc-group > summary { min-height: 44px; align-items: center; } .bc-group > summary { padding: 12px 0; } .bc-list .btn, .bc .lx-btns .btn { min-height: 44px; } }
`;
function styleOnce() {
  if (document.getElementById('bc-css')) return;
  const s = document.createElement('style'); s.id = 'bc-css'; s.textContent = CSS; document.head.appendChild(s);
}

const name = r => `${esc(r.title)}${r.artist ? ` <span class="muted">${esc(r.artist)}</span>` : ''}`;

function rowHtml(r) {
  const files = r.verdict === 'same' ? `Now ${esc(r.from)}. Becomes ${esc(r.to)}, made from ${esc(r.new)}` : `${esc(r.old)} and ${esc(r.new)} (${esc(r.better)})`;
  return `<li><div><span>${name(r)}</span><div class="muted">${files}</div>${r.verdict === 'same' ? '' : `<div>${esc(r.why || '')}</div>`}</div></li>`;
}

function listHtml(d) {
  if (d.looking) {
    const r = d.running;
    return `<p role="status" class="lx-gap">${icon('refresh-cw')}${r && r.total ? `Listening to the songs you have twice: ${num(r.done)} of ${num(r.total)}.` : 'Looking for songs you have twice.'} Nothing is changed.</p>`;
  }
  if (d.failed) return `<p class="calm lx-gap">${icon('triangle-alert')}<span>The list didn't finish. Press Make the list again. If it keeps failing, digest/better-copies.log says why.</span></p>`;
  if (!d.at) return '';
  const when = `<p class="muted lx-gap">List from ${esc(stamp(d.at))}.${d.left ? ` ${num(d.left)} more ${plural(d.left, 'song is', 'songs are')} still to be listened to: make the list again to carry on.` : ''}${d.note ? ' ' + esc(d.note) : ''}</p>`;
  if (!d.total) return `${when}<p>No song Sonomill added has a better version in your own albums.</p>`;
  const of = g => d.rows.filter(r => (g === 'check' ? ['doubt', 'unsure', 'blocked'].includes(r.verdict) : r.verdict === g));
  return when + GROUPS.map(([g, title, about]) => {
    const rows = of(g);
    return rows.length ? `<details class="bc-group" data-group="${g}"${g === 'same' ? ' open' : ''}><summary><b>${title}</b> <span class="muted">${num(rows.length)}</span></summary><p class="muted">${about}</p><ul class="bc-list">${rows.map(rowHtml).join('')}</ul></details>` : '';
  }).join('') + (d.total > d.rows.length ? `<p class="muted">Showing ${num(d.rows.length)} of ${num(d.total)}.</p>` : '');
}

function nightsHtml(d) {
  if (!d.nights.length) return '';
  const one = n => {
    const songs = n.songs.map(s => `<li><div><span>${name({ title: s.title || s.old, artist: s.artist })}</span><div class="muted">${esc(s.label)}, made from ${esc(s.kept)}</div></div>${s.status === 'done'
      ? `<button type="button" class="btn sm" data-undo="${esc(s.run)}" aria-label="Undo ${esc(s.title || s.old)}"${d.undoing ? ' disabled' : ''}>Undo</button>` : '<span class="muted">Undone</span>'}</li>`).join('');
    const all = d.undoing === n.night ? '<p role="status">Putting the old files back.</p>'
      : n.swapped > 1 ? `<div class="lx-btns"><button type="button" class="btn" data-undo-night="${esc(n.night)}"${d.undoing ? ' disabled' : ''}>Undo all ${num(n.swapped)}</button></div>` : '';
    return `<details class="bc-group" data-group="${esc(n.night)}"><summary><b>${esc(stamp(n.at))}</b> <span class="muted">${n.swapped ? `${num(n.swapped)} ${plural(n.swapped, 'song', 'songs')} swapped` : 'undone'}</span></summary>${all}<ul class="bc-list">${songs}</ul></details>`;
  };
  return `<h4 class="lx-gap">What it did</h4>${d.undo_note ? `<p>${esc(d.undo_note)}</p>` : ''}${d.nights.map(one).join('')}`;
}

export function cardHtml(d) {
  const limits = LIMITS.includes(d.per_night) ? LIMITS : [...LIMITS, d.per_night].sort((a, b) => a - b);
  return `<p class="muted">When an album arrives, Sonomill can put its version in the place of the YouTube copy it added before. Plays, likes and playlists stay. Your own files aren't changed. It listens to both files first and leaves every pair it isn't sure about.</p>
    <div class="bc-top lx-gap">
      <label><input type="checkbox" id="bc-on" ${d.on ? 'checked' : ''}${d.looking && !d.on ? ' disabled' : ''}> Use better copies by themselves, at night</label>
      <label>At most <select id="bc-n" class="inp" aria-label="Most songs a night">${limits.map(n => `<option value="${n}"${n === d.per_night ? ' selected' : ''}>${num(n)} songs</option>`).join('')}</select> a night</label>
    </div>
    <div class="lx-btns lx-gap"><button type="button" class="btn${d.at || d.on ? '' : ' pri'}" data-look ${d.looking ? 'disabled' : ''}>${d.at ? 'Make the list again' : 'Show what it would do'}</button></div>
    ${listHtml(d)}${nightsHtml(d)}`;
}

export function mount(root) {
  styleOnce();
  root.innerHTML = `<div class="sys-grid lx bc">${section({ id: 'bc', ic: 'layers', title: 'Better copies by themselves', sub: 'off until you switch it on', cls: 'full', body: '<p class="muted">Loading.</p>' })}</div>`;
  let gone = false, timer = null, last = '';
  const draw = d => {
    const body = bodyOf(root, 'bc'), html = cardHtml(d);
    const sub = root.querySelector('#sx-bc-s'); if (sub) sub.textContent = d.on ? `on, up to ${num(d.per_night)} a night` : 'off';
    if (html !== last) {
      const open = new Map([...body.querySelectorAll('details[data-group]')].map(x => [x.dataset.group, x.open]));
      const focus = document.activeElement && body.contains(document.activeElement) ? document.activeElement.id : '';
      body.innerHTML = html; last = html;
      body.querySelectorAll('details[data-group]').forEach(x => { if (open.has(x.dataset.group)) x.open = open.get(x.dataset.group); });
      if (focus) { const f = body.querySelector('#' + focus); if (f) f.focus(); }
    }
    clearTimeout(timer);
    if (d.looking || d.undoing) timer = setTimeout(load, POLL_MS);
  };
  async function load() {
    try { const r = await getJSON('/api/panel/better_copies?fresh=1'); if (!gone && r.data) draw(r.data); }
    catch (e) { if (!gone) { last = ''; bodyOf(root, 'bc').innerHTML = `<p class="muted">${esc(e.message || e)}</p>`; } }
  }
  async function go(el, action, body, title, yes) {
    el.disabled = true;
    try { const r = await ask(`/api/action/better_copies/${action}`, body, title, yes); if (r) toast(r.message || 'Done'); }
    catch (e) { toast(whyNot(e)); }
    last = '';
    if (!gone) load();
  }
  const click = e => {
    const b = e.target.closest('[data-look],[data-undo],[data-undo-night]'); if (!b || b.disabled) return;
    if ('look' in b.dataset) go(b, 'look', {});
    else if (b.dataset.undo) go(b, 'undo', { run: b.dataset.undo }, 'Put the old file back?', 'Put it back');
    else go(b, 'undo_night', { night: b.dataset.undoNight }, 'Put the old files back?', 'Put them back');
  };
  const change = e => {
    if (e.target.id === 'bc-on') go(e.target, 'switch', { on: e.target.checked }, 'Use better copies by themselves?', 'Switch on');
    else if (e.target.id === 'bc-n') go(e.target, 'limit', { n: Number(e.target.value) });
  };
  root.addEventListener('click', click); root.addEventListener('change', change);
  load();
  return () => { gone = true; clearTimeout(timer); root.removeEventListener('click', click); root.removeEventListener('change', change); };
}
