// overview.js - Today, the landing page (dashboard redesign, 21 Nov 2026; replaces the panel-era Overview).
// It answers, in this order: is my music up and safe (verdict), what needs me (alerts by consequence, then my backlog), is my data
// protected (Safety, passing checks included), is the music work paying off (Music), how is the machine (Server), what is running.
// Every figure comes from /api/feed or a panel's own data and keeps a data-src tooltip; nothing is invented. No write control here.
import { esc, clock } from '../util.js';
import { store, prefs } from '../store.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { lineHtml } from '../blocks/line.js';
import { hydrate } from '../blocks/hydrate.js';
import { tierList } from '../blocks/events.js';
import { mount as mountTodo } from './todo.js';
import { tabsFor } from '../pages.js';
import { section, bodyOf, subOf, put, text, num, pct, plural, dur, ago, unavailable, checkRow, watchPanel, waiting, tickWaits } from '../ui/sections.js';

const metric = (f, k) => { const m = f && f.metrics && f.metrics[k]; return m && m.value !== undefined ? m.value : null; };
const src = (k, what) => ` data-src="${esc(k)}" title="Source: ${esc(what)}"`;
const isLabTask = t => /workbench|lab/.test(String(t.link || ''));

/* ---------- verdict ---------- */
function verdict(f) {
  const h = f.health || {}, tiers = h.tiers || {}, navUp = metric(f, 'nav_up');
  const stuck = (f.tasks || []).filter(t => t.state === 'stale' && !isLabTask(t)).length;
  const bits = [];
  if (tiers.data) bits.push(tiers.data + ' ' + plural(tiers.data, 'risk to your data', 'risks to your data'));
  if (tiers.down) bits.push(tiers.down + ' ' + plural(tiers.down, 'thing not answering', 'things not answering'));
  if (tiers.attention) bits.push(tiers.attention + ' ' + plural(tiers.attention, 'thing worth a look', 'things worth a look'));
  if (stuck) bits.push(stuck + ' ' + plural(stuck, 'job stuck', 'jobs stuck'));
  const music = navUp === false ? 'Music is down.' : navUp ? 'Music is up' : 'Music status unknown';
  let line, state;
  if (navUp === false) { line = music + (bits.length ? ' Also: ' + bits.join(', ') + '.' : ''); state = 'bad'; }
  else if (!bits.length) { line = music + ' and everything is safe.'; state = 'ok'; }
  else { line = music + ' · ' + bits.join(' · '); state = tiers.data || tiers.down ? 'warn' : 'info'; }
  return { line, state };
}

function facts(f) {
  const out = [];
  const ms = metric(f, 'nav_ms'), up = metric(f, 'uptime_s'), st = metric(f, 'starts_24h');
  if (ms != null) out.push(`<span${src('feed.metrics.nav_ms', 'navidrome panel')}>Navidrome answers in ${ms} ms</span>`);
  if (st != null) out.push(`<span${src('feed.metrics.starts_24h', 'navidrome panel')}>${num(st)} ${plural(st, 'track start', 'track starts')} today</span>`);
  if (up != null) out.push(`<span${src('feed.metrics.uptime_s', 'serverhealth panel')}>server up ${esc(dur(up))}</span>`);
  return out.join('<span class="sep" aria-hidden="true">·</span>');
}

/* ---------- needs you ---------- */
function todoRow(i) {
  const p = i.priority != null ? `<span class="prio" data-p="${i.priority <= 2 ? 'hi' : 'lo'}">P${esc(i.priority)}</span>` : '';
  return `<a class="todo-mini" href="#/overview/todo" title="${esc(i.title)}">${p}${i.code ? `<span class="code">${esc(i.code)}</span>` : ''}
    <span class="tt"><b>${esc(i.title)}</b>${i.short ? `<span>${esc(i.short)}</span>` : ''}</span></a>`;
}
function needsHtml(f, todo, hasTodo = true) {
  const alerts = tierList(f.events || [], { max: 4 });
  const you = todo ? todo.items.filter(i => i.status === 'waiting-you') : [];
  const ready = todo ? todo.counts.ready || 0 : 0;
  const alertPart = alerts || `<div class="calm">${icon('circle-check')}<span>No alerts. Nothing is down and no data is at risk.</span></div>`;
  if (!hasTodo) return `<div class="needs">${alertPart}</div>`;
  let todoPart;
  if (!todo) todoPart = waiting('Loading your backlog');
  else if (!you.length) todoPart = `<div class="calm">${icon('circle-check')}<span>Nothing is waiting for you${ready ? '; ' + ready + ' ' + plural(ready, 'item is', 'items are') + ' ready for Claude' : ''}.</span></div>`;
  else todoPart = `<div class="todo-minis">${you.slice(0, 3).map(todoRow).join('')}</div>`;
  const youHead = `<div class="tgrp-h"><b>Your move</b><span>${todo ? you.length + ' waiting for you' + (ready ? ' · ' + ready + ' ready for Claude' : '') : ''}</span><a class="more" href="#/overview/todo">Open To do ${icon('arrow-right')}</a></div>`;
  return `<div class="needs">${alertPart}<div class="tgrp">${youHead}${todoPart}</div></div>`;
}

/* ---------- safety ---------- */
const SAFE_ORDER = ['stability', 'feed:nd-backup', 'feed:cloud-backup', 'feed:drive-upload', 'disks', 'feed:tasks', 'feed:poller', 'feed:receiver', 'feed:deps'];
function safetyHtml(f) {
  const rows = (metric(f, 'safety_checks') || []).slice();
  const disks = metric(f, 'disks') || {}, low = metric(f, 'disk_low_gb') || {};
  const dl = Object.entries(disks).filter(([, d]) => d);
  if (dl.length) {
    const lowOnes = dl.filter(([k, d]) => low[k] && d.free_gb < low[k]);
    rows.push({ key: 'disks', name: 'Disk space', level: lowOnes.length ? 'warn' : 'ok',
      text: dl.map(([k, d]) => `${k}: ${Math.round(d.free_gb)} GB free`).join(' · ') });
  }
  if (!rows.length) return waiting('Waiting for the first safety check');
  rows.sort((a, b) => (SAFE_ORDER.indexOf(a.key) + 99) % 99 - (SAFE_ORDER.indexOf(b.key) + 99) % 99);
  const okN = rows.filter(r => r.level === 'ok').length;
  return `<div class="cks">${rows.map(r => checkRow(r, '#/system/backups')).join('')}</div>
    <p class="sx-foot">${okN} of ${rows.length} checks pass. Passing checks are shown on purpose: no alert is not the same as safe.</p>`;
}

/* ---------- music ---------- */
function bars14(days) {
  const d = (days || []).slice(-14);
  if (!d.length) return '';
  const max = Math.max(1, ...d.map(x => x[1] || 0));
  return `<div class="mini-bars" role="img" aria-label="Plays per day, last ${d.length} days: ${esc(d.map(x => x[1]).join(', '))}">${d.map(([day, n, est], k) =>
    `<i style="--k:${k};height:${Math.max(4, Math.round((100 * (n || 0)) / max))}%"${est ? ' data-est="1"' : ''} title="${esc(day)}: ${n}${est ? ' (estimate, server was off)' : ''}"></i>`).join('')}</div>`;
}
function musicHtml(m) {
  const L = m.listening, N = m.now, P = m.pipeline, R = m.review, C = m.covers;
  if (!L && !N && !P) return waiting('Loading listening and library');
  const parts = [];
  if (N && N.now && N.now.title) {
    const n = N.now, playing = n.state === 'playing';
    parts.push(`<a class="np-line" href="#/listening">${icon(playing ? 'play' : 'music')}<span><b>${esc(n.title)}</b> <span class="muted">${esc(n.artist || '')}</span></span><span class="muted">${playing ? 'playing now' : 'last played ' + esc(ago(Date.now() / 1000 - n.started))}</span></a>`);
  }
  if (L) {
    const sr = L.skip_rate != null ? Math.round(L.skip_rate * 100) + '%' : 'n/a';
    parts.push(`<div class="kpis">
      <div class="kpi"${src('listening.data.last7', 'listening panel')}><b>${num(L.last7)}</b><span>plays, last 7 days</span></div>
      <div class="kpi"${src('listening.data.skip_rate', 'listening panel')}><b>${sr}</b><span>skip rate</span><i>${num(L.skipped)} of ${num(L.starts)} starts</i></div>
      <div class="kpi"${src('listening.data.never_played', 'listening panel')}><b>${pct(L.never_played, L.songs)}</b><span>never played</span><i>${num(L.never_played)} of ${num(L.songs)} songs</i></div>
      <div class="kpi"${src('listening.data.distinct', 'listening panel')}><b>${num(L.distinct)}</b><span>different songs played</span></div></div>`);
    parts.push(`<div class="mini-h"><span>Plays per day, last 14 days</span>${(L.days || []).slice(-14).some(x => x[2]) ? '<span class="muted">pale bars are estimates (server off)</span>' : ''}</div>${bars14(L.days)}`);
  }
  const prog = [];
  if (P) {
    const ver = (P.artist_tiers || {}).verified || 0;
    prog.push(['Genres current', P.current, P.verdicts, 'pipeline.data.current']);
    prog.push(['Artists verified', ver, P.evidence_songs, 'pipeline.data.artist_tiers']);
    prog.push(['Loudness measured', P.rg_measured, P.library, 'pipeline.data.rg_measured']);
  }
  if (C && C.made != null) prog.push(['Square covers made', C.made, (C.made || 0) + (C.to_outpaint || 0), 'covers.data.made']);
  if (R && R.applied != null && R.approved) prog.push(['Covers in the MP3s', R.applied, R.approved, 'review.data.applied']);
  if (prog.length) {
    parts.push(`<div class="mini-h"><span>Library work</span><a class="more" href="#/library">Open Library ${icon('arrow-right')}</a></div><div class="progs">${prog.map(([l, a, b, s]) => {
      const p = b ? Math.min(100, Math.round((100 * (a || 0)) / b)) : 0;
      // 23 Nov 2026 (UI-05): when the done count passes the total (covers applied before the review queue counted them), say so instead of "1,085 of 870"
      const over = b && (a || 0) > b;
      return `<div class="prog"${src(s, s.split('.')[0] + ' panel')}><span class="pl">${esc(l)}</span><span class="pb"><u style="width:${p}%"></u></span><span class="pv">${b ? p + '%' : 'n/a'}</span><i>${over ? num(a) + ' done (more than the ' + num(b) + ' counted)' : num(a) + ' of ' + num(b)}</i></div>`;
    }).join('')}</div>`);
  }
  return parts.join('');
}

/* ---------- server ---------- */
function serverHtml(f) {
  const svc = (f.services || []).filter(s => s.tone !== 'muted');
  const downs = svc.filter(s => s.state !== 'up');
  const ct = metric(f, 'containers') || {};
  const cpu = metric(f, 'cpu_pct'), ram = metric(f, 'ram_pct'), t = metric(f, 'temp_max_c'), w = metric(f, 'cpu_package_w');
  const q = metric(f, 'immich_queue') || {}, busy = (q.active || 0) + (q.waiting || 0);
  const lsState = metric(f, 'laptop_state');
  const svcLine = downs.length
    ? `<div class="svc-bad">${downs.map(s => `<span class="pill bad">${icon('triangle-alert')}${esc(s.name)} ${esc(s.state)}</span>`).join('')}</div>`
    : `<p class="calm-line"${src('feed.services', 'serverhealth panel, port checks')}>${icon('circle-check')}All ${svc.length} services answer${ct.total ? ` · ${ct.up}/${ct.total} containers up` : ''}</p>`;
  const chips = [
    cpu != null ? `CPU ${Math.round(cpu)}%` : '', ram != null ? `RAM ${Math.round(ram)}%` : '',
    t != null ? `hottest ${Math.round(t)}°C` : '', w != null ? `${Math.round(w)} W` : '',
  ].filter(Boolean).map(x => `<span class="chip">${esc(x)}</span>`).join('');
  // 8 Dec 2026 (PRE-12/PRE-13): no Immich or no Worker set up on this install: say nothing about them
  const imm = metric(f, 'immich_up') == null ? '' : metric(f, 'immich_up') === false ? '<span class="pill bad">Immich down</span>'
    : `<a class="sub-line" href="#/photos">${icon('image')}<span>Immich: ${num(metric(f, 'immich_photos'))} photos · ${busy ? busy + ' jobs queued' : 'queues idle'}${q.failed ? ' · ' + q.failed + ' failed' : ''}</span></a>`;
  const lap = lsState && lsState !== 'none' ? `<span class="muted sub-line">${icon('laptop')}Laptop ${esc(lsState === 'on' ? 'on' : lsState === 'off' ? 'switched off' : 'not reachable')}</span>` : '';
  return `${svcLine}<div class="chips">${chips}</div>${imm}${lap}`;
}

/* ---------- running ---------- */
function runningHtml(f) {
  const sched = {};
  (metric(f, 'scheduled_tasks') || []).forEach(s => { sched[s.name] = s; });
  const all = f.tasks || [];
  const run = all.filter(t => t.state === 'running' || t.state === 'waiting');
  const stuck = all.filter(t => t.state === 'stale' && !isLabTask(t)), labStuck = all.filter(t => t.state === 'stale' && isLabTask(t));
  const row = t => {
    const s = sched[t.title];
    // 23 Nov 2026 (UI-05): a long-running task (Now Playing poll, receiver) says how long its process has run, so it is not
    // read as a second "start" next to Safety's "last song start seen" (feedhealth feed:poller)
    const beat = t.state === 'stale' ? 'no update for ' + dur(t.age)
      : s && s.last ? (s.state === 'Running' && s.next === '-' ? 'process running for ' + String(s.last).replace(/ ago$/, '') : 'started ' + s.last)
      : t.age != null ? 'updated ' + ago(t.age) : '';
    const prog = t.pct != null ? `<span class="pb"><u style="width:${t.pct}%"></u></span><span class="muted">${esc(t.done)} of ${esc(t.total)}</span>` : '';
    return `<a class="job" href="${esc(t.link || '#/system/jobs')}" data-state="${esc(t.state)}"><span class="dot" data-s="${t.state === 'stale' ? 'warn' : 'run'}" aria-hidden="true"></span>
      <b>${esc(t.title)}</b>${prog}<span class="muted">${esc(beat)}</span>${t.state === 'stale' ? '<span class="tag">Stuck</span>' : ''}</a>`;
  };
  if (!run.length && !stuck.length) return `<p class="calm-line">${icon('circle-check')}Nothing running right now.${labStuck.length ? ` <a href="#/project/lab">${labStuck.length} Lab ${plural(labStuck.length, 'job', 'jobs')} stuck</a>` : ''}</p>`;
  return `<div class="jobs">${stuck.map(row).join('')}${run.map(row).join('')}</div>${labStuck.length ? `<p class="sx-foot"><a href="#/project/lab">${labStuck.length} Lab ${plural(labStuck.length, 'job has', 'jobs have')} stopped updating</a> (not counted above).</p>` : ''}`;
}

/* ---------- page ---------- */
export function mount(root, ctx = {}) {
  if (ctx.tab === 'todo') return mountTodo(root, ctx);   // Home > To do (8 Dec 2026: the To do page became a Home tab)
  const spec = { source: { history: ['cpu', 'ram_pct'], ranges: ['24h', '7d'] }, names: { cpu: 'CPU', ram_pct: 'RAM' }, unit: '%' };
  root.innerHTML = `<div class="td-verdict" id="td-v" data-s="off" aria-live="polite"><h2 id="td-line">Checking status...</h2><p class="td-facts" id="td-facts"></p><span class="td-meta" id="td-meta"></span></div>
    <div class="td">
      ${section({ id: 'needs', ic: 'bell', title: 'Needs you', sub: 'alerts by consequence, then your backlog', cls: 'a-needs', body: waiting('Checking status') })}
      ${section({ id: 'safety', ic: 'shield', title: 'Safety', sub: 'backups, disks, hardware', cls: 'a-safety', body: waiting('Checking') })}
      ${section({ id: 'music', ic: 'headphones', title: 'Music', sub: 'listening and library work', cls: 'a-music', body: waiting('Loading') })}
      ${section({ id: 'server', ic: 'server', title: 'Server', sub: '', cls: 'a-server', body: `<div id="td-srv">${waiting('Checking')}</div>${lineHtml(spec)}<a class="more" href="#/system/machines">Open System ${icon('arrow-right')}</a>` })}
      ${section({ id: 'running', ic: 'activity', title: 'Running now', sub: '', cls: 'a-running', body: waiting('Checking') })}
    </div>
    <p class="td-tooling" id="td-tool"></p>`;
  hydrate(root);
  const hidden = prefs.overview();
  ['needs', 'safety', 'music', 'server', 'running'].forEach(k => { const s = root.querySelector('#sx-' + k); if (s) s.hidden = hidden[k] === false; });
  const $ = id => root.querySelector('#' + id);
  const music = { listening: null, now: null, pipeline: null, review: null, covers: null };
  let todo = null;
  // 8 Dec 2026 (PRE-10): the Admin tab hides To do (the owner's backlog); then Today neither asks for its data nor links to it
  const hasTodo = tabsFor('overview').some(t => t.id === 'todo');

  function draw() {
    const f = store.get('feed'), err = store.get('feedErr');
    if (!f) {
      text($('td-line'), err ? 'Status unavailable.' : 'Checking status...');
      text($('td-meta'), err ? 'The status feed did not answer; retrying.' : '');
      if (err) ['needs', 'safety', 'running'].forEach(id => put(bodyOf(root, id), unavailable('The status feed did not answer.')));
      return;
    }
    const v = verdict(f);
    $('td-v').dataset.s = v.state;
    text($('td-line'), v.line);
    put($('td-facts'), facts(f));
    text($('td-meta'), 'Updated ' + clock(f.t) + (f.age > 30 ? ' (' + dur(f.age) + ' old)' : '') + (f.refreshing ? ' · refreshing' : ''));
    put(bodyOf(root, 'needs'), needsHtml(f, todo, hasTodo));
    put(bodyOf(root, 'safety'), safetyHtml(f));
    put($('td-srv'), serverHtml(f));
    text(subOf(root, 'server'), 'up ' + dur(metric(f, 'uptime_s')));
    put(bodyOf(root, 'running'), runningHtml(f));
    const run = (f.tasks || []).filter(t => t.state === 'running').length;
    text(subOf(root, 'running'), run ? run + ' running' : '');
    const tool = (f.health || {}).tooling || 0;
    put($('td-tool'), tool ? `<a href="#/system/health">${icon('flask-conical')}${tool} dashboard and Lab ${plural(tool, 'notice', 'notices')}</a> <span>kept out of the count above</span>` : '');
  }
  const drawMusic = () => put(bodyOf(root, 'music'), musicHtml({ listening: music.listening, now: music.now, pipeline: music.pipeline, review: music.review, covers: music.covers }));

  const watchers = [
    hasTodo ? watchPanel(bodyOf(root, 'needs'), 'next', 60, r => { todo = r && r.data ? r.data : { items: [], counts: {} }; draw(); }, () => { todo = { items: [], counts: {} }; draw(); }) : null,
    watchPanel(bodyOf(root, 'music'), 'listening', 120, r => { music.listening = r && r.data; drawMusic(); }),
    watchPanel(bodyOf(root, 'music'), 'listening_now', 30, r => { music.now = r && r.data; drawMusic(); }),
    watchPanel(bodyOf(root, 'music'), 'pipeline', 300, r => { music.pipeline = r && r.data; drawMusic(); }),
    watchPanel(bodyOf(root, 'music'), 'review', 120, r => { music.review = r && r.data; drawMusic(); }),
    watchPanel(bodyOf(root, 'music'), 'covers', 300, r => { music.covers = r && r.data; drawMusic(); }),
  ];
  draw();
  const stopWaits = tickWaits(root);
  const off = [store.on('feed', draw), store.on('feedErr', draw)];
  return () => { off.forEach(x => x()); watchers.forEach(w => w && w.stop()); stopWaits(); };
}
