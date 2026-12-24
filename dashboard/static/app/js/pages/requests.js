// requests.js - Listeners > Requests (#/listeners/requests), 30 Nov 2026 (admin split). Data and actions: panels\song_requests.py.
// Song requests from the listener page: approve or deny the waiting ones, see what is in progress, and change the limits
// (requests, new listeners, My music). Limits ask for confirmation; one approve or deny does not (it can be asked again).
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section } from '../ui/sections.js';

// 10 Dec 2026 (owner: "this one isn't frosted, readability sucks"): the tab used its own card on a --card token that
// never existed, so a 8% grey showed and text sat straight on the wallpaper. It now draws the same frosted section cards
// (ui/sections.js, glass.css) and form rows (.lx-feat, .lx-num) as Listeners > People; only the request list is its own.
const CSS = `
.rq-list { list-style: none; margin: 0; padding: 0; }
.rq-list li { display: flex; gap: var(--s3); align-items: center; padding: var(--s3) 0; border-bottom: 1px solid var(--line); }
.rq-list li:last-child { border-bottom: 0; }
.rq-list .t { flex: 1; min-width: 0; overflow-wrap: anywhere; } .rq-list .t span { display: block; color: var(--text-2); font-size: var(--fs-caption); line-height: var(--lh-caption); }
.rq-list .empty { color: var(--text-2); font-size: var(--fs-small); }
.rq-block + .rq-block { border-top: 1px solid var(--line); padding-top: var(--s2); }
.rq-block .lx-h { margin-top: var(--s3); }
.rq .toggle { align-self: flex-start; }
.rq .lx-num { justify-content: space-between; }
@media (max-width: 767px) { .rq-list li { flex-wrap: wrap; } .rq-list .t { flex-basis: 100%; } .rq-list .btn { min-height: 44px; flex: 1; } }
`;
function styleOnce() {
  if (document.getElementById('rq-css')) return;
  const s = document.createElement('style'); s.id = 'rq-css'; s.textContent = CSS; document.head.appendChild(s);
}
const STATE = { waiting: 'Waiting for OK', queued: 'In the queue', downloading: 'Downloading', ready: 'Ready', failed: "Couldn't get it", denied: 'Not approved' };
const LABEL = {
  enabled: 'Switched on', who: 'Who can request', per_day: 'Songs a day per person', per_week: 'Songs a week per person',
  bulk_per_day: 'Album or top 10 requests a day', per_hour_server: 'Downloads an hour (whole server)', storage_cap_gb: 'Storage cap (GB)',
  max_minutes: 'Longest song (minutes)', youtube_music: 'YouTube Music results', soundcloud: 'SoundCloud results', albums: 'Whole albums (from MusicBrainz)', grow_enabled: 'Nightly new songs',
  grow_per_night: 'Nightly new songs per person', trusted: 'Trusted (skip approval)', banned: 'Blocked users', blocked_terms: 'Blocked words',
  pool: 'Starter Mix songs from', previews: 'Keep-or-skip songs', starter_size: 'Starter Mix size', popular_row: 'Popular on this server',
  self_sources: 'Listeners add their own playlists', max_sources: 'Most playlists per listener', discovery_max_per_week: 'Most Discovery songs a week',
  password_change: 'Listeners change their own password', password_min_length: 'Shortest new password (6-64)', password_tries_per_10min: 'Wrong current passwords allowed per 10 min (1-20)',
  wallpaper_account: 'Listeners can keep their look on their account', wallpaper_mb: 'Wallpaper space per account (MB, 1-20)',
  taste_lastfm: 'Listeners can connect their Last.fm',
  taste_youtube: 'Listeners can upload their YouTube history (Google Takeout)',
  taste_mal: 'Listeners can connect their MyAnimeList (anime openings and endings)',
  taste_listenbrainz: 'Listeners can connect their ListenBrainz (loves, listens and weekly playlists)',
  playlist_files: 'Listeners can add playlists from a file (Spotify data download or CSV)',
  taste_spotify: 'Listeners can upload their Spotify listening history (Spotify data download)',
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
  const id = `rq-${block}-${k}`, label = esc(LABEL[k] || k);
  if (typeof v === 'boolean') return `<label class="lx-feat" for="${id}"><input id="${id}" type="checkbox" data-b="${block}" data-k="${k}" ${v ? 'checked' : ''}><span><b>${label}</b></span></label>`;
  let input;
  if (k === 'who') input = `<select class="inp" id="${id}" data-b="${block}" data-k="${k}">${[['off', 'Admins only'], ['approval', 'Everyone, admin approves'], ['trusted', 'Trusted skip approval']].map(([o, t]) => `<option value="${o}" ${o === v ? 'selected' : ''}>${t}</option>`).join('')}</select>`;
  else if (k === 'pool') input = `<select class="inp" id="${id}" data-b="${block}" data-k="${k}"><option value="shared" ${v === 'shared' ? 'selected' : ''}>Whole server</option><option value="own" ${v === 'own' ? 'selected' : ''}>Their own library</option></select>`;
  else input = `<input class="inp plain" id="${id}" data-b="${block}" data-k="${k}" ${typeof v === 'number' ? 'inputmode="numeric" ' : ''}autocomplete="off" value="${esc(Array.isArray(v) ? v.join(', ') : v)}"${Array.isArray(v) ? ' placeholder="none"' : ''}>`;
  return `<label class="lx-num" for="${id}"><span><b>${label}</b>${Array.isArray(v) ? '<small>Separate with commas.</small>' : ''}</span>${input}</label>`;
}

export function mount(root, ctx) {
  styleOnce();
  let dead = false, show = 'waiting';
  const grid = (inner) => `<div class="sys-grid lx rq">${inner}</div>`;
  const msg = (title, body) => grid(section({ id: 'rq', ic: 'music', title, cls: 'full', body }));
  root.innerHTML = msg('Song requests', '<p class="calm-line">Loading requests...</p>');
  async function load() {
    let res;
    try { res = await getJSON('/api/panel/song_requests?fresh=1'); }
    catch (e) { if (!dead) root.innerHTML = msg('Song requests', `<p class="calm-line">${esc(e.message)}</p>`); return; }
    if (dead) return;
    const d = res.data;
    if (!d) { root.innerHTML = msg('Song requests', `<p class="calm-line">${esc(res.summary || 'No requests yet.')}</p>`); return; }
    const n = d.counts;
    const rows = show === 'waiting' ? d.waiting : d.recent;
    const kpi = (b, s) => `<div class="kpi"><b>${b}</b><span>${s}</span></div>`;
    const stats = `<div class="kpis">${kpi(n.waiting, 'waiting for OK')}${kpi(n.queued + n.downloading, 'in progress')}${kpi(n.ready, 'ready')}
      ${kpi(`${d.last_hour} / ${d.per_hour_server}`, 'downloads this hour')}${kpi(`${d.storage_gb} / ${d.storage_cap_gb} GB`, 'requested music')}</div>`;
    const seg = `<div class="toggle" role="group" aria-label="Which requests"><button type="button" data-show="waiting" aria-pressed="${show === 'waiting'}">Waiting (${d.waiting.length})</button><button type="button" data-show="recent" aria-pressed="${show === 'recent'}">Recent</button></div>`;
    const list = `<ul class="rq-list">${rows.map(r => `<li><div class="t"><b>${esc(r.artist)} - ${esc(r.title)}${r.source === 'mb' ? ' (whole album)' : ''}</b><span>${esc(r.who || '')} · ${esc(r.source || '')} · ${esc(when(r.created))}${r.reason ? ' · ' + esc(r.reason) : ''}</span></div>
          ${r.state === 'waiting' ? `<button type="button" class="btn" data-deny="${r.id}">Deny</button><button type="button" class="btn pri" data-ok="${r.id}">Approve</button>` : `<span class="muted">${esc(STATE[r.state] || r.state)}</span>`}</li>`).join('')
          || `<li class="empty">${show === 'waiting' ? 'Nothing is waiting for your OK.' : 'No requests yet.'}</li>`}</ul>`;
    const blocks = BLOCKS.map(([b, t]) => {
      const e = Object.entries(d.settings[b] || {}); if (!e.length) return '';
      const nums = e.filter(([, v]) => typeof v !== 'boolean'), sw = e.filter(([, v]) => typeof v === 'boolean');
      return `<div class="rq-block"><h4 class="lx-h">${t}</h4>${sw.length ? `<div class="lx-feats">${sw.map(([k, v]) => field(b, k, v)).join('')}</div>` : ''}
        ${nums.length ? `<div class="lx-nums lx-gap">${nums.map(([k, v]) => field(b, k, v)).join('')}</div>` : ''}
        <div class="lx-btns"><button type="button" class="btn pri" data-save="${b}">Save ${t.toLowerCase()} settings</button></div></div>`;
    }).join('');
    root.innerHTML = grid(
      section({ id: 'rq', ic: 'music', title: 'Song requests', sub: 'from the listener page', cls: 'full', body: stats }) +
      section({ id: 'rqlist', ic: 'list-checks', title: show === 'waiting' ? 'Waiting for your OK' : 'Recent requests', sub: 'approve or deny each one', cls: 'full', body: seg + list }) +
      section({ id: 'rqlim', ic: 'sliders', title: 'Limits', sub: 'for every listener; saving asks you to confirm', cls: 'full', body: blocks }));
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
