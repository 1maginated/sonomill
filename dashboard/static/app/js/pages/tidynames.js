// tidynames.js - Library > Tidy names (#/library/names), 18 Dec 2026 (roadmap item 48g step 3).
// Data and actions: panels\tidy_names.py. Renames the songs the owner brought with them from their tags: a preview first
// (read only), then "Rename N songs" (asks first, needs the "Write tags into songs Sonomill didn't add" switch), and "Undo last rename".
// Every song keeps its key, so plays, tags and mixes stay; no tag is written.
import { esc } from '../util.js';
import { icon } from '../ui/icon.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, num, plural } from '../ui/sections.js';

const PID = 'tidy_names';
const POLL_MS = 3000;
const LABEL = { move: 'Moves', no_tags: 'Stays: no title or artist', clash: 'Stays: same path as another song', too_long: 'Stays: path too long for Windows' };
const CSS = `
.tn-list { display: grid; gap: 0; }
.tn-row { padding: var(--s2) 0; border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
.tn-row:last-child { border-bottom: 0; }
.tn-to { display: flex; gap: var(--s1); align-items: baseline; }
.tn-form .inp { min-width: min(28em, 100%); }
@media (max-width: 767px) { .tn-form .inp { width: 100%; min-width: 0; } .tn .lx-btns .btn { min-height: 44px; flex: 1; } }
`;
function styleOnce() {
  if (document.getElementById('tn-css')) return;
  const s = document.createElement('style'); s.id = 'tn-css'; s.textContent = CSS; document.head.appendChild(s);
}

async function write(action, body) {
  try { return await post(`/api/action/${PID}/${action}`, body); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      if (!(await confirmDialog({ title: 'Please confirm', message: e.data.needs_confirm, confirmLabel: 'Yes, go ahead' }))) return null;
      return post(`/api/action/${PID}/${action}`, Object.assign({}, body, { confirmed: true }));
    }
    throw e;
  }
}

const when = t => (t ? new Date(t * 1000).toLocaleString() : '');

function rows(p) {
  const list = p.rows.map(r => `<div class="tn-row"><div class="muted">${esc(LABEL[r.status] || r.status)}${r.detail ? ': ' + esc(r.detail) : ''}</div>
    <div>${esc(r.from)}</div>${r.to && r.status === 'move' ? `<div class="tn-to">${icon('arrow-right')}<span>${esc(r.to)}</span></div>` : ''}</div>`).join('');
  const more = p.more ? `<p class="muted">${num(p.more)} more in rename-preview.json.</p>` : '';
  return list ? `<div class="tn-list">${list}</div>${more}` : '<p class="calm-line">Every song is already where the layout puts it.</p>';
}

export function mount(root) {
  styleOnce();
  let dead = false, timer = null, draft = null;
  const grid = inner => `<div class="sys-grid lx tn">${inner}</div>`;
  const msg = body => grid(section({ id: 'tn', ic: 'folder', title: 'Tidy names', cls: 'full', body }));
  root.innerHTML = msg('<p class="calm-line">Loading...</p>');

  async function load() {
    clearTimeout(timer);
    let res;
    try { res = await getJSON(`/api/panel/${PID}?fresh=1`); }
    catch (e) { if (!dead) root.innerHTML = msg(`<p class="calm-line">${esc(e.message)}</p>`); return; }
    if (dead) return;
    const d = res.data;
    if (!d) { root.innerHTML = msg(`<p class="calm-line">${esc(res.summary || 'Tidy names is not available.')}</p>`); return; }
    const p = d.preview;
    const tpl = draft != null ? draft : (p && p.template) || d.default_template;
    const moves = p ? p.counts.move : 0;
    const job = d.running ? `<p class="calm-line">${icon('refresh-cw')}${esc(d.job)}. This page updates by itself.</p>` : '';
    const off = d.switch ? '' : `<p class="calm-line">${icon('lock')}Renaming is off while "Write tags into songs Sonomill didn\'t add" is off on <a href="#/library">Library > Overview</a>. The preview still works.</p>`;
    const log = d.log && d.log.length ? `<details class="lx-gap"><summary>Last run</summary><pre class="logview lx-out">${esc(d.log.join('\n'))}</pre></details>` : '';
    const fields = d.fields.map(f => `{${f}}`).join(' ');
    const intro = `<p class="muted">Sorts the songs you brought with you into folders and file names from their tags. Sonomill's own downloads never move. Each song keeps its plays, tags and mixes, nothing is written into the files, and Undo puts every name back.</p>${off}${job}
      <div class="tn-form lx-nums lx-gap"><label class="lx-num" for="tn-tpl"><span><b>Layout</b><small>Folders split by /. You can use ${esc(fields)}.</small></span>
      <input class="inp plain" id="tn-tpl" autocomplete="off" spellcheck="false" maxlength="200" value="${esc(tpl)}"></label></div>
      <div class="lx-btns"><button type="button" class="btn" data-preview ${d.running ? 'disabled' : ''}>Make preview</button>
      <button type="button" class="btn pri" data-rename ${d.running || !d.switch || !moves || (p && p.stale) ? 'disabled' : ''}>Rename ${num(moves)} ${plural(moves, 'song', 'songs')}</button>
      ${d.last && d.last.status !== 'undone' ? `<button type="button" class="btn" data-undo ${d.running ? 'disabled' : ''}>Undo last rename</button>` : ''}</div>${log}`;
    let body = section({ id: 'tn', ic: 'folder', title: 'Tidy names', sub: p ? `preview from ${esc(when(p.at))}` : 'no preview yet', cls: 'full', body: intro });
    if (p) {
      const c = p.counts;
      const stale = p.stale ? `<p class="calm-line">${icon('clock')}This preview is more than a day old. Make a fresh one before renaming.</p>` : '';
      const tiles = `<div class="kpis"><div class="kpi"><b>${num(c.move)}</b><span>would move</span></div><div class="kpi"><b>${num(c.same)}</b><span>already in place</span></div>
        <div class="kpi"><b>${num(c.no_tags + c.clash + c.too_long)}</b><span>stay where they are</span></div></div>`;
      body += section({ id: 'tn-prev', ic: 'list-checks', title: 'Preview', sub: esc(p.template), cls: 'full', body: stale + tiles + rows(p) });
    }
    if (d.last) {
      const l = d.last;
      const text = l.status === 'undone' ? `Undone: ${num(l.undone)} ${plural(l.undone, 'song', 'songs')} back where they were.`
        : l.status === 'running' ? 'This rename stopped before it finished. Undo puts back what moved.'
        : `${num(l.moved)} ${plural(l.moved, 'song', 'songs')} renamed.`;
      body += section({ id: 'tn-last', ic: 'clock', title: 'Last rename', sub: esc(when(l.at)), cls: 'full', body: `<p>${esc(text)}</p>` });
    }
    root.innerHTML = grid(body);
    wire();
    if (d.running) timer = setTimeout(load, POLL_MS);
  }

  async function run(btn, action, body) {
    btn.disabled = true;
    try { const r = await write(action, body); if (r) toast(r.message || 'Done'); }
    catch (e) { toast(e.message || String(e)); }
    finally { if (!dead) load(); }
  }

  function wire() {
    const tpl = root.querySelector('#tn-tpl');
    if (tpl) tpl.addEventListener('input', () => { draft = tpl.value; });
    const pv = root.querySelector('[data-preview]');
    if (pv) pv.addEventListener('click', () => run(pv, 'preview', { template: tpl ? tpl.value : '' }));
    const rn = root.querySelector('[data-rename]');
    if (rn) rn.addEventListener('click', () => run(rn, 'rename', {}));
    const un = root.querySelector('[data-undo]');
    if (un) un.addEventListener('click', () => run(un, 'undo', {}));
  }

  load();
  return () => { dead = true; clearTimeout(timer); };
}
