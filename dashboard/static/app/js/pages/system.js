// system.js - System (dashboard redesign, 21 Nov 2026). One page for the machine and its upkeep, in tabs:
//   Health   open alerts grouped by consequence (data at risk, not answering, worth a look; dashboard and Lab notices last), and history
//   Jobs     what is running, stuck or finished, with the time each one last reported, plus every scheduled task
//   Machines the server (load, temperatures, power, disks, services, containers) and the laptop
//   Backups  every safety check, passing ones included, and how to restore
//   Logs     the log registry and viewer (unchanged from the Events page)
//   Camera   the security camera widget
// Replaces the Server, Tasks and Events pages. Figures come from /api/feed and the owning panels; the page computes nothing new.
import { esc } from '../util.js';
import { store, ls } from '../store.js';
import { icon } from '../ui/icon.js';
import { lineHtml } from '../blocks/line.js';
import { hydrate } from '../blocks/hydrate.js';
import { tierList, TIER } from '../blocks/events.js';
import { history, logs } from './events.js';
import { section, bodyOf, subOf, put, text, num, plural, dur, ago, unavailable, pick, block, blockTitled, checkRow, statList, watchPanel, waiting, tickWaits, seg, wireSeg, freshness, metaOf } from '../ui/sections.js';

const metric = (f, k) => { const m = f && f.metrics && f.metrics[k]; return m && m.value !== undefined ? m.value : null; };
const isLabTask = t => /workbench|lab/.test(String(t.link || ''));
const feedWatch = (draw) => { draw(); const off = [store.on('feed', draw), store.on('feedErr', draw)]; return () => off.forEach(x => x()); };
const noFeed = () => (store.get('feedErr') ? unavailable('The status feed did not answer.') : waiting('Checking'));

/* ---------------- Health ---------------- */
function health(root) {
  let view = ls.get('navdash.ui.health.view', 'now');
  root.innerHTML = `<div class="tkbar"><div class="tabs" id="hv"></div><span class="meta" id="h-meta" aria-live="polite"></span></div><div id="h-body"></div>`;
  const bar = root.querySelector('#hv'), body = root.querySelector('#h-body'), meta = root.querySelector('#h-meta');
  bar.innerHTML = seg('View', [['now', 'Open now'], ['history', 'History']], view, 'hv');
  let stop = null;
  function showNow() {
    body.innerHTML = '<div id="h-now"></div>';
    const box = body.firstChild;
    return feedWatch(() => {
      const f = store.get('feed');
      if (!f) { put(box, noFeed()); return; }
      const ev = f.events || [], real = ev.filter(e => e.tier !== 'tooling'), tool = ev.filter(e => e.tier === 'tooling');
      text(meta, real.length ? real.length + ' open · ' + tool.length + ' dashboard and Lab' : tool.length ? 'Nothing open · ' + tool.length + ' dashboard and Lab' : 'Nothing open');
      const main = real.length ? tierList(ev) : `<div class="calm big">${icon('circle-check', 'lg')}<span><b>Nothing needs attention.</b> No data at risk, nothing down.</span></div>`;
      const tl = tool.length ? `<details class="tooling"${ls.get('navdash.ui.health.tool', false) ? ' open' : ''}><summary>${esc(TIER.tooling[0])} (${tool.length}) <span class="muted">${esc(TIER.tooling[1])}</span></summary>${tierList(ev, { tiers: ['tooling'] })}</details>` : '';
      put(box, `<section class="card sx">${main}${tl}<p class="sx-foot">One row per condition; the age is when it was first seen. When a condition clears it moves to History.</p></section>`);
    });
  }
  function show() {
    if (stop) stop();
    text(meta, '');
    stop = view === 'history' ? history(body) : showNow();
  }
  wireSeg(bar.firstChild, 'hv', v => { view = v; ls.set('navdash.ui.health.view', v); show(); });
  body.addEventListener('toggle', e => { if (e.target.matches && e.target.matches('details.tooling')) ls.set('navdash.ui.health.tool', e.target.open); }, true);
  show();
  return () => { if (stop) stop(); };
}

/* ---------------- Jobs ---------------- */
function jobRow(t, sched) {
  const s = sched[t.title];
  const beat = t.state === 'stale' ? 'no update for ' + dur(t.age) : t.state === 'done' ? 'finished' : s && s.last ? 'started ' + s.last : t.age != null ? 'updated ' + ago(t.age) : '';
  const prog = t.pct != null ? `<span class="pb"><u style="width:${t.pct}%"></u></span><span class="muted">${esc(t.done)} of ${esc(t.total)}${t.eta ? ' · ETA ' + esc(t.eta) : ''}</span>` : '<span></span><span></span>';
  const tag = t.state === 'stale' ? '<span class="tag">Stuck</span>' : t.state === 'waiting' ? '<span class="tag">Queued</span>' : t.state === 'done' ? '<span class="tag">Done</span>' : '';
  return `<a class="job wide" href="${esc(t.link || '#/system/jobs')}" data-state="${esc(t.state)}"><span class="dot" data-s="${t.state === 'stale' ? 'warn' : t.state === 'done' ? 'ok' : 'run'}" aria-hidden="true"></span>
    <span class="tt"><b>${esc(t.title)}</b><span class="muted">${esc(t.detail || '')}</span></span>${prog}<span class="muted">${esc(beat)}</span>${tag}</a>`;
}
function jobs(root) {
  root.innerHTML = `<div class="sys-grid">${section({ id: 'jobs', ic: 'activity', title: 'Jobs', sub: 'running, stuck and finished work', cls: 'full', body: waiting('Checking') })}
    ${section({ id: 'sched', ic: 'clock', title: 'Scheduled tasks', sub: 'Windows Task Scheduler, project tasks only', cls: 'full', body: waiting('Reading Task Scheduler') })}</div>`;
  const stopW = tickWaits(root);
  const stop = feedWatch(() => {
    const f = store.get('feed');
    if (!f) { put(bodyOf(root, 'jobs'), noFeed()); return; }
    const sched = {}, list = metric(f, 'scheduled_tasks') || [];
    list.forEach(s => { sched[s.name] = s; });
    const all = f.tasks || [];
    const grp = (title, sub, rows) => rows.length ? `<div class="tgrp"><div class="tgrp-h"><b>${esc(title)} (${rows.length})</b><span>${esc(sub)}</span></div><div class="jobs">${rows.map(t => jobRow(t, sched)).join('')}</div></div>` : '';
    const html = grp('Stuck', 'says it is running, but has stopped reporting', all.filter(t => t.state === 'stale' && !isLabTask(t)))
      + grp('Running', 'reporting normally', all.filter(t => t.state === 'running'))
      + grp('Queued', 'not started yet', all.filter(t => t.state === 'waiting'))
      + grp('Finished', 'in the last 24 hours', all.filter(t => t.state === 'done'))
      + grp('Lab jobs not updating', 'experiments; not counted anywhere else', all.filter(t => t.state === 'stale' && isLabTask(t)));
    put(bodyOf(root, 'jobs'), html || `<p class="calm-line">${icon('circle-check')}Nothing running right now.</p>`);
    if (!list.length) { put(bodyOf(root, 'sched'), waiting('Reading Task Scheduler')); return; }
    const ok = list.filter(s => s.tone === 'ok').length;
    text(subOf(root, 'sched'), ok + ' of ' + list.length + ' last runs fine');
    const lv = s => (s.tone === 'bad' ? 'bad' : s.tone === 'warn' ? 'warn' : s.result === 'running' ? 'run' : s.tone === 'ok' ? 'ok' : 'off');
    put(bodyOf(root, 'sched'), `<div class="tw"><table class="sched"><thead><tr><th>Task</th><th>Last result</th><th>Last run</th><th>Next run</th></tr></thead><tbody>${list.map(s =>
      `<tr data-l="${lv(s)}"><td data-h="Task"><span class="dot" data-s="${lv(s)}" aria-hidden="true"></span> ${esc(s.name)}${s.state === 'Disabled' ? ' <span class="tag">Disabled</span>' : ''}</td><td data-h="Last result">${esc(s.result)}</td><td data-h="Last run">${esc(s.last)}</td><td data-h="Next run">${esc(s.next)}</td></tr>`).join('')}</tbody></table></div>`);
  });
  return () => { stop(); stopW(); };
}

/* ---------------- Machines ---------------- */
function machines(root) {
  const cpuSpec = { source: { history: ['cpu', 'ram_pct'], ranges: ['24h', '7d', '14d'] }, names: { cpu: 'CPU', ram_pct: 'RAM' }, unit: '%' };
  root.innerHTML = `<div class="sys-grid">
    ${section({ id: 'srv', ic: 'server', title: 'Server', sub: '', cls: 'wide', body: `<div id="m-stats">${waiting('Checking')}</div>${lineHtml(cpuSpec)}` })}
    ${section({ id: 'disks', ic: 'hard-drive', title: 'Disks', sub: 'free space against the warning floor', body: waiting('Checking') })}
    ${section({ id: 'svc', ic: 'container', title: 'Services and containers', sub: '', cls: 'wide', body: waiting('Checking') })}
    ${section({ id: 'pwr', ic: 'zap', title: 'Power and temperature', sub: '', body: waiting('Reading sensors') })}
    ${section({ id: 'lap', ic: 'laptop', title: 'Laptop', sub: 'the GPU helper', cls: 'wide', panel: 'laptop', body: waiting('Checking the laptop') })}
    ${section({ id: 'lpw', ic: 'zap', title: 'Laptop power and clocks', sub: '', body: waiting('Checking the laptop') })}
    ${section({ id: 'hist', ic: 'activity', title: 'Longer history', sub: 'free disk space over time', cls: 'full', body: waiting('Loading') })}</div>`;
  hydrate(root);
  const stopW = tickWaits(root);
  const stop = feedWatch(() => {
    const f = store.get('feed');
    if (!f) { put(root.querySelector('#m-stats'), noFeed()); return; }
    const cpu = metric(f, 'cpu_pct'), ram = metric(f, 'ram_pct'), used = metric(f, 'ram_used_gb'), tot = metric(f, 'ram_total_gb');
    text(subOf(root, 'srv'), 'up ' + dur(metric(f, 'uptime_s')));
    put(root.querySelector('#m-stats'), `<div class="kpis">
      <div class="kpi"><b>${cpu == null ? 'n/a' : Math.round(cpu) + '%'}</b><span>CPU</span></div>
      <div class="kpi"><b>${ram == null ? 'n/a' : Math.round(ram) + '%'}</b><span>RAM</span><i>${used != null ? used + ' of ' + tot + ' GB' : ''}</i></div>
      <div class="kpi"><b>${metric(f, 'temp_max_c') == null ? 'n/a' : Math.round(metric(f, 'temp_max_c')) + '°C'}</b><span>hottest sensor</span><i>${esc(metric(f, 'temp_max_name') || '')}</i></div>
      <div class="kpi"><b>${metric(f, 'cpu_package_w') == null ? 'n/a' : Math.round(metric(f, 'cpu_package_w')) + ' W'}</b><span>CPU package power</span></div></div>`);
    const disks = metric(f, 'disks') || {}, low = metric(f, 'disk_low_gb') || {};
    put(bodyOf(root, 'disks'), Object.entries(disks).filter(([, d]) => d).map(([k, d]) => {
      const warn = low[k] && d.free_gb < low[k];
      return `<div class="prog" data-l="${warn ? 'warn' : ''}"><span class="pl">${esc(k)}:</span><span class="pb"><u style="width:${Math.round(d.used_pct)}%"></u></span><span class="pv">${Math.round(d.free_gb)} GB free</span><i>${Math.round(d.used_pct)}% of ${Math.round(d.total_gb)} GB used${low[k] ? ' · warns under ' + low[k] + ' GB' : ''}</i></div>`;
    }).join('') || unavailable('No disk readings.'));
    const svc = f.services || [], ct = metric(f, 'containers') || {};
    text(subOf(root, 'svc'), svc.filter(s => s.state === 'up').length + ' of ' + svc.filter(s => s.tone !== 'muted').length + ' services up' + (ct.total ? ' · ' + ct.up + ' of ' + ct.total + ' containers' : ''));
  });
  const ws = [
    watchPanel(bodyOf(root, 'svc'), 'server_storage', 30, r => {
      const s = pick(r, 'table', 'Services'), c = pick(r, 'table', 'Docker containers');
      put(bodyOf(root, 'svc'), (s ? `<div class="mini-h"><span>Services</span></div>${block(s)}` : '') + (c ? `<div class="mini-h"><span>Docker containers</span></div>${block(c)}` : '') || unavailable('No service table.'));
    }, () => put(bodyOf(root, 'svc'), unavailable('The services check did not answer.'))),
    watchPanel(bodyOf(root, 'pwr'), 'server_power', 30, r => {
      text(subOf(root, 'pwr'), (r && r.summary) || '');
      const st = (r.blocks || []).filter(b => b.type === 'stats' && !b.legacy).map(block).join('');
      const note = pick(r, 'text');
      put(bodyOf(root, 'pwr'), st + (note ? `<p class="sx-foot">${esc(note.text)}</p>` : ''));
    }, () => put(bodyOf(root, 'pwr'), unavailable('The power sensors did not answer.'))),
    watchPanel(bodyOf(root, 'lap'), 'laptop', 30, r => {
      text(subOf(root, 'lap'), (r && r.summary) || '');
      text(metaOf(root, 'lap'), freshness(r));
      put(bodyOf(root, 'lap'), (r.blocks || []).filter(b => !b.legacy).map(blockTitled).join('') || unavailable('The laptop sent nothing.'));
    }, e => put(bodyOf(root, 'lap'), unavailable('The laptop panel did not answer (' + (e.message || 'error') + '). If it says "failed to load", the dashboard needs a restart.'))),
    watchPanel(bodyOf(root, 'lpw'), 'laptop_power', 30, r => {
      text(subOf(root, 'lpw'), (r && r.summary) || '');
      const bs = (r.blocks || []).filter(b => !b.legacy);
      const main = bs.filter(b => b.type !== 'table').map(b => (b.type === 'text' ? `<p class="sx-foot">${esc(b.text)}</p>` : block(b))).join('');
      const tbl = bs.find(b => b.type === 'table');
      put(bodyOf(root, 'lpw'), (main || unavailable('No reading.')) + (tbl ? `<details class="more-d"><summary>All laptop sensors</summary>${block(tbl)}</details>` : ''));
    }, e => put(bodyOf(root, 'lpw'), unavailable('The laptop power panel did not answer (' + (e.message || 'error') + ').'))),
    watchPanel(bodyOf(root, 'hist'), 'history', 300, r => {
      const d = pick(r, 'line', 'Free disk space');
      put(bodyOf(root, 'hist'), d ? block(d) : unavailable('No disk history yet.'));
    }),
  ];
  const lap = root.querySelector('#sx-lap');
  lap.addEventListener('refresh-card', () => { ws[2].refresh(); ws[3].refresh(); });
  return () => { stop(); stopW(); ws.forEach(w => w.stop()); };
}

/* ---------------- Backups ---------------- */
function backups(root) {
  root.innerHTML = `<div class="sys-grid">
    ${section({ id: 'checks', ic: 'shield', title: 'Safety checks', sub: 'every check, passing ones included', cls: 'wide', body: waiting('Checking') })}
    ${section({ id: 'nd', ic: 'music', title: 'Music database', sub: "Navidrome's nightly copy", body: waiting('Checking') })}
    ${section({ id: 'git', ic: 'git-branch', title: 'Project files in git', sub: '', body: waiting('Checking') })}
    ${section({ id: 'restore', ic: 'file-text', title: 'How to restore', sub: '', cls: 'full', body: `<p>The restore commands are in the header of <button type="button" class="linkish" data-path="C:\\navidrome\\cloud-backup.ps1">cloud-backup.ps1</button>; the background is in docs/PROJECT_REFERENCE.md section 4.11. The Google Drive app must stay running for backups to leave this PC.</p>` })}</div>`;
  const stopW = tickWaits(root);
  const stop = feedWatch(() => {
    const f = store.get('feed');
    if (!f) { put(bodyOf(root, 'checks'), noFeed()); return; }
    const rows = (metric(f, 'safety_checks') || []).slice();
    const disks = metric(f, 'disks') || {}, low = metric(f, 'disk_low_gb') || {};
    Object.entries(disks).filter(([, d]) => d).forEach(([k, d]) => rows.push({ name: k + ': drive', level: low[k] && d.free_gb < low[k] ? 'warn' : 'ok', text: Math.round(d.free_gb) + ' GB free' + (low[k] ? ' (warns under ' + low[k] + ' GB)' : '') }));
    const bad = rows.filter(r => r.level === 'warn' || r.level === 'bad');
    text(subOf(root, 'checks'), bad.length ? bad.length + ' of ' + rows.length + ' need a look' : 'all ' + rows.length + ' pass');
    rows.sort((a, b) => ({ bad: 0, warn: 1, info: 2, ok: 3 }[a.level] ?? 2) - ({ bad: 0, warn: 1, info: 2, ok: 3 }[b.level] ?? 2));
    put(bodyOf(root, 'checks'), rows.length ? `<div class="cks">${rows.map(r => checkRow(r)).join('')}</div>` : waiting('Waiting for the first check'));
    const age = metric(f, 'backup_age_s'), n = metric(f, 'backup_count');
    put(bodyOf(root, 'nd'), `<div class="kpis"><div class="kpi" data-tone="${age != null && age > 26 * 3600 ? 'warn' : ''}"><b>${age == null ? 'n/a' : esc(dur(age))}</b><span>since the newest copy</span><i>expected under 26 h</i></div>
      <div class="kpi"><b>${num(n)}</b><span>copies kept</span></div><div class="kpi"><b>${metric(f, 'nav_db_mb') == null ? 'n/a' : metric(f, 'nav_db_mb') + ' MB'}</b><span>database size</span></div></div>`);
  });
  const w = watchPanel(bodyOf(root, 'git'), 'git_sync', 60, r => {
    text(subOf(root, 'git'), (r && r.summary) || '');
    put(bodyOf(root, 'git'), statList(pick(r, 'stats')) + `<a class="more" href="#/project/git">Commit or pull on Project, Git ${icon('arrow-right')}</a>`);
  }, () => put(bodyOf(root, 'git'), unavailable('Git status did not answer.')));
  return () => { stop(); stopW(); w.stop(); };
}

/* ---------------- Camera ---------------- */
function camera(root) {
  root.innerHTML = `<div class="sys-grid">${section({ id: 'cam', ic: 'camera', title: 'Security camera', sub: '', cls: 'full', panel: 'camera', body: '<div data-widget="camera"></div>' })}</div>`;
  hydrate(root);
  const w = watchPanel(root, 'camera', 30, r => text(subOf(root, 'cam'), (r && r.summary) || ''));
  return () => w.stop();
}

export function mount(root, { tab }) {
  const views = { health, jobs, machines, backups, logs, camera };
  return (views[tab] || health)(root);
}
