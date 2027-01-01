// events.js - the Events page (plan 9.3): Live (what needs attention now), History (opens, clears and adapter events), Logs (registry and viewer).
// Data: /api/feed events (Live), /api/events (History), /api/logs and /api/text (Logs). Read-only; the only controls are filters and the viewer.
import { esc, age as fmtAge } from '../util.js';
import { store, ls } from '../store.js';
import { getJSON, watch } from '../api.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';
import { openModal } from '../ui/modal.js';
import { skeleton } from '../ui/skeleton.js';
import { eventRow, sourceTitle } from '../blocks/events.js';

const K = 'navdash.ui.events.';
const SRC_NAME = { sampler: 'Service check', bootcheck: 'Boot check', covers: 'Covers' };
const srcName = id => SRC_NAME[id] || sourceTitle(id);
const RANGES = [['24h', '24 h', 86400], ['7d', '7 d', 7 * 86400], ['30d', '30 d', 30 * 86400], ['90d', '90 d', 90 * 86400]];
const LEVELS = [['all', 'All'], ['bad', 'Problems'], ['warn', 'Attention'], ['info', 'Info']];
const HIST_CAP = 500;

function seg(label, items, cur, attr) {
  return `<div class="seg" role="radiogroup" aria-label="${esc(label)}">${items.map(([id, t]) =>
    `<button type="button" role="radio" data-${attr}="${esc(id)}" aria-checked="${id === cur}" tabindex="${id === cur ? 0 : -1}">${esc(t)}</button>`).join('')}</div>`;
}
function wireSeg(bar, attr, onPick) {
  bar.addEventListener('click', e => {
    const b = e.target.closest('[data-' + attr + ']'); if (!b || b.getAttribute('aria-checked') === 'true') return;
    bar.querySelectorAll('[role="radio"]').forEach(x => { const on = x === b; x.setAttribute('aria-checked', String(on)); x.tabIndex = on ? 0 : -1; });
    onPick(b.dataset[attr]);
  });
  bar.addEventListener('keydown', e => {
    const all = Array.from(bar.querySelectorAll('[role="radio"]')); let i = all.indexOf(document.activeElement);
    if (i < 0) return;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') i = (i + 1) % all.length; else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') i = (i - 1 + all.length) % all.length;
    else if (e.key === 'Home') i = 0; else if (e.key === 'End') i = all.length - 1; else return;
    e.preventDefault(); all[i].focus(); all[i].click();
  });
}
const put = (el, html) => { if (el.__h !== html) { el.innerHTML = html; el.__h = html; } };
const unavailable = msg => `<div class="errstate"><div><b>Unavailable</b><br>${esc(msg)}</div></div>`;
const bytes = n => n == null ? '' : n < 1024 ? n + ' B' : n < 1048576 ? Math.round(n / 1024) + ' KB' : (n / 1048576).toFixed(1) + ' MB';

// ---------------- Live ----------------
function live(root) {
  root.innerHTML = '<div id="ev-live"></div>';
  const box = root.firstChild;
  function draw() {
    const f = store.get('feed');
    if (!f) { put(box, store.get('feedErr') ? unavailable('The status feed did not answer.') : ''); return; }
    const ev = f.events || [];
    const sec = (id, title, sub, rows) => rows.length ? `<section class="tsec" aria-labelledby="el-${id}"><div class="sechead"><h2 id="el-${id}">${esc(title)} (${rows.length})</h2><span>${esc(sub)}</span></div><div class="erows">${rows.map(eventRow).join('')}</div></section>` : '';
    const html = sec('bad', 'Problems', 'Something is down or broken', ev.filter(e => e.level === 'bad'))
      + sec('warn', 'Needs attention', 'Worth a look, nothing is down', ev.filter(e => e.level !== 'bad'))
      + (ev.length ? '<p class="muted" style="font-size:var(--fs-caption)">One row per condition. The time is when the journal first saw it. History has the full timeline.</p>'
        : `<div class="empty center">${icon('circle-check', 'xl')}<div><b>Nothing needs attention</b><br>Problems appear here while they last and move to History when they clear.</div></div>`);
    put(box, html);
  }
  draw();
  const off = [store.on('feed', draw), store.on('feedErr', draw)];
  return () => off.forEach(f => f());
}

// ---------------- History ----------------
function hrow(r) {
  const clear = r.state === 'clear', d = new Date(r.t * 1000);
  const when = d.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const word = clear ? 'Cleared' : r.state === 'open' ? '' : '';
  return `<div class="erow hrow" data-l="${esc(r.level)}" data-state="${esc(r.state)}">${statusPill(clear ? 'ok' : r.level, clear ? word : '')}
    <span class="tx">${esc(r.text)}</span><span class="chip">${esc(srcName(r.source))}</span><span class="muted when" title="${esc(d.toLocaleString())}">${esc(when)}</span></div>`;
}

export function history(root) {
  let rng = ls.get(K + 'range', '24h'), lvl = ls.get(K + 'level', 'all'), src = ls.get(K + 'source', 'all');
  if (!RANGES.some(r => r[0] === rng)) rng = '24h';
  if (!LEVELS.some(l => l[0] === lvl)) lvl = 'all';
  const known = new Set(src === 'all' ? [] : [src]);
  root.innerHTML = `<div class="tkbar evf"><div class="tabs">${seg('Severity', LEVELS, lvl, 'lvl')}</div><div class="tabs">${seg('Range', RANGES.map(r => [r[0], r[1]]), rng, 'rng')}</div>
    <label class="evsel"><span class="muted">Source</span><select id="eh-src" aria-label="Source"></select></label><span class="meta" id="eh-meta" aria-live="polite"></span></div><div id="eh-body"></div>`;
  const body = root.querySelector('#eh-body'), meta = root.querySelector('#eh-meta'), sel = root.querySelector('#eh-src');
  let w = null, eventOffset = 0, totalEvents = 0, loadingMore = false, querySince = 0, turn = 0;       // turn: the filters' newest answer; an older one is left out
  function fillSel() {
    const opts = ['all'].concat(Array.from(known).sort());
    const html = opts.map(s => `<option value="${esc(s)}"${s === src ? ' selected' : ''}>${esc(s === 'all' ? 'All sources' : srcName(s))}</option>`).join('');
    if (sel.__h !== html) { sel.innerHTML = html; sel.__h = html; }
  }
  async function load() {
    const mine = ++turn;
    loadingMore = false;
    const secs = RANGES.find(r => r[0] === rng)[2];
    querySince = Math.floor(Date.now() / 1000) - secs;
    let url = '/api/events?since=' + querySince + '&limit=500&offset=0';
    if (src !== 'all') url += '&source=' + encodeURIComponent(src);
    if (lvl !== 'all') url += '&level=' + encodeURIComponent(lvl);
    let res;
    try { res = await getJSON(url); } catch (e) { if (mine !== turn) return; meta.textContent = ''; put(body, unavailable('The event history did not answer.')); return; }
    if (mine !== turn) return;
    (res.sources || []).forEach(s => known.add(s)); fillSel();
    const rows = (res.rows || []).slice(0, HIST_CAP), total = res.total || 0;
    totalEvents = total; eventOffset = rows.length;
    meta.textContent = total ? (total > rows.length ? `Showing the newest ${rows.length} of ${total}` : `${total} ${total === 1 ? 'event' : 'events'}`) : '';
    const bad = Object.entries(res.adapters || {}).filter(([, v]) => v === null).map(([k]) => srcName(k));
    const note = bad.length ? `<p class="muted" style="font-size:var(--fs-caption)">Could not read: ${esc(bad.join(', '))}. The rest is complete.</p>` : '';
    put(body, rows.length ? `<div class="erows">${rows.map(hrow).join('')}</div>` + note
      : `<div class="empty center">${icon('circle-check', 'xl')}<div><b>No events in the last ${esc(RANGES.find(r => r[0] === rng)[1])}</b><br>Nothing matches these filters. Try a longer range or All.</div></div>` + note);
    if (totalEvents > eventOffset) body.insertAdjacentHTML('beforeend', '<div class="ev-more"><button type="button" class="btn" data-ev-more>Load more events</button></div>');
  }
  async function loadMore() {
    if (loadingMore || eventOffset >= totalEvents) return;
    loadingMore = true;
    const mine = turn;
    const button = body.querySelector('[data-ev-more]');
    if (button) { button.disabled = true; button.textContent = 'Loading…'; }
    let url = '/api/events?since=' + querySince + '&limit=500&offset=' + eventOffset;
    if (src !== 'all') url += '&source=' + encodeURIComponent(src);
    if (lvl !== 'all') url += '&level=' + encodeURIComponent(lvl);
    try {
      const res = await getJSON(url), rows = res.rows || [];
      if (mine !== turn) return;
      const list = body.querySelector('.erows');
      if (list && rows.length) list.insertAdjacentHTML('beforeend', rows.map(hrow).join(''));
      eventOffset = res.next_offset == null ? eventOffset + rows.length : res.next_offset;
      totalEvents = res.total || totalEvents;
      meta.textContent = 'Showing ' + eventOffset + ' of ' + totalEvents + ' events';
      if (eventOffset >= totalEvents && button) button.parentElement.remove();
      else if (button) { button.disabled = false; button.textContent = 'Load more events'; }
    } catch (e) {
      if (mine !== turn) return;
      if (button) { button.disabled = false; button.textContent = 'Retry loading events'; }
      meta.textContent = 'Could not load more events.';
    } finally { if (mine === turn) loadingMore = false; }
  }
  body.addEventListener('click', e => { if (e.target.closest('[data-ev-more]')) loadMore(); });
  wireSeg(root.querySelectorAll('.seg')[0], 'lvl', v => { lvl = v; ls.set(K + 'level', v); eventOffset = 0; w.refresh(); });
  wireSeg(root.querySelectorAll('.seg')[1], 'rng', v => { rng = v; ls.set(K + 'range', v); eventOffset = 0; w.refresh(); });
  sel.addEventListener('change', () => { src = sel.value; ls.set(K + 'source', src); eventOffset = 0; w.refresh(); });
  fillSel();
  w = watch(root, () => { if (eventOffset < HIST_CAP) load(); }, 30);
  return () => w.stop();
}

// ---------------- Logs ----------------
function openViewer(entry) {
  let timer = 0, liveOn = ls.get(K + 'live', true), lines = [], q = '', first = true, gone = false;
  const m = openModal({
    title: entry.label, className: 'logmodal',
    body: `<div class="logbar"><div class="inp-wrap">${icon('search')}<input class="inp" type="search" id="lv-q" placeholder="Search this log" aria-label="Search this log" autocomplete="off"></div>
      <button type="button" class="btn sm" id="lv-live" aria-pressed="${liveOn}">${icon('refresh-cw')}Live 8 s</button></div>
      <pre class="mono logview" id="lv-pre" tabindex="0" aria-label="Log text"></pre><div class="muted logmeta" id="lv-meta" aria-live="polite"></div>`,
    actions: [{ label: 'Close', primary: true }], onClose: () => { gone = true; clearInterval(timer); },
  });
  const pre = m.el.querySelector('#lv-pre'), metaEl = m.el.querySelector('#lv-meta'), qi = m.el.querySelector('#lv-q'), lb = m.el.querySelector('#lv-live');
  function draw(stick) {
    const ql = q.toLowerCase(), view = ql ? lines.filter(l => l.toLowerCase().includes(ql)) : lines;
    pre.textContent = view.length ? view.slice(-4000).join('\n') : (lines.length ? 'No line matches.' : '(empty)');
    if (stick) pre.scrollTop = pre.scrollHeight;
    return view.length;
  }
  async function load() {
    try {
      const d = await getJSON('/api/text?path=' + encodeURIComponent(entry.path));
      if (gone) return;
      const stick = first || pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 24;
      lines = String(d.text || '').split('\n'); if (lines.length && lines[lines.length - 1] === '') lines.pop();
      const n = draw(stick); first = false;
      metaEl.textContent = `${q ? n + ' of ' + lines.length : lines.length} lines · ${bytes(d.size)}${d.truncated ? ' (last 200 KB shown)' : ''} · file changed ${fmtAge(Date.now() / 1000 - d.mtime)} ago`;
    } catch (e) { if (!gone) { pre.textContent = 'Could not read this log: ' + e.message; metaEl.textContent = ''; } }
  }
  function arm() { clearInterval(timer); if (liveOn) timer = setInterval(() => { if (!document.hidden) load(); }, 8000); }
  qi.addEventListener('input', () => { q = qi.value; const n = draw(false); metaEl.textContent = q ? `${n} of ${lines.length} lines match` : `${lines.length} lines`; });
  lb.addEventListener('click', () => { liveOn = !liveOn; ls.set(K + 'live', liveOn); lb.setAttribute('aria-pressed', String(liveOn)); arm(); });
  load(); arm();
  return m;
}

export function logs(root) {
  let scope = ls.get(K + 'scope', 'all'), data = null, viewer = null;
  root.innerHTML = '<div class="tkbar"><div class="tabs" id="lg-scopes"></div><span class="meta" id="lg-meta" aria-live="polite"></span></div><div id="lg-body">' + skeleton(4) + '</div>';
  const bar = root.querySelector('#lg-scopes'), body = root.querySelector('#lg-body'), meta = root.querySelector('#lg-meta');
  let w = null;
  function draw() {
    if (!data) return;
    const scopes = ['all'].concat(data.scopes || []);
    if (!scopes.includes(scope)) scope = 'all';
    const sk = scopes.join('|');
    if (bar.__k !== sk) {                       // built once per scope list, so a pick (or an arrow key) never drops keyboard focus
      bar.innerHTML = seg('Filter by scope', scopes.map(s => [s, s === 'all' ? 'All' : s]), scope, 'scope'); bar.__k = sk;
      wireSeg(bar.firstChild, 'scope', v => { scope = v; ls.set(K + 'scope', v); draw(); });
    }
    const list = (data.logs || []).filter(l => scope === 'all' || l.scope === scope);
    meta.textContent = `${list.length} ${list.length === 1 ? 'log' : 'logs'}`;
    const rows = list.map(l => `<button type="button" class="erow lrow" data-log="${esc(l.id)}"${l.readable ? '' : ' disabled'} aria-label="${esc(l.label)}${l.readable ? '' : ', not viewable'}">
      <span class="ico">${icon('file-text')}</span><span class="tx">${esc(l.label)}</span><span class="chip">${esc(l.scope)}</span>
      <span class="muted when">${l.exists ? esc(bytes(l.size)) + ' · ' + esc(fmtAge(Date.now() / 1000 - l.mtime)) + ' ago' : 'not created yet'}</span></button>`).join('');
    const emptyNote = scope !== 'all' && !list.length ? ((data.empty_scopes || {})[scope] || 'No logs are registered for this scope.') : '';
    const foot = scope === 'all' ? Object.entries(data.empty_scopes || {}).map(([s, t]) => `<p class="muted" style="font-size:var(--fs-caption)"><b>${esc(s)}:</b> ${esc(t)}</p>`).join('') : '';
    put(body, (rows ? `<div class="erows">${rows}</div>` : `<div class="empty center">${icon('file-text', 'xl')}<div><b>No logs here</b><br>${esc(emptyNote)}</div></div>`) + foot);
  }
  body.addEventListener('click', e => {
    const b = e.target.closest('[data-log]'); if (!b || b.disabled || !data) return;
    const l = data.logs.find(x => x.id === b.dataset.log); if (l) viewer = openViewer(l);
  });
  async function load() {
    try { data = await getJSON('/api/logs'); draw(); } catch (e) { put(body, unavailable('The log list did not answer.')); }
  }
  w = watch(root, load, 60);
  return () => { w.stop(); if (viewer) viewer.close(); };
}

export function mount(root, { tab }) {
  const t = { live, history, logs }[tab] ? tab : 'live';
  return { live, history, logs }[t](root);
}
