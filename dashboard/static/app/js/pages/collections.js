// collections.js - Listeners > Collections (#/listeners/collections), 17 Dec 2026 (roadmap item 48d steps 1 to 3).
// Data and actions: panels\collections.py, which runs shared_collections.py. Share a music folder with chosen listeners:
// each collection is one Navidrome library that only the people switched on see, next to their own. Step 2: a mix choice
// per collection (never, only what they play, like their own music), and per person. Step 3: an optional playlist of the
// whole collection in each person's library, also per collection and per person. Every change asks first (the server answers 409 with a sentence, then the same call goes with confirmed).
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
.sc-who { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s2); justify-content: flex-end; }
.sc-who select { max-width: 14em; }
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
const MIX = [['never', 'Never'], ['played', 'Only what they play'], ['like', 'Like their own music']];
const MIX_HELP = {
  never: 'their mixes keep to their own music',
  played: 'songs they play or like reach their mixes',
  like: 'its songs reach their mixes like their own',
};
const LIST = [['same', 'Playlist: same as the collection'], ['on', 'Playlist: on'], ['off', 'Playlist: off']];
const listSelect = (attrs, label, value) => `<select class="inp plain" ${attrs} aria-label="${esc(label)}">${
  LIST.map(([v, t]) => `<option value="${v}"${v === value ? ' selected' : ''}>${t}</option>`).join('')}</select>`;
const mixSelect = (attrs, label, value, withSame) => `<select class="inp plain" ${attrs} aria-label="${esc(label)}">${
  (withSame ? [['same', 'Same as the collection']] : []).concat(MIX).map(([v, t]) => `<option value="${v}"${v === value ? ' selected' : ''}>${t}</option>`).join('')}</select>`;

function card(col, d) {
  const rows = d.people.map(p => {
    const has = col.listeners.includes(p.uid);
    const mine = col.mixes[p.uid] || 'same';
    const own = p.uid in col.playlists ? (col.playlists[p.uid] ? 'on' : 'off') : 'same';
    const pick = has ? mixSelect(`data-pmix="${esc(col.id)}" data-uid="${esc(p.uid)}"`, `Mixes from ${col.name} for ${who(p)}`, mine, true) +
      listSelect(`data-plist="${esc(col.id)}" data-uid="${esc(p.uid)}"`, `Playlist of ${col.name} for ${who(p)}`, own) : '';
    const notes = has ? [mine !== 'same' ? `Mixes: ${MIX_HELP[mine]}` : '', own !== 'same' ? `Playlist: ${own}` : ''].filter(Boolean) : [];
    return `<div class="switchrow"><div><b>${esc(who(p))}</b>${notes.length ? `<div class="muted">${esc(notes.join('. '))}</div>` : ''}</div><div class="sc-who">${pick}${toggle(`${col.name} for ${who(p)}`, `data-member="${esc(col.id)}" data-uid="${esc(p.uid)}"`, has)}</div></div>`;
  }).join('');
  const warn = col.source_ok ? '' : `<p class="calm-line">${icon('triangle-alert')}The folder ${esc(col.source)} can't be found. The songs already linked stay until it's back.</p>`;
  const body = `${warn}<div class="kpis"><div class="kpi"><b>${num(col.songs)}</b><span>songs shared</span><i class="sc-path">${esc(col.source)}</i></div>
      <div class="kpi"><b>${col.listeners.length}</b><span>${col.listeners.length === 1 ? 'person has it' : 'people have it'}</span><i>${esc(MIX_HELP[col.mix])}</i></div></div>
    <div class="switchrow lx-gap"><div><b>Mixes</b><div class="muted">Whether its songs reach the Daily Mixes, Discovery, radio and stats of the people who have it. Never is the default.</div></div>${mixSelect(`data-cmix="${esc(col.id)}"`, `Mixes from ${col.name}`, col.mix, false)}</div>
    <div class="switchrow lx-gap"><div><b>Playlist</b><div class="muted">On: a playlist with every song of it shows up in the library of each person who has it. Off is the default.</div></div>${toggle(`Playlist of ${col.name}`, `data-clist="${esc(col.id)}"`, col.playlist)}</div>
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
    <div class="sc-form lx-nums lx-gap"><label class="lx-num" for="sc-mix"><span><b>Mixes</b><small>Whether its songs reach their mixes. You can change it for one person later.</small></span>${mixSelect('id="sc-mix"', 'Mixes', 'never', false)}</label></div>
    <label class="lx-feat lx-gap"><input type="checkbox" id="sc-list"><span><b>Playlist in their library</b><small>A playlist with every song of it, for each person who has it.</small></span></label>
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
    const intro = `<p class="muted">Share a big music folder with some listeners. It shows up in their player's Albums, Artists and Songs. Each collection's Mixes setting decides whether its songs reach their mixes, Discovery and radio; Never is the default. Its Playlist switch adds one playlist of the whole collection to their library.</p>${job}${log}`;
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
    root.querySelectorAll('[data-cmix]').forEach(b => b.addEventListener('change', () =>
      run(b, 'mix', { id: b.dataset.cmix, mode: b.value })));
    root.querySelectorAll('[data-pmix]').forEach(b => b.addEventListener('change', () =>
      run(b, 'mix', { id: b.dataset.pmix, uid: b.dataset.uid, mode: b.value })));
    root.querySelectorAll('[data-clist]').forEach(b => b.addEventListener('click', () =>
      run(b, 'playlist', { id: b.dataset.clist, value: b.dataset.on === '1' ? 'on' : 'off' })));
    root.querySelectorAll('[data-plist]').forEach(b => b.addEventListener('change', () =>
      run(b, 'playlist', { id: b.dataset.plist, uid: b.dataset.uid, value: b.value })));
    root.querySelectorAll('[data-update]').forEach(b => b.addEventListener('click', () => run(b, 'update', { id: b.dataset.update })));
    root.querySelectorAll('[data-remove]').forEach(b => b.addEventListener('click', () => run(b, 'remove', { id: b.dataset.remove })));
    const add = root.querySelector('[data-add]');
    if (add) add.addEventListener('click', () => run(add, 'add', {
      name: root.querySelector('#sc-name').value, source: root.querySelector('#sc-src').value,
      listeners: [...root.querySelectorAll('[data-pick]:checked')].map(i => i.dataset.pick),
      new_listeners: root.querySelector('#sc-newl').checked,
      mix: root.querySelector('#sc-mix').value,
      playlist: root.querySelector('#sc-list').checked,
    }));
  }

  load();
  const busy = () => document.activeElement && root.contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName);
  const t = setInterval(() => { if (!document.hidden && !busy()) load(); }, 15000);
  return () => { dead = true; clearInterval(t); };
}
