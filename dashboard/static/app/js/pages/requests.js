// requests.js - Listeners > Requests (#/listeners/requests), 30 Nov 2026 (admin split). Data and actions: panels\song_requests.py.
// Song requests from the listener page: approve or deny the waiting ones and see what is in progress. One approve or deny asks
// nothing first (it can be asked again). Who can request, and how much, is in Settings > People (pages/peoplesettings.js) since
// 24 Dec 2026 (roadmap 78d).
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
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
.rq .toggle { align-self: flex-start; }
@media (max-width: 767px) { .rq-list li { flex-wrap: wrap; } .rq-list .t { flex-basis: 100%; } .rq-list .btn { min-height: 44px; flex: 1; } }
`;
function styleOnce() {
  if (document.getElementById('rq-css')) return;
  const s = document.createElement('style'); s.id = 'rq-css'; s.textContent = CSS; document.head.appendChild(s);
}
const STATE = { waiting: 'Waiting for OK', queued: 'In the queue', downloading: 'Downloading', ready: 'Ready', failed: "Couldn't get it", denied: 'Not approved' };
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
const when = t => (t ? new Date(t * 1000).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '');

const LINK = '<div class="lx-btns"><a class="btn" href="#/settings/people">Settings for requests</a></div>';

export function mount(root) {
  styleOnce();
  let dead = false, show = 'waiting', turn = 0, before = '';
  const sending = new Set();                                 // requests being approved or denied right now
  const grid = (inner) => `<div class="sys-grid lx rq">${inner}</div>`;
  const msg = (title, body) => grid(section({ id: 'rq', ic: 'music', title, cls: 'full', body }));
  root.innerHTML = msg('Song requests', '<p class="calm-line">Loading requests...</p>');
  // quiet: the look every 30 seconds. Nothing is drawn again when nothing changed, and a button keeps its focus when something did
  async function load(quiet) {
    const mine = ++turn;
    let res;
    try { res = await getJSON('/api/panel/song_requests?fresh=1'); }
    catch (e) { if (!dead && mine === turn && !quiet) root.innerHTML = msg('Song requests', `<p class="calm-line">${esc(e.message)}</p>`); return; }
    if (dead || mine !== turn) return;
    const d = res.data, same = JSON.stringify([show, d]);
    if (quiet && same === before) return;
    before = same;
    const on = root.contains(document.activeElement) && document.activeElement.dataset, at = on && ['ok', 'deny', 'show'].find(k => on[k]), held = at && `[data-${at}="${on[at]}"]`;
    if (!d || !d.counts) { root.innerHTML = msg('Song requests', `<p class="calm-line">${esc(res.summary || 'No requests yet.')}</p>` + LINK); return; }
    const n = d.counts;
    const rows = show === 'waiting' ? d.waiting : d.recent;
    const kpi = (b, s) => `<div class="kpi"><b>${b}</b><span>${s}</span></div>`;
    const stats = `<div class="kpis">${kpi(n.waiting, 'waiting for OK')}${kpi(n.queued + n.downloading, 'in progress')}${kpi(n.ready, 'ready')}
      ${kpi(`${d.last_hour} / ${d.per_hour_server}`, 'downloads this hour')}${kpi(`${d.storage_gb} / ${d.storage_cap_gb} GB`, 'requested music')}</div>`;
    const seg = `<div class="toggle" role="group" aria-label="Which requests"><button type="button" data-show="waiting" aria-pressed="${show === 'waiting'}">Waiting (${d.waiting.length})</button><button type="button" data-show="recent" aria-pressed="${show === 'recent'}">Recent</button></div>`;
    const list = `<ul class="rq-list">${rows.map(r => `<li><div class="t"><b>${esc(r.artist)} - ${esc(r.title)}</b>${r.source === 'mb' ? `<span>${esc(cap(r.songs || 'whole album'))}</span>` : ''}<span>${esc(r.who || '')} · ${esc(r.source || '')} · ${esc(when(r.created))}${r.reason ? ' · ' + esc(r.reason) : ''}</span></div>
          ${r.state === 'waiting' ? `<button type="button" class="btn" data-deny="${r.id}">Deny</button><button type="button" class="btn pri" data-ok="${r.id}">Approve</button>` : `<span class="muted">${esc(STATE[r.state] || r.state)}</span>`}</li>`).join('')
          || `<li class="empty">${show === 'waiting' ? 'Nothing is waiting for your OK.' : 'No requests yet.'}</li>`}</ul>`;
    root.innerHTML = grid(
      section({ id: 'rq', ic: 'music', title: 'Song requests', sub: 'from the listener page', cls: 'full', body: stats + LINK }) +
      section({ id: 'rqlist', ic: 'list-checks', title: show === 'waiting' ? 'Waiting for your OK' : 'Recent requests', sub: 'approve or deny each one', cls: 'full', body: seg + list }));
    root.querySelectorAll('[data-ok],[data-deny]').forEach(b => { b.disabled = sending.has(b.dataset.ok || b.dataset.deny); });
    if (held && root.querySelector(held)) root.querySelector(held).focus({ preventScroll: true });
    root.querySelectorAll('[data-show]').forEach(b => b.addEventListener('click', () => { show = b.dataset.show; load(); }));
    root.querySelectorAll('[data-ok],[data-deny]').forEach(b => b.addEventListener('click', async () => {
      const id = b.dataset.ok || b.dataset.deny, both = () => root.querySelectorAll(`[data-ok="${id}"],[data-deny="${id}"]`);
      sending.add(id); both().forEach(x => { x.disabled = true; });
      try { const r = await post('/api/action/song_requests/decide', { id: +(b.dataset.ok || b.dataset.deny), approve: !!b.dataset.ok }); if (r) toast(r.message); sending.delete(id); load(); }
      catch (e) { toast(e.message); sending.delete(id); both().forEach(x => { x.disabled = false; }); }
    }));
  }
  load();
  const t = setInterval(() => { if (!document.hidden) load(true); }, 30000);
  return () => { dead = true; clearInterval(t); };
}
