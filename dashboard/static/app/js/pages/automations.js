// automations.js - Settings > Schedule, the Automations card (22 Dec 2026, roadmap 41f). The admin's own rules: when new songs
// arrive or a job ends, add the songs to a playlist, give them an activity tag, send a phone alert or start a job.
// Data and actions: panels/automations.py (list, save, switch, remove, untag) over sonomill/ops/automations.py, which checks every rule.
import { esc } from '../util.js';
import { post } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';

const URL_ACT = a => '/api/action/automations/' + a;
const CSS = `
.au-list { list-style: none; margin: var(--s3) 0 0; padding: 0; }
.au-row { padding: var(--s3) 0; border-top: 1px solid var(--line); display: flex; gap: var(--s3); align-items: flex-start; justify-content: space-between; }
.au-row > div { min-width: 0; overflow-wrap: anywhere; }
.au-row p { margin: var(--s1) 0 0; }
.au-btns { display: flex; flex-wrap: wrap; gap: var(--s2); flex: none; align-items: center; }
.au-form { border-top: 1px solid var(--line); margin-top: var(--s3); padding-top: var(--s3); display: grid; gap: var(--s4); }
.au-form[hidden], .au-form [hidden] { display: none; }
.au-form fieldset { border: 0; margin: 0; padding: 0; min-width: 0; display: grid; gap: var(--s2); }
.au-form legend { font-weight: 600; padding: 0; margin-bottom: var(--s2); }
.au-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr)); gap: var(--s3); }
.au-field { display: grid; gap: var(--s1); font-size: var(--fs-caption); color: var(--text-2); min-width: 0; }
.au-form .inp { border: 1px solid var(--line); min-width: 0; width: 100%; }
.au-do { display: grid; grid-template-columns: minmax(12em, max-content) minmax(0, 20em); gap: var(--s2) var(--s3); align-items: center; }
.au-do .sx-foot { margin: 0; }
.au-check { display: inline-flex; align-items: center; gap: var(--s2); }
@media (max-width: 767px) { .au-row { flex-direction: column; align-items: stretch; } .au-do { grid-template-columns: minmax(0, 1fr); } }
@media (pointer: coarse), (max-width: 767px) { .au-form .inp, .au .btn, .au-check { min-height: 44px; } }
`;
function styleOnce() {
  if (document.getElementById('au-css')) return;
  const s = document.createElement('style'); s.id = 'au-css'; s.textContent = CSS; document.head.appendChild(s);
}

const ago = t => {
  const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60));
  return m < 2 ? 'just now' : m < 60 ? `${m} minutes ago` : m < 2880 ? `${Math.round(m / 60)} hours ago` : `${Math.round(m / 1440)} days ago`;
};

function row(r) {
  const id = esc(r.id);
  const last = r.last ? `<p class="sx-foot">${r.last.ok ? '' : icon('triangle-alert') + ' '}${esc(r.last.text)}, ${esc(ago(r.last.at))}.</p>`
    : `<p class="sx-foot">${r.on ? 'Nothing to do yet.' : 'Off.'}</p>`;
  return `<li class="au-row" data-id="${id}"><div id="au-t-${id}"><b>${esc(r.text)}</b>${last}</div>
    <div class="au-btns"><label class="au-check"><input type="checkbox" data-on aria-describedby="au-t-${id}"${r.on ? ' checked' : ''}> On</label>
      ${r.tagged ? `<button type="button" class="btn sm" data-untag aria-describedby="au-t-${id}">Take the tag off</button>` : ''}
      <button type="button" class="btn sm" data-edit aria-describedby="au-t-${id}">Edit</button>
      <button type="button" class="btn sm" data-remove aria-describedby="au-t-${id}">Remove</button></div></li>`;
}

function form(d, r) {
  const w = (r && r.when) || { type: 'songs' }, c = d.choices || {};
  const act = t => ((r && r.then) || []).find(a => a.type === t);
  const kind = w.type === 'job' ? w.outcome || 'failed' : 'songs';
  const jobs = [...(c.jobs || [])];
  if (w.job && !jobs.some(j => j.name === w.job)) jobs.push({ name: w.job, title: w.job });
  const field = (k, label, list) => `<label class="au-field">${label}<input class="inp plain" data-w="${k}" maxlength="80" autocomplete="off"${list ? ` list="${list}"` : ''} value="${esc(w[k] || '')}"></label>`;
  const start = act('job'), tag = (act('tag') || {}).name, tags = [...(c.tags || [])];
  if (tag && !tags.some(t => t.toLowerCase() === tag.toLowerCase())) tags.push(tag);
  return `<input type="hidden" data-id value="${esc((r && r.id) || '')}">
    <fieldset><legend>When</legend>
      <select class="inp plain" data-kind aria-label="What the rule waits for">
        ${[['songs', 'New songs arrive'], ['failed', 'A job fails'], ['finished', 'A job finishes'], ['any', 'A job ends, well or not']].map(([v, l]) => `<option value="${v}"${v === kind ? ' selected' : ''}>${l}</option>`).join('')}
      </select>
      <div data-for="songs"><p class="sx-foot">Leave these empty for every new song. Songs match when each one you fill in fits.</p>
        <div class="au-grid">${field('artist', 'Artist has')}${field('title', 'Title has')}${field('album', 'Album has')}${field('genre', 'Genre is', 'au-genres')}</div>
        <label class="au-check"><input type="checkbox" data-w="albums"${w.albums ? ' checked' : ''}> Whole albums only (4 songs or more)</label></div>
      <label class="au-field" data-for="job">Which job<select class="inp plain" data-w="job"><option value="">Any job</option>
        ${jobs.map(j => `<option value="${esc(j.name)}"${j.name === w.job ? ' selected' : ''}>${esc(j.title)}</option>`).join('')}</select></label>
    </fieldset>
    <fieldset><legend>Do this</legend>
      <div class="au-do" data-for="songs"><label class="au-check"><input type="checkbox" data-do="playlist"${act('playlist') ? ' checked' : ''}> Add them to a playlist</label>
        <input class="inp plain" data-a="playlist" maxlength="100" list="au-lists" autocomplete="off" aria-label="Playlist name" placeholder="Playlist name" value="${esc((act('playlist') || {}).name || '')}"></div>
      <div class="au-do" data-for="songs"><label class="au-check"><input type="checkbox" data-do="tag"${tag ? ' checked' : ''}${tags.length ? '' : ' disabled'}> Give them an activity tag</label>
        ${tags.length ? `<select class="inp plain" data-a="tag" aria-label="Activity tag">${tags.map(t => `<option value="${esc(t)}"${tag && t.toLowerCase() === tag.toLowerCase() ? ' selected' : ''}>${esc(t)}</option>`).join('')}</select>`
    : '<p class="sx-foot">You have no activity tags yet. <a href="#/library/tags">Make one in Library</a>.</p>'}</div>
      <div class="au-do"><label class="au-check"><input type="checkbox" data-do="alert"${act('alert') ? ' checked' : ''}> Send a phone alert</label>
        <p class="sx-foot">${d.can_alert ? 'Goes to your phone alerts or webhook, with the names of the songs or the job.' : 'No alert address is set yet. <a href="#/settings/alerts">Set one up in Alerts</a>.'}</p></div>
      <div class="au-do"><label class="au-check"><input type="checkbox" data-do="job"${start ? ' checked' : ''}${d.can_start || start ? '' : ' disabled'}> Start a job</label>
        ${d.can_start || start ? `<select class="inp plain" data-a="job" aria-label="Job to start">${(c.start || []).map(j => `<option value="${esc(j.name)}"${start && start.job === j.name ? ' selected' : ''}>${esc(j.title)}</option>`).join('')}</select>`
    : '<p class="sx-foot">Needs Sonomill’s own scheduler, which isn’t running here.</p>'}</div>
    </fieldset>
    <datalist id="au-genres">${(c.genres || []).map(g => `<option value="${esc(g)}">`).join('')}</datalist>
    <datalist id="au-lists">${(c.playlists || []).map(g => `<option value="${esc(g)}">`).join('')}</datalist>
    <div class="au-btns"><button type="submit" class="btn pri sm">Save rule</button><button type="button" class="btn sm" data-cancel>Cancel</button></div>`;
}

function read(f, on) {
  const kind = f.querySelector('[data-kind]').value, val = k => f.querySelector(`[data-w="${k}"]`);
  const when = kind === 'songs' ? { type: 'songs', albums: val('albums').checked } : { type: 'job', outcome: kind, job: val('job').value };
  if (kind === 'songs') ['artist', 'title', 'album', 'genre'].forEach(k => { when[k] = val(k).value.trim(); });
  const then = [];
  const ticked = t => { const c = f.querySelector(`[data-do="${t}"]`); return c.checked && !c.closest('[hidden]'); };
  if (ticked('playlist')) then.push({ type: 'playlist', name: f.querySelector('[data-a="playlist"]').value.trim() });
  if (ticked('tag')) then.push({ type: 'tag', name: (f.querySelector('[data-a="tag"]') || {}).value });
  if (ticked('alert')) then.push({ type: 'alert' });
  if (ticked('job')) then.push({ type: 'job', job: (f.querySelector('[data-a="job"]') || {}).value });
  return { id: f.querySelector('[data-id]').value, on, when, then };
}

export function mount(root) {
  styleOnce();
  let alive = true, data = null, editing = null, asking = false;
  root.innerHTML = `<section class="card au" aria-labelledby="au-h"><div class="chead"><span class="ico">${icon('zap')}</span><div class="ct">
      <h3 id="au-h">Automations</h3><div class="sum">When something happens, do something by itself. Checked every 5 minutes.</div></div></div>
    <div data-body><p class="calm">Loading…</p></div><form class="au-form" novalidate hidden></form></section>`;
  const body = root.querySelector('[data-body]'), f = root.querySelector('form');

  function draw(d) {
    const now = document.activeElement, li = body.contains(now) && now.closest('.au-row');      // drawn again by itself: a button keeps its focus
    const at = li && ['on', 'untag', 'edit', 'remove'].find(k => now.matches(`[data-${k}]`));
    put(d);
    const el = at && body.querySelector(`.au-row[data-id="${li.dataset.id}"] [data-${at}]`);
    if (el) el.focus({ preventScroll: true });
    if (editing && editing.id && !d.error && !d.rules.some(r => r.id === editing.id)) { close(); toast('That rule was removed meanwhile.'); }
  }
  function put(d) {
    data = d;
    if (d.error) { body.innerHTML = `<p class="calm">Unavailable: ${esc(d.error)}</p>`; return; }
    body.innerHTML = (d.rules.length ? `<ul class="au-list">${d.rules.map(row).join('')}</ul>`
      : '<p class="calm">No rules yet. For example: when new songs with the genre Phonk arrive, add them to a playlist.</p>')
      + `<div class="au-btns"><button type="button" class="btn sm" data-new${d.rules.length >= (d.max || 30) ? ' disabled' : ''}>${icon('plus')} New rule</button></div>`;
  }
  function fit() {
    const kind = f.querySelector('[data-kind]').value;
    f.querySelectorAll('[data-for]').forEach(el => { el.hidden = (el.dataset.for === 'songs') !== (kind === 'songs'); });
    const any = f.querySelector('[data-w="job"] option[value=""]');
    any.disabled = any.hidden = kind !== 'failed' && kind !== 'songs';       // some jobs end every few minutes
    const sel = f.querySelector('[data-w="job"]');
    if (any.disabled && !sel.value) sel.selectedIndex = Math.min(1, sel.options.length - 1);
  }
  function open(r) {
    editing = r || { on: true };
    f.innerHTML = form(data, r);
    f.hidden = false;
    fit();
    f.querySelector('[data-kind]').focus();
  }
  function close() {
    f.hidden = true; f.innerHTML = ''; editing = null;
    const b = body.querySelector('[data-new]'); if (b) b.focus();
  }

  // what the rules did lately, and a rule switched on or removed somewhere else
  async function refresh() {
    if (document.hidden || asking || !data) return;
    try { const d = await post(URL_ACT('list'), {}); if (alive && !asking && JSON.stringify(d.rules) !== JSON.stringify(data.rules)) draw(d); }
    catch (e) { /* the next look tries again */ }
  }
  async function act(name, payload, title, label) {
    asking = true;
    try { return await send(name, payload, title, label); } finally { asking = false; }
  }
  async function send(name, payload, title, label) {
    try {
      const r = await post(URL_ACT(name), payload);
      if (!alive) return true;
      toast(r.message || 'Saved');
      draw(r.data);
      return true;
    } catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        if (!await confirmDialog({ title, message: e.data.needs_confirm, confirmLabel: label })) return false;
        return send(name, Object.assign({}, payload, { confirmed: true }), title, label);
      }
      toast(e.message || 'Not saved');
      if (alive && data) draw((e.data && e.data.data) || data);
      return false;
    }
  }

  f.addEventListener('submit', async ev => {
    ev.preventDefault();
    const saved = editing.id && data.rules.find(x => x.id === editing.id);      // its switch may have been pressed while the form was open
    if (await act('save', { rule: read(f, (saved || editing).on !== false) }, 'Save this rule?', 'Save') && alive) close();
  });
  f.addEventListener('change', ev => { if (ev.target.matches('[data-kind]')) fit(); });
  f.addEventListener('input', ev => {                     // typing a playlist name ticks its box
    if (ev.target.matches('[data-a="playlist"]') && ev.target.value.trim()) f.querySelector('[data-do="playlist"]').checked = true;
  });
  f.addEventListener('click', ev => { if (ev.target.closest('[data-cancel]')) close(); });
  body.addEventListener('click', ev => {
    if (ev.target.closest('[data-new]')) return open(null);
    const li = ev.target.closest('.au-row'), r = li && data.rules.find(x => x.id === li.dataset.id);
    if (!r) return undefined;
    if (ev.target.closest('[data-edit]')) return open(r);
    if (ev.target.closest('[data-untag]')) return act('untag', { id: r.id, at: r.tagged && r.tagged.at }, 'Take the tag off?', 'Take it off');
    if (ev.target.closest('[data-remove]')) return act('remove', { id: r.id }, 'Remove this rule?', 'Remove');
    return undefined;
  });
  body.addEventListener('change', ev => {
    const li = ev.target.matches('[data-on]') && ev.target.closest('.au-row');
    if (li) act('switch', { id: li.dataset.id, on: ev.target.checked });
  });

  post(URL_ACT('list'), {}).then(d => { if (alive) draw(d); }, e => { if (alive) body.innerHTML = `<p class="calm">Unavailable: ${esc(e.message || e)}</p>`; });
  const timer = setInterval(refresh, 60000);
  return () => { alive = false; clearInterval(timer); };
}
