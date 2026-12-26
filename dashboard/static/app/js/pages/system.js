// system.js - System (dashboard redesign, 21 Nov 2026). One page for the machine and its upkeep, in tabs:
//   Health   open alerts grouped by consequence (data at risk, not answering, worth a look; dashboard notices last), and history
//   Navidrome  the music server: is it up, how fast it answers, track starts and players (navidrome.js)
//   Ask      read-only questions about all of the above, answered from the dashboard's own data (widgets/ask.js, askbox.py)
//   Jobs     what is running, stuck or finished, with the time each one last reported, plus every scheduled task
//   Machines Restart and Stop Sonomill first, then the server (load, temperatures, power, disks, services, containers) and the Worker
//   Backups  every safety check, passing ones included, and how to restore
//   Logs     the log registry and viewer (unchanged from the Events page)
// Replaces the Server, Tasks and Events pages. Figures come from /api/feed and the owning panels; the page computes nothing new.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { resticNotice, getRestic } from '../ui/resticget.js';
import { store, ls } from '../store.js';
import { icon } from '../ui/icon.js';
import { lineHtml } from '../blocks/line.js';
import { hydrate } from '../blocks/hydrate.js';
import { tierList, TIER } from '../blocks/events.js';
import { history, logs } from './events.js';
import { navidrome } from './navidrome.js';
import { section, bodyOf, subOf, put, text, num, plural, dur, ago, unavailable, pick, block, blockTitled, checkRow, statList, watchPanel, waiting, tickWaits, seg, wireSeg, freshness, metaOf } from '../ui/sections.js';

const metric = (f, k) => { const m = f && f.metrics && f.metrics[k]; return m && m.value !== undefined ? m.value : null; };
const isLabTask = t => /workbench|lab/.test(String(t.link || ''));
const feedWatch = (draw) => { draw(); const off = [store.on('feed', draw), store.on('feedErr', draw)]; return () => off.forEach(x => x()); };
const noFeed = () => (store.get('feedErr') ? unavailable('The status feed did not answer.') : waiting('Checking'));

/* ---------------- Health ---------------- */
function health(root) {
  let view = ls.get('navdash.ui.health.view', 'now');
  root.innerHTML = `<div class="tkbar"><div class="tabs" id="hv"></div><span class="meta" id="h-meta" aria-live="polite"></span></div><div id="h-setup"></div><div id="h-body"></div>`;
  // 15 Dec 2026 (roadmap 44c, "red at the start"): while setup isn't done, say that some checks are expected to be red for now
  getJSON('/api/panel/setup').then(r => {
    const d = r && r.data, el = root.querySelector('#h-setup');
    if (el && d && d.summary && !d.summary.done && !(d.state && d.state.hidden)) {
      el.innerHTML = `<p class="calm h-setup">${icon('info')}<span>New install: some checks stay red until the first sync and the first night's backup. <a href="#/settings/setup">Get started</a> shows what's left.</span></p>`;
    }
  }).catch(() => {});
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
      text(meta, real.length ? real.length + ' open · ' + tool.length + ' dashboard' : tool.length ? 'Nothing open · ' + tool.length + ' dashboard' : 'Nothing open');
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
    ${section({ id: 'sched', ic: 'clock', title: 'Scheduled tasks', sub: 'scheduled jobs', cls: 'full', body: waiting('Reading the scheduled jobs') })}</div>`;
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
      + grp('Experiments not updating', 'trial jobs; not counted anywhere else', all.filter(t => t.state === 'stale' && isLabTask(t)));
    put(bodyOf(root, 'jobs'), html || `<p class="calm-line">${icon('circle-check')}Nothing running right now.</p>`);
    // 8 Dec 2026 (PRE-05): Docker, Linux and pipx installs use the built-in scheduler, not Windows Task Scheduler
    text(subOf(root, 'sched'), metric(f, 'scheduler_kind') === 'builtin' ? 'Sonomill scheduler (sonomill run)' : 'Windows Task Scheduler, project tasks only');
    const note = metric(f, 'scheduled_note');
    if (!list.length) { put(bodyOf(root, 'sched'), note ? `<p class="calm-line">${icon('info')}${esc(note)}</p>` : waiting('Reading the scheduled jobs')); return; }
    const ok = list.filter(s => s.tone === 'ok').length;
    const never = list.filter(s => s.result === 'not run yet').length;   // 26 Dec 2026: "2 of 14 fine" on a new install read as 12 failures
    text(subOf(root, 'sched'), ok + ' of ' + (list.length - never) + ' last runs fine' + (never ? ', ' + never + ' not run yet' : ''));
    const lv = s => (s.tone === 'bad' ? 'bad' : s.tone === 'warn' ? 'warn' : s.result === 'running' ? 'run' : s.tone === 'ok' ? 'ok' : 'off');
    put(bodyOf(root, 'sched'), `<div class="tw"><table class="sched"><thead><tr><th>Task</th><th>Last result</th><th>Last run</th><th>Next run</th></tr></thead><tbody>${list.map(s =>
      `<tr data-l="${lv(s)}"><td data-h="Task"><span class="dot" data-s="${lv(s)}" aria-hidden="true"></span> ${esc(s.name)}${s.state === 'Disabled' ? ' <span class="tag">Disabled</span>' : ''}</td><td data-h="Last result">${esc(s.result)}</td><td data-h="Last run">${esc(s.last)}</td><td data-h="Next run">${esc(s.next)}</td></tr>`).join('')}</tbody></table></div>`);
  });
  return () => { stop(); stopW(); };
}

/* ---------------- Machines ---------------- */
// the panel's sentences on the left, its Restart and Stop buttons on the right (under them on a phone)
export function powerHtml(r) {
  const bs = (r && r.blocks) || [], acts = bs.find(b => b.type === 'actions');
  const words = bs.filter(b => b.type !== 'actions').map(blockTitled).join('');
  return acts ? `<div class="set-split pw"><div>${words}</div>${block(acts)}</div>` : words;
}
// no Worker computer on this install: one line that says so, in place of two cards with nothing to show
const NO_WORKER = `<p class="calm-line">${icon('info')}<span>No second computer is set up. It's optional: one with a graphics card can take over the heavy AI work. <a href="#/settings/worker">Set up a Worker</a></span></p>`;
function machines(root) {
  const cpuSpec = { source: { history: ['cpu', 'ram_pct'], ranges: ['24h', '7d', '14d'] }, names: { cpu: 'CPU', ram_pct: 'RAM' }, unit: '%' };
  // 24 Dec 2026 (roadmap 86, owner): Restart and Stop are what an admin opens this page to do, so they are its first card, at any width
  root.innerHTML = `<div class="sys-grid">
    ${section({ id: 'rst', ic: 'power', title: 'Sonomill', sub: 'the dashboard, the listener page and the jobs', cls: 'full', panel: 'restart', body: waiting('Checking') })}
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
      const st = (r.blocks || []).filter(b => b.type === 'stats').map(block).join('');
      const note = pick(r, 'text');
      put(bodyOf(root, 'pwr'), st + (note ? `<p class="sx-foot">${esc(note.text)}</p>` : ''));
    }, () => put(bodyOf(root, 'pwr'), unavailable('The power sensors did not answer.'))),
    watchPanel(bodyOf(root, 'lap'), 'laptop', 30, r => {
      const none = !!(r && r.data && r.data.none);
      root.querySelector('#sx-lpw').hidden = none;
      root.querySelector('#sx-lap').classList.toggle('full', none);
      text(subOf(root, 'lap'), none ? 'the GPU helper' : (r && r.summary) || '');
      if (none) { text(metaOf(root, 'lap'), ''); put(bodyOf(root, 'lap'), NO_WORKER); return; }
      text(metaOf(root, 'lap'), freshness(r));
      put(bodyOf(root, 'lap'), (r.blocks || []).map(blockTitled).join('') || unavailable('The laptop sent nothing.'));
    }, e => put(bodyOf(root, 'lap'), unavailable('The laptop panel did not answer (' + (e.message || 'error') + '). If it says "failed to load", the dashboard needs a restart.'))),
    watchPanel(bodyOf(root, 'lpw'), 'laptop_power', 30, r => {
      text(subOf(root, 'lpw'), (r && r.summary) || '');
      const bs = r.blocks || [];
      const main = bs.filter(b => b.type !== 'table').map(b => (b.type === 'text' ? `<p class="sx-foot">${esc(b.text)}</p>` : block(b))).join('');
      const tbl = bs.find(b => b.type === 'table');
      put(bodyOf(root, 'lpw'), (main || unavailable('No reading.')) + (tbl ? `<details class="more-d"><summary>All laptop sensors</summary>${block(tbl)}</details>` : ''));
    }, e => put(bodyOf(root, 'lpw'), unavailable('The laptop power panel did not answer (' + (e.message || 'error') + ').'))),
    watchPanel(bodyOf(root, 'hist'), 'history', 300, r => {
      const d = pick(r, 'line', 'Free disk space');
      put(bodyOf(root, 'hist'), d ? block(d) : unavailable('No disk history yet.'));
    }),
    // 20 Dec 2026 (roadmap 64): Restart Sonomill through whatever started it (panels/restart.py), asked first
    watchPanel(bodyOf(root, 'rst'), 'restart', 30, r => {
      put(bodyOf(root, 'rst'), powerHtml(r) || unavailable('No answer.'));
    }, () => put(bodyOf(root, 'rst'), unavailable('The restart check did not answer.'))),
  ];
  const lap = root.querySelector('#sx-lap');
  lap.addEventListener('refresh-card', () => { ws[2].refresh(); ws[3].refresh(); });
  return () => { stop(); stopW(); ws.forEach(w => w.stop()); };
}

/* ---------------- Backups ---------------- */
// 2 Dec 2026: Sonomill's own backup (backup.py, restic) replaces the owner-only Google Drive notes. 14 Dec 2026: the owner's
// personal git sync card was removed (it was never part of Sonomill).
function sonoBackup(b) {
  if (!b) return waiting('Checking');
  if (b.error) return unavailable('The backup status could not be read: ' + b.error);
  const where = `<p class="muted">Saved to ${esc(b.repository || 'not set')}.${b.local_only ? ' That copy is on this computer only, so it does not survive a dead disk: add an off-site location under Settings, Services and keys, Backup location.' : ''}</p>`;
  if (b.off) return `<div class="calm bad">${icon('triangle-alert', 'lg')}<span><b>Backups are switched off</b> in config.json (backup.enabled).</span></div>`;
  if (!b.restic) return resticNotice(b.restic_get) + where;
  if (!b.ran) return `<div class="calm">${icon('clock', 'lg')}<span><b>No backup yet.</b> The first one runs by itself tonight.</span></div>` + BACK_UP_NOW + where;
  const size = n => n == null ? 'n/a' : n >= 1e9 ? (n / 1e9).toFixed(1) + ' GB' : (n / 1e6).toFixed(1) + ' MB';
  const items = [
    { label: 'Last run', value: b.ok ? 'OK' : 'Failed', sub: (b.ts || '').replace('T', ' ') + (b.ok ? '' : ': ' + (b.message || '')) },
    { label: 'Snapshots kept', value: b.snapshots == null ? 'n/a' : String(b.snapshots), sub: 'how many: Settings, Storage and backups' },
    { label: 'Size of the last run', value: size(b.total_bytes), sub: (b.files == null ? '' : num(b.files) + ' files, ') + size(b.added_bytes) + ' new' },
    { label: 'What is saved', value: ['settings and logins', 'play history', 'Navidrome database'].concat(b.covers ? ['covers'] : [], b.music ? ['music'] : []).join(', ') },
  ];
  if (b.checked) items.push({ label: 'Weekly check', value: b.check_ok ? 'OK' : 'Problem found', sub: b.checked.replace('T', ' ') });
  return statList({ items }) + (b.ok ? '' : BACK_UP_NOW) + where;
}
const BACK_UP_NOW = '<div class="cs-actions"><button type="button" class="btn" data-back-up>Back up now</button></div>';
function backups(root) {
  root.innerHTML = `<div class="sys-grid">
    ${section({ id: 'checks', ic: 'shield', title: 'Safety checks', sub: 'every check, passing ones included', cls: 'wide', body: waiting('Checking') })}
    ${section({ id: 'sono', ic: 'hard-drive', title: 'Sonomill backup', sub: 'settings, play history, database and covers, every night', body: waiting('Checking') })}
    ${section({ id: 'nd', ic: 'music', title: 'Music database', sub: "Navidrome's nightly copy", body: waiting('Checking') })}
    ${section({ id: 'restore', ic: 'file-text', title: 'How to restore', sub: '', cls: 'full', body: `<ol class="restore-steps">
      <li>List the backups: <code>sonomill script backup.py snapshots</code> (Docker: <code>docker compose exec scheduler sonomill script backup.py snapshots</code>).</li>
      <li>Restore one into an empty folder: <code>sonomill script backup.py restore latest --target /tmp/restore</code>. Nothing live is overwritten.</li>
      <li>Stop Sonomill, copy back the files you need, and start it again. On a new machine, first type in the old password with <code>sonomill script backup.py password --set</code>.</li></ol>
      <p class="muted">Step by step, including a whole new machine: docs/BACKUPS.md in the Sonomill repository. Keep the backup password (<code>sonomill script backup.py password</code>) somewhere off this machine.</p>` })}</div>`;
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
    put(bodyOf(root, 'sono'), sonoBackup(metric(f, 'sono_backup')));
    const age = metric(f, 'backup_age_s'), n = metric(f, 'backup_count');
    put(bodyOf(root, 'nd'), `<div class="kpis"><div class="kpi" data-tone="${age != null && age > 26 * 3600 ? 'warn' : ''}"><b>${age == null ? 'n/a' : esc(dur(age))}</b><span>since the newest copy</span><i>expected under 26 h</i></div>
      <div class="kpi"><b>${num(n)}</b><span>copies kept</span></div><div class="kpi"><b>${metric(f, 'nav_db_mb') == null ? 'n/a' : metric(f, 'nav_db_mb') + ' MB'}</b><span>database size</span></div></div>`);
  });
  const onClick = async ev => {
    const get = ev.target.closest('[data-get-restic]'), now = ev.target.closest('[data-back-up]');
    if (get && !get.disabled) {
      const p = root.querySelector('[data-restic-msg]');
      if (!await getRestic(get, msg => { p.textContent = msg; p.hidden = !msg; })) return;
      const box = get.closest('.rg-need');              // the feed says so too, a little later
      if (box) box.innerHTML = `<p><b>The backup program is ready.</b> The first backup runs by itself tonight.</p>${BACK_UP_NOW}`;
    } else if (now && !now.disabled) {
      now.disabled = true;
      try { await post('/api/action/tasks/run_now', { job: 'backup' }); toast('The backup starts within a minute. The first one can take a while.'); }
      catch (e) { toast(e.message || 'The backup did not start.'); now.disabled = false; }
    }
  };
  root.addEventListener('click', onClick);
  return () => { stop(); stopW(); root.removeEventListener('click', onClick); };
}

/* ---------------- Ask ---------------- */
function ask(root) {
  root.innerHTML = `<div class="sys-grid">${section({ id: 'ask', ic: 'search', title: 'Ask about the server', sub: 'answers come from this dashboard\'s own data; it can\'t change anything', cls: 'full', body: '<div data-widget="ask"></div>' })}</div>`;
  hydrate(root);
  return () => {};
}

export function mount(root, { tab }) {
  const views = { health, machines, navidrome, jobs, backups, logs, ask };
  return (views[tab] || health)(root);
}
