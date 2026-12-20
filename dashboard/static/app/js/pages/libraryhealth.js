// libraryhealth.js - Library > Health (#/library/health), 18 Dec 2026 (roadmap item 48f step 2).
// Data and actions: panels\library_health.py, which reads digest\library-health.json (sonomill/ops/library_health.py).
// Shows copies of the same audio, the same song in two files, broken files, songs with no cover and songs with no
// genre. Scan now runs the read-only scan in the background. Ignore hides an item; Show again brings it back.
// Step 3 (18 Dec): on copies of the same audio, Keep this one moves the other copies out of the library to the
// duplicates quarantine after asking, and Recent fixes has an Undo for each (sonomill/ops/health_fix.py).
// Step 3b (19-20 Dec): Try the genre again on a No genre song, and Download again on a broken YouTube song (the repair
// pass swaps in a fresh copy only once it plays; panel data redownload has each asked song's state).
import { esc } from '../util.js';
import { icon } from '../ui/icon.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, num, plural } from '../ui/sections.js';

const PID = 'library_health';
// the confirm dialog's title and button for each fix that asks first (genre used to show "Put them back?")
const ASK = {
  keep: ['Move the other copies?', 'Move them'],
  undo: ['Put them back?', 'Put them back'],
  genre: ['Try the genre again?', 'Try again tonight'],
  redownload: ['Download a fresh copy?', 'Download again'],
};
const POLL_MS = 4000;
const CSS = `
.lh-list { display: grid; gap: 0; }
.lh-row { display: flex; gap: var(--s3); align-items: flex-start; justify-content: space-between; padding: var(--s2) 0; border-bottom: 1px solid var(--line); }
.lh-row:last-child { border-bottom: 0; }
.lh-row > div { min-width: 0; }
.lh-path { overflow-wrap: anywhere; display: block; }
.lh-fix { margin-top: 2px; }
.lh-row .btn { flex: none; }
.lh-copy { display: flex; gap: var(--s2); align-items: center; justify-content: space-between; padding: 2px 0; }
.lh-copy .lh-path { min-width: 0; }
.lh-copy .btn { flex: none; }
@media (max-width: 767px) { .lh-row { flex-direction: column; } .lh-row .btn { min-height: 44px; } .lh-copy { flex-direction: column; align-items: stretch; } .lh .lx-btns .btn { min-height: 44px; flex: 1; } }
`;
function styleOnce() {
  if (document.getElementById('lh-css')) return;
  const s = document.createElement('style'); s.id = 'lh-css'; s.textContent = CSS; document.head.appendChild(s);
}

let WAITING = [];   // song keys on the genre pass's try-again list (panel data genre_waiting)
let REDL = {};      // {key: {status: waiting | trying | fetching | gave_up | done, tries, note}} (panel data redownload)

// 48f step 3b part 2 (20 Dec 2026): Download again on a broken song Sonomill downloaded from YouTube
function redownload(it) {
  if (it.kind !== 'broken' || it.fix !== 'redownload') return '';
  const st = REDL[(it.keys || [])[0]];
  if (!st) return `<button type="button" class="btn" data-redl="${esc(it.id)}">Download again</button>`;
  const say = {
    fetching: 'Downloading a fresh copy now',
    waiting: 'Waiting for tonight\u2019s repair pass',
    trying: `Try ${num(st.tries)} of 3 didn\u2019t work; it tries again on another night`,
    done: 'A fresh copy is in. Scan again to update the list',
    gave_up: `Gave up${st.note ? ': ' + st.note : ''}`,
  }[st.status] || '';
  const again = st.status === 'gave_up' ? `<button type="button" class="btn" data-redl="${esc(it.id)}">Try again</button>` : '';
  return `<span class="muted">${esc(say)}</span>${again}`;
}

function row(it, again, waiting) {
  const keep = !again && it.kind === 'copies';
  const paths = (it.paths || []).map(p => keep
    ? `<div class="lh-copy"><span class="lh-path">${esc(p)}</span><button type="button" class="btn" data-keep="${esc(p)}" data-item="${esc(it.id)}">Keep this one</button></div>`
    : `<span class="lh-path">${esc(p)}</span>`).join('');
  const detail = it.detail ? `<div class="muted">${esc(it.detail)}</div>` : '';
  const fix = !again && it.fix_text ? `<div class="muted lh-fix">${esc(keep ? 'Pick the copy to keep. The others move to the duplicates quarantine, and you can undo it.' : it.fix_text)}</div>` : '';
  // 48f step 3b (19 Dec 2026): a "No genre" song can go back to the nightly genre pass
  const queued = it.kind === 'no_genre' && (it.keys || []).some(k => (waiting || []).includes(k));
  const genre = !again && it.kind === 'no_genre'
    ? (queued ? '<span class="muted">Waiting for tonight\u2019s genre pass</span>' : `<button type="button" class="btn" data-genre="${esc(it.id)}">Try the genre again</button>`)
    : '';
  const redl = again ? '' : redownload(it);
  const btn = again
    ? `<button type="button" class="btn" data-unignore="${esc(it.id)}">Show again</button>`
    : `<button type="button" class="btn" data-ignore="${esc(it.id)}">Ignore</button>`;
  return `<div class="lh-row"><div>${paths}${detail}${fix}</div><div class="lx-btns">${genre}${redl}${btn}</div></div>`;
}

function fixesSection(fixes) {
  if (!fixes || !fixes.length) return '';
  const rows = fixes.map(f => {
    const what = `Kept ${esc(f.kept || '')}; moved ${num(f.moved)} ${plural(f.moved, 'copy', 'copies')}`;
    const paths = (f.paths || []).map(p => `<span class="lh-path muted">${esc(p)}</span>`).join('');
    const btn = f.status === 'done' ? `<button type="button" class="btn" data-undo="${esc(f.run)}">Undo</button>` : '<span class="muted">Undone</span>';
    return `<div class="lh-row"><div><span>${what}</span>${paths}</div>${btn}</div>`;
  }).join('');
  return section({ id: 'lh-fixes', ic: 'refresh-cw', title: 'Recent fixes', sub: 'moved copies wait in the duplicates quarantine', cls: 'full', body: `<div class="lh-list">${rows}</div>` });
}

function kindSection(kind, title, list, count) {
  const rows = list.map(it => row(it, false, WAITING)).join('');
  const cut = count > list.length ? `<p class="muted">Showing ${num(list.length)} of ${num(count)}.</p>` : '';
  return section({ id: 'lh-' + kind, ic: kind === 'broken' ? 'triangle-alert' : kind === 'no_cover' ? 'image' : kind === 'no_genre' ? 'list-checks' : 'layers',
    title, sub: `${num(count)} to look at`, cls: 'full', body: `<div class="lh-list">${rows}</div>${cut}` });
}

export function mount(root) {
  styleOnce();
  let dead = false, timer = null;
  const grid = inner => `<div class="sys-grid lx lh">${inner}</div>`;
  const msg = body => grid(section({ id: 'lh', ic: 'scan-eye', title: 'File check', cls: 'full', body }));
  root.innerHTML = msg('<p class="calm-line">Loading the health report...</p>');

  async function load() {
    clearTimeout(timer);
    let res;
    try { res = await getJSON(`/api/panel/${PID}?fresh=1`); }
    catch (e) { if (!dead) root.innerHTML = msg(`<p class="calm-line">${esc(e.message)}</p>`); return; }
    if (dead) return;
    const d = res.data;
    if (!d) { root.innerHTML = msg(`<p class="calm-line">${esc(res.summary || 'The health report is not available.')}</p>`); return; }
    const at = d.at ? ` Last scan: ${esc(String(d.at).replace('T', ' ').slice(0, 16))}, ${num(d.files)} files.` : '';
    const job = d.running ? `<p class="calm-line">${icon('refresh-cw')}Scanning the library. This page updates by itself.</p>` : '';
    const log = d.log && d.log.length ? `<details class="lx-gap"><summary>Scan log</summary><pre class="logview lx-out">${esc(d.log.join('\n'))}</pre></details>` : '';
    const intro = `<p class="muted">Copies, broken files and songs missing a cover or a genre. Scan now only reads your music.${at} Ignore hides an item until you show it again. For copies, pick the one to keep; the page asks before anything moves.</p>
      ${job}<div class="lx-btns"><button type="button" class="btn pri" data-scan ${d.running ? 'disabled' : ''}>Scan now</button></div>${log}`;
    let head;
    if (!d.scanned) {
      head = section({ id: 'lh', ic: 'scan-eye', title: 'File check', sub: 'no scan yet', cls: 'full', body: intro });
      root.innerHTML = grid(head);
    } else {
      const tiles = d.kinds.map(k => `<div class="kpi"><b>${num(d.counts[k])}</b><span>${esc(d.titles[k])}</span></div>`).join('');
      head = section({ id: 'lh', ic: 'scan-eye', title: 'File check', cls: 'full',
        sub: d.total ? `${num(d.total)} to look at` : 'nothing needs a look', body: intro + `<div class="kpis lx-gap">${tiles}</div>` });
      WAITING = d.genre_waiting || [];
      REDL = d.redownload || {};
      const lists = d.kinds.filter(k => d.counts[k]).map(k =>
        kindSection(k, d.titles[k], d.items.filter(it => it.kind === k), d.counts[k])).join('');
      const ign = d.ignored ? section({ id: 'lh-ignored', ic: 'x', title: 'Ignored', sub: `${num(d.ignored)} ${plural(d.ignored, 'item', 'items')}`, cls: 'full',
        body: `<details><summary>Show the ignored items</summary><div class="lh-list">${d.ignored_items.map(it => row(it, true)).join('')}</div></details>` }) : '';
      root.innerHTML = grid(head + lists + fixesSection(d.fixes) + ign);
    }
    wire();
    if (d.running || Object.values(d.redownload || {}).some(r => r.status === 'fetching')) timer = setTimeout(load, POLL_MS);
  }

  async function send(action, body) {
    try { return await post(`/api/action/${PID}/${action}`, body); }
    catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        const [title, confirmLabel] = ASK[action] || ['Go ahead?', 'Go ahead'];
        if (!(await confirmDialog({ title, message: e.data.needs_confirm, confirmLabel }))) return null;
        return post(`/api/action/${PID}/${action}`, Object.assign({}, body, { confirmed: true }));
      }
      throw e;
    }
  }

  async function run(btn, action, body) {
    btn.disabled = true;
    try { const r = await send(action, body); if (r) toast(r.message || 'Done'); }
    catch (e) { toast(e.message || String(e)); }
    finally { if (!dead) load(); }
  }

  function wire() {
    const scan = root.querySelector('[data-scan]');
    if (scan) scan.addEventListener('click', () => run(scan, 'scan', {}));
    root.querySelectorAll('[data-ignore]').forEach(b => b.addEventListener('click', () => run(b, 'ignore', { id: b.dataset.ignore })));
    root.querySelectorAll('[data-unignore]').forEach(b => b.addEventListener('click', () => run(b, 'unignore', { id: b.dataset.unignore })));
    root.querySelectorAll('[data-redl]').forEach(b => b.addEventListener('click', () => run(b, 'redownload', { id: b.dataset.redl })));
    root.querySelectorAll('[data-genre]').forEach(b => b.addEventListener('click', () => run(b, 'genre', { id: b.dataset.genre })));
    root.querySelectorAll('[data-keep]').forEach(b => b.addEventListener('click', () => run(b, 'keep', { id: b.dataset.item, keep: b.dataset.keep })));
    root.querySelectorAll('[data-undo]').forEach(b => b.addEventListener('click', () => run(b, 'undo', { run: b.dataset.undo })));
  }

  load();
  return () => { dead = true; clearTimeout(timer); };
}
