// requests.js - Listeners > Requests (#/listeners/requests), 30 Nov 2026 (admin split). Data and actions: panels\song_requests.py.
// Song requests from the listener page: approve or deny the waiting ones, see what is in progress, and change the limits
// (requests, new listeners, My music). Limits ask for confirmation; one approve or deny does not (it can be asked again).
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';

const CSS = `
.rq { display: grid; gap: 16px; }
.rq-card { padding: 16px; border-radius: 16px; background: var(--card, rgba(127,127,127,.08)); }
.rq-card h3 { margin: 0 0 8px; font-size: var(--fs-title); line-height: var(--lh-title); font-weight: var(--fw-heading); }
.rq-stats { display: flex; flex-wrap: wrap; gap: 18px; margin: 4px 0; }
.rq-stats div { display: grid; } .rq-stats b { font-size: var(--fs-figure); line-height: var(--lh-figure); font-family: var(--display); font-weight: var(--fw-press); font-variant-numeric: tabular-nums; } .rq-stats span { opacity: .75; font-size: var(--fs-small); line-height: var(--lh-small); }
.rq-list { list-style: none; margin: 0; padding: 0; }
.rq-list li { display: flex; gap: 10px; align-items: center; padding: 8px 2px; border-bottom: 1px solid var(--line, rgba(127,127,127,.18)); }
.rq-list .t { flex: 1; min-width: 0; } .rq-list .t span { display: block; opacity: .7; font-size: var(--fs-small); line-height: var(--lh-small); }
.rq-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 10px 18px; }
.rq-form label { display: flex; justify-content: space-between; gap: 10px; align-items: center; }
.rq-form input.inp, .rq-form select.inp { width: 11em; }
.rq-seg { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 8px; }
@media (max-width: 767px) { .rq-list li { flex-wrap: wrap; } .rq-list .btn { min-height: 44px; } }
`;
function styleOnce() {
  if (document.getElementById('rq-css')) return;
  const s = document.createElement('style'); s.id = 'rq-css'; s.textContent = CSS; document.head.appendChild(s);
}
const STATE = { waiting: 'Waiting for OK', queued: 'In the queue', downloading: 'Downloading', ready: 'Ready', failed: "Couldn't get it", denied: 'Not approved' };
const LABEL = {
  enabled: 'Switched on', who: 'Who can request', per_day: 'Songs a day per person', per_week: 'Songs a week per person',
  bulk_per_day: 'Album or top 10 requests a day', per_hour_server: 'Downloads an hour (whole server)', storage_cap_gb: 'Storage cap (GB)',
  max_minutes: 'Longest song (minutes)', youtube_music: 'YouTube Music results', soundcloud: 'SoundCloud results', grow_enabled: 'Nightly new songs',
  grow_per_night: 'Nightly new songs per person', trusted: 'Trusted (skip approval)', banned: 'Blocked users', blocked_terms: 'Blocked words',
  pool: 'Starter Mix songs from', previews: 'Keep-or-skip songs', starter_size: 'Starter Mix size', popular_row: 'Popular on this server',
  self_sources: 'Listeners add their own playlists', max_sources: 'Most playlists per listener', discovery_max_per_week: 'Most Discovery songs a week',
  password_change: 'Listeners change their own password', password_min_length: 'Shortest new password (6-64)', password_tries_per_10min: 'Wrong current passwords allowed per 10 min (1-20)',
};
const BLOCKS = [['requests', 'Requests'], ['onboarding', 'New listeners'], ['listener_dashboard', 'My music']];
const when = t => (t ? new Date(t * 1000).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '');

async function write(action, body) {
  try { return await post('/api/action/song_requests/' + action, body); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      if (!(await confirmDialog({ title: 'Please confirm', message: e.data.needs_confirm, confirmLabel: 'Yes, save' }))) return null;
      return post('/api/action/song_requests/' + action, Object.assign({}, body, { confirmed: true }));
    }
    throw e;
  }
}

function field(block, k, v) {
  const id = `rq-${block}-${k}`;
  let input;
  if (typeof v === 'boolean') input = `<input id="${id}" type="checkbox" data-b="${block}" data-k="${k}" ${v ? 'checked' : ''}>`;
  else if (k === 'who') input = `<select class="inp" id="${id}" data-b="${block}" data-k="${k}">${[['off', 'Admins only'], ['approval', 'Everyone, admin approves'], ['trusted', 'Trusted skip approval']].map(([o, t]) => `<option value="${o}" ${o === v ? 'selected' : ''}>${t}</option>`).join('')}</select>`;
  else if (k === 'pool') input = `<select class="inp" id="${id}" data-b="${block}" data-k="${k}"><option value="shared" ${v === 'shared' ? 'selected' : ''}>Whole server</option><option value="own" ${v === 'own' ? 'selected' : ''}>Their own library</option></select>`;
  else input = `<input class="inp" id="${id}" data-b="${block}" data-k="${k}" value="${esc(Array.isArray(v) ? v.join(', ') : v)}">`;
  return `<label for="${id}">${esc(LABEL[k] || k)}${input}</label>`;
}

export function mount(root, ctx) {
  styleOnce();
  let dead = false, show = 'waiting';
  root.innerHTML = '<div class="rq"><p class="muted">Loading requests...</p></div>';
  async function load() {
    let res;
    try { res = await getJSON('/api/panel/song_requests?fresh=1'); }
    catch (e) { if (!dead) root.innerHTML = `<div class="rq"><p class="err">${esc(e.message)}</p></div>`; return; }
    if (dead) return;
    const d = res.data;
    if (!d) { root.innerHTML = `<div class="rq"><div class="rq-card"><p>${esc(res.summary || 'No requests yet.')}</p></div></div>`; return; }
    const n = d.counts;
    const rows = show === 'waiting' ? d.waiting : d.recent;
    root.innerHTML = `<div class="rq">
      <div class="rq-card"><h3>Song requests</h3>
        <div class="rq-stats"><div><b>${n.waiting}</b><span>waiting for OK</span></div><div><b>${n.queued + n.downloading}</b><span>in progress</span></div>
        <div><b>${n.ready}</b><span>ready</span></div><div><b>${d.last_hour} / ${d.per_hour_server}</b><span>downloads this hour</span></div>
        <div><b>${d.storage_gb} / ${d.storage_cap_gb} GB</b><span>requested music</span></div></div></div>
      <div class="rq-card"><div class="rq-seg"><button class="btn ${show === 'waiting' ? 'pri' : ''}" data-show="waiting">Waiting (${d.waiting.length})</button><button class="btn ${show === 'recent' ? 'pri' : ''}" data-show="recent">Recent</button></div>
        <ul class="rq-list">${rows.map(r => `<li><div class="t"><b>${esc(r.artist)} - ${esc(r.title)}</b><span>${esc(r.who || '')} · ${esc(r.source || '')} · ${esc(when(r.created))}${r.reason ? ' · ' + esc(r.reason) : ''}</span></div>
          ${r.state === 'waiting' ? `<button class="btn" data-deny="${r.id}">Deny</button><button class="btn pri" data-ok="${r.id}">Approve</button>` : `<span class="muted">${esc(STATE[r.state] || r.state)}</span>`}</li>`).join('') || '<li class="muted">Nothing here.</li>'}</ul></div>
      <div class="rq-card"><h3>Limits</h3><p class="muted">For every listener. Saving asks you to confirm.</p>
        ${BLOCKS.map(([b, t]) => d.settings[b] ? `<h4>${t}</h4><div class="rq-form">${Object.entries(d.settings[b]).map(([k, v]) => field(b, k, v)).join('')}</div>
          <p><button class="btn pri" data-save="${b}">Save ${t.toLowerCase()} settings</button></p>` : '').join('')}</div></div>`;
    root.querySelectorAll('[data-show]').forEach(b => b.addEventListener('click', () => { show = b.dataset.show; load(); }));
    root.querySelectorAll('[data-ok],[data-deny]').forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      try { const r = await write('decide', { id: +(b.dataset.ok || b.dataset.deny), approve: !!b.dataset.ok }); if (r) toast(r.message); load(); }
      catch (e) { toast(e.message); b.disabled = false; }
    }));
    root.querySelectorAll('[data-save]').forEach(b => b.addEventListener('click', async () => {
      const block = b.dataset.save, changes = {};
      root.querySelectorAll(`[data-b="${block}"]`).forEach(i => { changes[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.value; });
      try { const r = await write('settings', { block, changes }); if (r) { toast(r.message); load(); } }
      catch (e) { toast(e.message); }
    }));
  }
  load();
  const busy = () => document.activeElement && root.contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName);
  const t = setInterval(() => { if (!document.hidden && !busy()) load(); }, 30000);
  return () => { dead = true; clearInterval(t); };
}
