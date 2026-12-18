// libraryhealth.js - Library > Health (#/library/health), 18 Dec 2026 (roadmap item 48f step 2).
// Data and actions: panels\library_health.py, which reads digest\library-health.json (sonomill/ops/library_health.py).
// Shows copies of the same audio, the same song in two files, broken files, songs with no cover and songs with no
// genre. Scan now runs the read-only scan in the background. Ignore hides an item; Show again brings it back. Nothing
// on this page changes a song: the fixes come in step 3, and each will ask first.
import { esc } from '../util.js';
import { icon } from '../ui/icon.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { section, num, plural } from '../ui/sections.js';

const PID = 'library_health';
const POLL_MS = 4000;
const CSS = `
.lh-list { display: grid; gap: 0; }
.lh-row { display: flex; gap: var(--s3); align-items: flex-start; justify-content: space-between; padding: var(--s2) 0; border-bottom: 1px solid var(--line); }
.lh-row:last-child { border-bottom: 0; }
.lh-row > div { min-width: 0; }
.lh-path { overflow-wrap: anywhere; display: block; }
.lh-fix { margin-top: 2px; }
.lh-row .btn { flex: none; }
@media (max-width: 767px) { .lh-row { flex-direction: column; } .lh-row .btn { min-height: 44px; } .lh .lx-btns .btn { min-height: 44px; flex: 1; } }
`;
function styleOnce() {
  if (document.getElementById('lh-css')) return;
  const s = document.createElement('style'); s.id = 'lh-css'; s.textContent = CSS; document.head.appendChild(s);
}

function row(it, again) {
  const paths = (it.paths || []).map(p => `<span class="lh-path">${esc(p)}</span>`).join('');
  const detail = it.detail ? `<div class="muted">${esc(it.detail)}</div>` : '';
  const fix = !again && it.fix_text ? `<div class="muted lh-fix">${esc(it.fix_text)}</div>` : '';
  const btn = again
    ? `<button type="button" class="btn" data-unignore="${esc(it.id)}">Show again</button>`
    : `<button type="button" class="btn" data-ignore="${esc(it.id)}">Ignore</button>`;
  return `<div class="lh-row"><div>${paths}${detail}${fix}</div>${btn}</div>`;
}

function kindSection(kind, title, list, count) {
  const rows = list.map(it => row(it, false)).join('');
  const cut = count > list.length ? `<p class="muted">Showing ${num(list.length)} of ${num(count)}.</p>` : '';
  return section({ id: 'lh-' + kind, ic: kind === 'broken' ? 'triangle-alert' : kind === 'no_cover' ? 'image' : kind === 'no_genre' ? 'list-checks' : 'layers',
    title, sub: `${num(count)} to look at`, cls: 'full', body: `<div class="lh-list">${rows}</div>${cut}` });
}

export function mount(root) {
  styleOnce();
  let dead = false, timer = null;
  const grid = inner => `<div class="sys-grid lx lh">${inner}</div>`;
  const msg = body => grid(section({ id: 'lh', ic: 'scan-eye', title: 'Library health', cls: 'full', body }));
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
    const intro = `<p class="muted">Copies, broken files and songs missing a cover or a genre. Scan now only reads your music.${at} Ignore hides an item until you show it again. Fixes come later, and each one will ask first.</p>
      ${job}<div class="lx-btns"><button type="button" class="btn pri" data-scan ${d.running ? 'disabled' : ''}>Scan now</button></div>${log}`;
    let head;
    if (!d.scanned) {
      head = section({ id: 'lh', ic: 'scan-eye', title: 'Library health', sub: 'no scan yet', cls: 'full', body: intro });
      root.innerHTML = grid(head);
    } else {
      const tiles = d.kinds.map(k => `<div class="kpi"><b>${num(d.counts[k])}</b><span>${esc(d.titles[k])}</span></div>`).join('');
      head = section({ id: 'lh', ic: 'scan-eye', title: 'Library health', cls: 'full',
        sub: d.total ? `${num(d.total)} to look at` : 'nothing needs a look', body: intro + `<div class="kpis lx-gap">${tiles}</div>` });
      const lists = d.kinds.filter(k => d.counts[k]).map(k =>
        kindSection(k, d.titles[k], d.items.filter(it => it.kind === k), d.counts[k])).join('');
      const ign = d.ignored ? section({ id: 'lh-ignored', ic: 'x', title: 'Ignored', sub: `${num(d.ignored)} ${plural(d.ignored, 'item', 'items')}`, cls: 'full',
        body: `<details><summary>Show the ignored items</summary><div class="lh-list">${d.ignored_items.map(it => row(it, true)).join('')}</div></details>` }) : '';
      root.innerHTML = grid(head + lists + ign);
    }
    wire();
    if (d.running) timer = setTimeout(load, POLL_MS);
  }

  async function run(btn, action, body) {
    btn.disabled = true;
    try { const r = await post(`/api/action/${PID}/${action}`, body); toast((r && r.message) || 'Done'); }
    catch (e) { toast(e.message || String(e)); }
    finally { if (!dead) load(); }
  }

  function wire() {
    const scan = root.querySelector('[data-scan]');
    if (scan) scan.addEventListener('click', () => run(scan, 'scan', {}));
    root.querySelectorAll('[data-ignore]').forEach(b => b.addEventListener('click', () => run(b, 'ignore', { id: b.dataset.ignore })));
    root.querySelectorAll('[data-unignore]').forEach(b => b.addEventListener('click', () => run(b, 'unignore', { id: b.dataset.unignore })));
  }

  load();
  return () => { dead = true; clearTimeout(timer); };
}
