// libraryhealth.js - Library > Health (#/library/health), 18 Dec 2026 (roadmap item 48f step 2).
// Data and actions: panels\library_health.py, which reads digest\library-health.json (sonomill/ops/library_health.py).
// Shows copies of the same audio, the same song in two files, broken files, songs with no cover and songs with no
// genre. Scan now runs the read-only scan in the background. Ignore hides an item; Show again brings it back.
// Step 3 (18 Dec): on copies of the same audio, Keep this one moves the other copies out of the library to the
// duplicates quarantine after asking, and Recent fixes has an Undo for each (sonomill/ops/health_fix.py).
// Step 3b (19-20 Dec): Try the genre again on a No genre song, and Download again on a broken YouTube song (the repair
// pass swaps in a fresh copy only once it plays; panel data redownload has each asked song's state).
// Step 3b part 3 (20 Dec): Find a cover on a No cover song looks it up on MusicBrainz and the Cover Art Archive (reads
// only); the picture found shows in the row, Use this cover asks and writes it into the file, and Recent covers has Undo.
// Roadmap 55 step 2 (22 Dec): Use the better copy, on the same song in two files when one is clearly better, asks and puts
// it in the other one's place with its history (sonomill/ops/better_copy.py); Recent fixes has its Undo.
import { esc, stamp } from '../util.js';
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
  better: ['Use the better copy?', 'Use it'],
  genre: ['Try the genre again?', 'Try again tonight'],
  redownload: ['Download a fresh copy?', 'Download again'],
  use_cover: ['Use this cover?', 'Use this cover'],
  undo_cover: ['Take the cover out?', 'Take it out'],
  use_covers: ['Use the covers found?', 'Add the covers'],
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
.lh-all { display: flex; flex-wrap: wrap; gap: var(--s2) var(--s3); align-items: center; padding-bottom: var(--s3); border-bottom: 1px solid var(--line); }
.lh-all p { margin: 0; flex: 1 1 240px; min-width: 0; }
.lh-cover { display: flex; gap: var(--s2); align-items: center; margin-top: var(--s1); }
.lh-cover img { width: 64px; height: 64px; object-fit: cover; border-radius: var(--r-tile); border: 1px solid var(--line); flex: none; }
@media (max-width: 767px) { .lh-row { flex-direction: column; } .lh-row .btn { min-height: 44px; } .lh-copy { flex-direction: column; align-items: stretch; } .lh .lx-btns .btn { min-height: 44px; flex: 1; } }
`;
function styleOnce() {
  if (document.getElementById('lh-css')) return;
  const s = document.createElement('style'); s.id = 'lh-css'; s.textContent = CSS; document.head.appendChild(s);
}

let WAITING = [];   // song keys on the genre pass's try-again list (panel data genre_waiting)
let REDL = {};      // {key: {status: waiting | trying | fetching | gave_up | done, tries, note}} (panel data redownload)
let BETTER = {};    // {item id: {status: swapping | error, why}} (panel data better)
let COVERS = {};    // {key: {status: looking | found | none | error | used, why, release_title, px, preview}} (panel data covers)

// 48f step 3b part 3 (20 Dec 2026): Find a cover, then Use this cover, on a song with no picture
function coverFind(it) {
  if (it.kind !== 'no_cover') return { btns: '', note: '' };
  const st = COVERS[(it.keys || [])[0]];
  const find = label => `<button type="button" class="btn" data-findcover="${esc(it.id)}">${label}</button>`;
  if (!st) return { btns: find('Find a cover'), note: '' };
  if (st.status === 'looking') return { btns: '', note: `<div class="muted lh-fix">${icon('refresh-cw')}Looking it up...</div>` };
  if (st.status === 'found') {
    const from = st.release_title ? `From ${esc(st.release_title)}` : 'Found on the Cover Art Archive';
    const pic = st.preview || (COVERS[st.preview_of] || {}).preview;      // songs of one album share a picture
    const img = pic ? `<img src="${esc(pic)}" alt="The cover found for this song">` : '';
    return { btns: `<button type="button" class="btn pri" data-usecover="${esc(it.id)}">Use this cover</button>`,
      note: `<div class="lh-cover">${img}<span class="muted">${from}${st.px ? `, ${num(st.px)} px` : ''}</span></div>` };
  }
  if (st.status === 'used') return { btns: '', note: '<div class="muted lh-fix">Cover added. Scan again to update the list.</div>' };
  return { btns: find('Look again'), note: st.why ? `<div class="muted lh-fix">${esc(st.why)}</div>` : '' };
}

// roadmap 55 step 2 (22 Dec 2026): Use the better copy, on the same song in two files when one is clearly better
function betterCopy(it) {
  if (it.kind !== 'same_song' || !it.better) return { btns: '', note: '' };
  const st = BETTER[it.id] || {};
  if (st.status === 'swapping') return { btns: '', note: `<div class="muted lh-fix">${icon('refresh-cw')}Making the new copy...</div>` };
  return { btns: `<button type="button" class="btn" data-better="${esc(it.id)}">Use the better copy</button>`,
    note: st.why ? `<div class="muted lh-fix">${esc(st.why)}</div>` : '' };
}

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
    : `<span class="lh-path">${esc(p)}${it.quality && it.quality[p] ? ` <span class="muted">${esc(it.quality[p])}</span>` : ''}</span>`).join('');
  const detail = it.detail ? `<div class="muted">${esc(it.detail)}</div>` : '';
  const fix = !again && it.fix_text ? `<div class="muted lh-fix">${esc(keep ? 'Pick the copy to keep. The others move to the duplicates quarantine, and you can undo it.' : it.fix_text)}</div>` : '';
  // 48f step 3b (19 Dec 2026): a "No genre" song can go back to the nightly genre pass
  const queued = it.kind === 'no_genre' && (it.keys || []).some(k => (waiting || []).includes(k));
  const genre = !again && it.kind === 'no_genre'
    ? (queued ? '<span class="muted">Waiting for tonight\u2019s genre pass</span>' : `<button type="button" class="btn" data-genre="${esc(it.id)}">Try the genre again</button>`)
    : '';
  const redl = again ? '' : redownload(it);
  const cov = again ? { btns: '', note: '' } : coverFind(it);
  const bet = again ? { btns: '', note: '' } : betterCopy(it);
  const btn = again
    ? `<button type="button" class="btn" data-unignore="${esc(it.id)}">Show again</button>`
    : `<button type="button" class="btn" data-ignore="${esc(it.id)}">Ignore</button>`;
  return `<div class="lh-row"><div>${paths}${detail}${fix}${cov.note}${bet.note}</div><div class="lx-btns">${bet.btns}${genre}${redl}${cov.btns}${btn}</div></div>`;
}

// roadmap 48h (22 Dec 2026): the whole No cover list at once, for a library brought along with its art missing
function coverBatch(b) {
  if (!b || b.songs < 2) return '';
  if (b.running) {
    const what = { look: `Looking up covers: ${num(b.done)} of ${num(b.total)}, ${num(b.got)} found`, use: `Adding covers: ${num(b.done)} of ${num(b.total)}`, undo: 'Taking the covers out' }[b.what];
    const stop = b.what === 'look' ? `<div class="lx-btns"><button type="button" class="btn" data-stopcovers ${b.stopping ? 'disabled' : ''}>${b.stopping ? 'Stopping' : 'Stop'}</button></div>` : '';
    return `<div class="lh-all"><p role="status">${icon('refresh-cw')}${what}</p>${stop}</div>`;
  }
  const text = b.note || (b.found ? `${num(b.found)} ${plural(b.found, 'cover', 'covers')} found. Look through them, press Ignore on a wrong one, then add them.${b.more_found ? ` ${num(b.more_found)} more show after these.` : ''}`
    : 'Look up every song here on MusicBrainz and the Cover Art Archive. Songs of one album share its cover.');
  const find = b.todo ? `<button type="button" class="btn${b.found ? '' : ' pri'}" data-findcovers>Find covers for ${num(b.todo)} ${plural(b.todo, 'song', 'songs')}</button>` : '';
  const use = b.found ? `<button type="button" class="btn pri" data-usecovers>Use the ${num(b.found)} ${plural(b.found, 'cover', 'covers')} found</button>` : '';
  return find || use ? `<div class="lh-all"><p class="muted">${esc(text)}</p><div class="lx-btns">${use}${find}</div></div>` : `<div class="lh-all"><p class="muted">${esc(text)}</p></div>`;
}

function fixesSection(fixes) {
  if (!fixes || !fixes.length) return '';
  const rows = fixes.map(f => {
    const what = f.kind === 'better' ? `Better copy used${f.label ? ` (${esc(f.label)})` : ''}, from ${esc(f.kept || '')}` : `Kept ${esc(f.kept || '')}; moved ${num(f.moved)} ${plural(f.moved, 'copy', 'copies')}`;
    const paths = (f.paths || []).map(p => `<span class="lh-path muted">${esc(p)}</span>`).join('');
    const btn = f.status === 'done' ? `<button type="button" class="btn" data-undo="${esc(f.run)}">Undo</button>` : '<span class="muted">Undone</span>';
    return `<div class="lh-row"><div><span>${what}</span>${paths}</div>${btn}</div>`;
  }).join('');
  return section({ id: 'lh-fixes', ic: 'refresh-cw', title: 'Recent fixes', sub: 'the old files wait in the duplicates quarantine', cls: 'full', body: `<div class="lh-list">${rows}</div>` });
}

function coverFixesSection(list) {
  if (!list || !list.length) return '';
  const rows = list.map(f => {
    const what = f.songs ? `Covers added to ${num(f.songs)} ${plural(f.songs, 'song', 'songs')} at once` : `Cover added${f.release_title ? ` from ${esc(f.release_title)}` : ''}`;
    const btn = f.undone ? '<span class="muted">Taken out</span>' : `<button type="button" class="btn" data-undocover="${esc(f.run)}">Undo</button>`;
    return `<div class="lh-row"><div><span>${what}</span><span class="lh-path muted">${esc(f.rel || '')}${f.songs > 1 ? ` and ${num(f.songs - 1)} more` : ''}</span></div>${btn}</div>`;
  }).join('');
  return section({ id: 'lh-covers', ic: 'image', title: 'Recent covers', sub: 'pictures put into songs from this page', cls: 'full', body: `<div class="lh-list">${rows}</div>` });
}

function kindSection(kind, title, list, count, top = '') {
  const rows = list.map(it => row(it, false, WAITING)).join('');
  const cut = count > list.length ? `<p class="muted">Showing ${num(list.length)} of ${num(count)}.</p>` : '';
  return section({ id: 'lh-' + kind, ic: kind === 'broken' ? 'triangle-alert' : kind === 'no_cover' ? 'image' : kind === 'no_genre' ? 'list-checks' : 'layers',
    title, sub: `${num(count)} to look at`, cls: 'full', body: `${top}<div class="lh-list">${rows}</div>${cut}` });
}

export function mount(root) {
  styleOnce();
  let dead = false, timer = null, before = '';
  // while a scan runs the page asks every few seconds: what was unfolded stays unfolded, a button keeps its focus, the same answer isn't drawn
  const details = () => Array.from(root.querySelectorAll('details'));
  const nameOf = el => el.querySelector('summary').textContent;
  const held = () => { const a = document.activeElement; if (!root.contains(a) || !a.dataset) return ''; const k = Object.entries(a.dataset); return k.length ? k.map(([n, v]) => `[data-${n.replace(/[A-Z]/g, c => '-' + c.toLowerCase())}="${window.CSS.escape(v)}"]`).join('') : ''; };
  const grid = inner => `<div class="sys-grid lx lh">${inner}</div>`;
  const msg = body => grid(section({ id: 'lh', ic: 'scan-eye', title: 'File check', cls: 'full', body }));
  root.innerHTML = msg('<p class="calm-line">Loading the health report...</p>');

  async function load() {
    clearTimeout(timer);
    let res;
    try { res = await getJSON(`/api/panel/${PID}?fresh=1`); }
    catch (e) {
      if (dead) return;
      if (polled) timer = setTimeout(load, POLL_MS);            // one look that failed: the page stays
      else root.innerHTML = msg(`<p class="calm-line">${esc(e.message)}</p>`);
      return;
    }
    if (dead) return;
    const d = res.data;
    if (!d) { root.innerHTML = msg(`<p class="calm-line">${esc(res.summary || 'The health report is not available.')}</p>`); return; }
    const again = polled, same = JSON.stringify(d), open = new Set(details().filter(x => x.open).map(nameOf)), focus = held();
    polled = false;
    if (again && same === before) { next(d); return; }
    before = same;
    const at = stamp(d.at) ? ` Last scan: ${esc(stamp(d.at))}, ${num(d.files)} files.` : '';
    const job = d.running ? `<p class="calm-line">${icon('refresh-cw')}Scanning the library. This page updates by itself.</p>` : '';
    const log = d.log && d.log.length ? `<details class="lx-gap"><summary>Scan log</summary><pre class="logview lx-out">${esc(d.log.join('\n'))}</pre></details>` : '';
    const intro = `<p class="muted">Copies, broken files and songs missing a cover or a genre. Scan now only reads your music.${at} Ignore hides an item until you show it again. For copies, pick the one to keep; the page asks before anything moves.</p>
      ${job}<div class="lx-btns"><button type="button" class="btn pri" data-scan ${d.running ? 'disabled' : ''}>Scan now</button><button type="button" class="btn" data-to-better>Better copies by themselves</button></div>${log}`;
    // 22 Dec 2026 (live test of beta 43): the last scan can be older than what this page can offer
    const old = d.scanned && d.old_scan && !d.running
      ? `<p class="calm-line lx-gap">${icon('info')}The last scan is from an older Sonomill. Press Scan now, and this page can also offer the better copy of a song you have twice.</p>` : '';
    let head;
    if (!d.scanned) {
      head = section({ id: 'lh', ic: 'scan-eye', title: 'File check', sub: 'no scan yet', cls: 'full', body: intro });
      root.innerHTML = grid(head);
    } else {
      const tiles = d.kinds.map(k => `<div class="kpi"><b>${num(d.counts[k])}</b><span>${esc(d.titles[k])}</span></div>`).join('');
      head = section({ id: 'lh', ic: 'scan-eye', title: 'File check', cls: 'full',
        sub: d.total ? `${num(d.total)} to look at` : 'nothing needs a look', body: old + intro + `<div class="kpis lx-gap">${tiles}</div>` });
      WAITING = d.genre_waiting || [];
      REDL = d.redownload || {};
      COVERS = d.covers || {};
      BETTER = d.better || {};
      const lists = d.kinds.filter(k => d.counts[k]).map(k =>
        kindSection(k, d.titles[k], d.items.filter(it => it.kind === k), d.counts[k], k === 'no_cover' ? coverBatch(d.cover_batch) : '')).join('');
      const ign = d.ignored ? section({ id: 'lh-ignored', ic: 'x', title: 'Ignored', sub: `${num(d.ignored)} ${plural(d.ignored, 'item', 'items')}`, cls: 'full',
        body: `<details><summary>Show the ignored items</summary><div class="lh-list">${d.ignored_items.map(it => row(it, true)).join('')}</div></details>` }) : '';
      root.innerHTML = grid(head + lists + fixesSection(d.fixes) + coverFixesSection(d.cover_fixes) + ign);
    }
    wire();
    details().forEach(x => { if (open.has(nameOf(x))) x.open = true; });
    if (focus && root.querySelector(focus)) root.querySelector(focus).focus({ preventScroll: true });
    next(d);
  }

  let polled = false;
  function next(d) {
    if (d.running || Object.values(d.redownload || {}).some(r => r.status === 'fetching')
      || Object.values(d.covers || {}).some(r => r.status === 'looking')
      || (d.cover_batch && d.cover_batch.running)
      || Object.values(d.better || {}).some(r => r.status === 'swapping')) timer = setTimeout(() => { polled = true; load(); }, POLL_MS);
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
    const to = root.querySelector('[data-to-better]');      // its card is under the lists, which can be long (roadmap 55 step 3)
    if (to) to.addEventListener('click', () => { const c = document.getElementById('sx-bc'); if (c) { c.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); c.querySelector('#bc-on')?.focus({ preventScroll: true }); } });
    root.querySelectorAll('[data-ignore]').forEach(b => b.addEventListener('click', () => run(b, 'ignore', { id: b.dataset.ignore })));
    root.querySelectorAll('[data-unignore]').forEach(b => b.addEventListener('click', () => run(b, 'unignore', { id: b.dataset.unignore })));
    root.querySelectorAll('[data-redl]').forEach(b => b.addEventListener('click', () => run(b, 'redownload', { id: b.dataset.redl })));
    root.querySelectorAll('[data-genre]').forEach(b => b.addEventListener('click', () => run(b, 'genre', { id: b.dataset.genre })));
    root.querySelectorAll('[data-keep]').forEach(b => b.addEventListener('click', () => run(b, 'keep', { id: b.dataset.item, keep: b.dataset.keep })));
    root.querySelectorAll('[data-better]').forEach(b => b.addEventListener('click', () => run(b, 'better', { id: b.dataset.better })));
    root.querySelectorAll('[data-findcover]').forEach(b => b.addEventListener('click', () => run(b, 'find_cover', { id: b.dataset.findcover })));
    root.querySelectorAll('[data-usecover]').forEach(b => b.addEventListener('click', () => run(b, 'use_cover', { id: b.dataset.usecover })));
    [['findcovers', 'find_covers'], ['usecovers', 'use_covers'], ['stopcovers', 'stop_covers']].forEach(([d, a]) => {
      const b = root.querySelector(`[data-${d}]`);
      if (b) b.addEventListener('click', () => run(b, a, {}));
    });
    root.querySelectorAll('[data-undocover]').forEach(b => b.addEventListener('click', () => run(b, 'undo_cover', { run: b.dataset.undocover })));
    root.querySelectorAll('[data-undo]').forEach(b => b.addEventListener('click', () => run(b, 'undo', { run: b.dataset.undo })));
  }

  load();
  return () => { dead = true; clearTimeout(timer); };
}
