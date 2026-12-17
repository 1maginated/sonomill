// collections.js - Listeners > Collections (#/listeners/collections), 17 Dec 2026 (roadmap item 48d step 1).
// Data and actions: panels\collections.py, which runs shared_collections.py. Share a music folder with chosen listeners:
// each collection is one Navidrome library that only the people switched on see, next to their own; their mixes keep to
// their own music. Every change asks first (the server answers 409 with a sentence, then the same call goes with confirmed).
import { esc } from '../util.js';
import { icon } from '../ui/icon.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, num } from '../ui/sections.js';

const PID = 'collections';
const CSS = `
.sc-people { display: grid; gap: var(--s2); }
.sc-people .switchrow { padding: var(--s2) 0; border-bottom: 1px solid var(--line); }
.sc-people .switchrow:last-child { border-bottom: 0; }
.sc-path { overflow-wrap: anywhere; }
.sc-form .lx-num { justify-content: space-between; }
.sc-form .inp { min-width: min(22em, 100%); }
@media (max-width: 767px) { .sc-form .inp { width: 100%; min-width: 0; } .sc .lx-btns .btn { min-height: 44px; flex: 1; } }
`;
function styleOnce() {
  if (document.getElementById('sc-css')) return;
  const s = document.createElement('style'); s.id = 'sc-css'; s.textContent = CSS; document.head.appendChild(s);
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

const toggle = (label, attrs, on) => `<div class="toggle" role="group" aria-label="${esc(label)}"><button type="button" ${attrs} data-on="1" aria-pressed="${!!on}">On</button><button type="button" ${attrs} data-on="0" aria-pressed="${!on}">Off</button></div>`;
const who = p => (p.owner ? 'You' : p.display) + (p.enabled ? '' : ' (paused)');

function card(col, d) {
  const rows = d.people.map(p => `<div class="switchrow"><div><b>${esc(who(p))}</b></div>${toggle(`${col.name} for ${who(p)}`, `data-member="${esc(col.id)}" data-uid="${esc(p.uid)}"`, col.listeners.includes(p.uid))}</div>`).join('');
  const warn = col.source_ok ? '' : `<p class="calm-line">${icon('triangle-alert')}The folder ${esc(col.source)} can't be found. The songs already linked stay until it's back.</p>`;
  const body = `${warn}<div class="kpis"><div class="kpi"><b>${num(col.songs)}</b><span>songs shared</span><i class="sc-path">${esc(col.source)}</i></div>
      <div class="kpi"><b>${col.listeners.length}</b><span>${col.listeners.length === 1 ? 'person has it' : 'people have it'}</span><i>their mixes keep to their own music</i></div></div>
    <h4 class="lx-h">Who gets it</h4><div class="sc-people">${rows}</div>
    <div class="switchrow lx-gap"><div><b>New listeners get it</b><div class="muted">On: everyone you add from now on starts with it. People already here keep their own switch.</div></div>${toggle('New listeners get it', `data-newl="${esc(col.id)}"`, col.new_listeners)}</div>
    <div class="lx-btns"><button type="button" class="btn" data-update="${esc(col.id)}" ${d.running ? 'disabled' : ''}>Update from folder</button><button type="button" class="btn" data-remove="${esc(col.id)}" ${d.running ? 'disabled' : ''}>Stop sharing</button></div>`;
  return section({ id: 'sc-' + col.id, ic: 'folder-open', title: col.name, sub: col.listeners.length ? `shared with ${col.listeners.length}` : 'shared with nobody yet', cls: 'full', body });
}

function addForm(d) {
  const people = d.people.map(p => `<label class="lx-feat"><input type="checkbox" data-pick="${esc(p.uid)}"><span><b>${esc(who(p))}</b></span></label>`).join('');
  const body = `<p class="muted">Pick a folder of music you already have. Sonomill links its songs into Navidrome's listeners folder, so your folder is never changed, and only the people you tick see them.</p>
    <div class="sc-form lx-nums lx-gap">
      <label class="lx-num" for="sc-name"><span><b>Name</b><small>What listeners see as the library name.</small></span><input class="inp plain" id="sc-name" autocomplete="off" maxlength="60" placeholder="Old country"></label>
      <label class="lx-num" for="sc-src"><span><b>Folder</b><small>The full path on this computer.</small></span><input class="inp plain" id="sc-src" autocomplete="off" spellcheck="false" placeholder="E:\\Music\\Old country"></label></div>
    <h4 class="lx-h">Who gets it</h4><div class="lx-feats">${people}</div>
    <label class="lx-feat lx-gap"><input type="checkbox" id="sc-newl"><span><b>New listeners get it</b><small>Everyone you add from now on starts with it.</small></span></label>
    <div class="lx-btns"><button type="button" class="btn pri" data-add ${d.running ? 'disabled' : ''}>Add collection</button></div>`;
  return section({ id: 'sc-add', ic: 'plus', title: 'Add a collection', sub: 'asks before it changes anything', cls: 'full', body });
}

export function mount(root) {
  styleOnce();
  let dead = false;
  const grid = inner => `<div class="sys-grid lx sc">${inner}</div>`;
  const msg = body => grid(section({ id: 'sc', ic: 'folder-open', title: 'Shared collections', cls: 'full', body }));
  root.innerHTML = msg('<p class="calm-line">Loading collections...</p>');

  async function load() {
    let res;
    try { res = await getJSON(`/api/panel/${PID}?fresh=1`); }
    catch (e) { if (!dead) root.innerHTML = msg(`<p class="calm-line">${esc(e.message)}</p>`); return; }
    if (dead) return;
    const d = res.data;
    if (!d) { root.innerHTML = msg(`<p class="calm-line">${esc(res.summary || 'Collections are not available.')}</p>`); return; }
    if (d.error) { root.innerHTML = msg(`<p class="calm-line">${icon('triangle-alert')}${esc(res.summary)}</p>`); return; }
    const job = d.running ? `<p class="calm-line">${icon('refresh-cw')}Working: ${esc(d.job)}. This page updates by itself.</p>` : '';
    const log = d.log && d.log.length ? `<details class="lx-gap"><summary>Last changes</summary><pre class="logview lx-out">${esc(d.log.join('\n'))}</pre></details>` : '';
    const intro = `<p class="muted">Share a big music folder with some listeners. It shows up in their player's Albums, Artists and Songs. Their mixes, Discovery and radio keep to their own music.</p>${job}${log}`;
    root.innerHTML = grid(
      section({ id: 'sc', ic: 'folder-open', title: 'Shared collections', sub: d.collections.length ? `${d.collections.length} shared` : 'none yet', cls: 'full', body: intro }) +
      d.collections.map(col => card(col, d)).join('') + addForm(d));
    wire(d);
  }

  async function run(btn, action, body) {
    btn.disabled = true;
    try { const r = await write(action, body); if (r) toast(r.message || 'Done'); return r; }
    catch (e) { toast(e.message || String(e)); return null; }
    finally { btn.disabled = false; load(); }
  }

  function wire() {
    root.querySelectorAll('[data-member]').forEach(b => b.addEventListener('click', () =>
      run(b, 'member', { id: b.dataset.member, uid: b.dataset.uid, on: b.dataset.on === '1' })));
    root.querySelectorAll('[data-newl]').forEach(b => b.addEventListener('click', () =>
      run(b, 'new_listeners', { id: b.dataset.newl, on: b.dataset.on === '1' })));
    root.querySelectorAll('[data-update]').forEach(b => b.addEventListener('click', () => run(b, 'update', { id: b.dataset.update })));
    root.querySelectorAll('[data-remove]').forEach(b => b.addEventListener('click', () => run(b, 'remove', { id: b.dataset.remove })));
    const add = root.querySelector('[data-add]');
    if (add) add.addEventListener('click', () => run(add, 'add', {
      name: root.querySelector('#sc-name').value, source: root.querySelector('#sc-src').value,
      listeners: [...root.querySelectorAll('[data-pick]:checked')].map(i => i.dataset.pick),
      new_listeners: root.querySelector('#sc-newl').checked,
    }));
  }

  load();
  const busy = () => document.activeElement && root.contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName);
  const t = setInterval(() => { if (!document.hidden && !busy()) load(); }, 15000);
  return () => { dead = true; clearInterval(t); };
}
