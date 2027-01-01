// updatesettings.js - Settings > Updates (#/settings/updates), 14 Dec 2026, roadmaps 29 and 30. Data and actions: panels\updates.py,
// which reads updatecheck.py and updater.py. Shows the installed and newest version, checks now, asks the updater to install
// (Install now; the separate updater does the work, started at once on Windows since 15 Dec, and the page follows it
// until it ends), shows the last install, and edits config.json "updates"
// (check, channel, install by itself, window, minor updates). Each change saves at once. Built from the shared pieces
// (section, seg, cs-check, .btn, confirmDialog, toast) like Settings > Lyrics.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, seg, wireSeg, waiting, tickWaits, unavailable, ago } from '../ui/sections.js';

const URL_ACT = a => '/api/action/updates/' + a;
const CHANNEL = [['stable', 'Stable'], ['beta', 'Beta']];
const CHANNEL_SUB = {
  stable: 'Only finished releases.',
  beta: 'Also test versions before they are finished. For beta testers: they can have bugs.',
};

async function act(action, body, title, label) {
  try { return await post(URL_ACT(action), body); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      if (!(await confirmDialog({ title, message: e.data.needs_confirm, confirmLabel: label }))) return null;
      return post(URL_ACT(action), Object.assign({}, body, { confirmed: true }));
    }
    throw e;
  }
}

const RESULT = { done: 'Installed', rolled_back: 'Went back', stopped: 'Not installed', failed: 'Failed', held: 'Waits for you', running: 'Installing' };
const LAYOUT_HELP = {
  container: 'This dashboard runs in a container, so the updater runs on the host instead: see docs/UPDATING.md, "The updater".',
  pipx: 'This is a pipx install. Update it with pipx upgrade sonomill.',
};

// 15 Dec 2026: Install now starts the updater at once on Windows; until the run ends the page says where it stands and
// checks again by itself every few seconds (it keeps trying while the update restarts the dashboard).
const POLL_MS = 8000;
const STEP = { checks: 'checking the release', backup: 'backing up', probe: 'checking what runs now', switch: 'switching to the new version', health: 'checking that everything answers', rollback: 'going back' };
const hhmm = t => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

// 22 Dec 2026 (roadmap 47b): the step it is on, since when, the backup's own progress, and a word when a step is slow
const PHASE = { database: 'copying the database', files: 'saving the files', tidy: 'clearing old backups', check: 'the weekly check of the backups' };
const long = s => s < 90 ? `${Math.max(1, Math.round(s))} seconds` : `${Math.round(s / 60)} minutes`;

function progressHtml(p) {
  if (p.state === 'installing') {
    const b = p.backup, pc = b && b.phase === 'files' && b.percent != null ? b.percent : null;
    const doing = b && PHASE[b.phase] ? ` (${PHASE[b.phase]}${pc != null ? `, ${Number(pc)}%` : ''})` : '';
    const since = p.since ? ` Since ${esc(hhmm(p.since))}${p.usual ? `, last time it took ${long(p.usual)}` : ''}.` : '';
    const slow = p.slow ? ' It takes longer than usual, which happens on a busy computer. It goes on by itself.' : '';
    return `<p class="up-how" role="status">Installing ${esc(p.version)}${STEP[p.step] ? ': ' + esc(STEP[p.step]) + doing : ''}.${since}${slow} The dashboard and the listener page stop for a few minutes; this page checks again by itself.</p>
      ${pc != null ? `<div class="bar" style="grid-template-columns:1fr" role="progressbar" aria-label="Backup" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Number(pc)}"><span class="t"><span class="f" style="width:${Number(pc)}%"></span></span></div>` : ''}`;
  }
  const when = p.starting_now ? 'Starting now.'
    : p.starts_by && p.starts_by > Date.now() / 1000 ? `Starts by ${esc(hhmm(p.starts_by))}.`
    : 'Starts within 15 minutes, when the updater runs.';
  return `<p class="up-how" role="status">Install of ${esc(p.version)} queued. ${when} <button type="button" class="btn" id="up-cancel">Cancel</button></p>`;
}

function updaterHtml(d) {
  const u = d.updater || {}, last = u.last, out = [];
  const p = u.progress || {};
  if (p.state) out.push(progressHtml(p));
  else if (u.request) out.push(`<p class="up-how">Waiting for the updater to install ${esc(u.request.tag)}. It runs every 15 minutes. <button type="button" class="btn" id="up-cancel">Cancel</button></p>`);
  if (LAYOUT_HELP[u.layout]) out.push(`<p class="up-need">${esc(LAYOUT_HELP[u.layout])}</p>`);
  else if (!u.running) out.push(`<p class="up-need">The updater hasn't run in the last hour, so Install now waits until it does. On Windows, run <code>contrib\\windows\\Register-UpdaterTask.ps1</code> once; other setups are in docs/UPDATING.md.</p>`);
  if (last && !(p.state === 'installing') && !(last.result === 'held' && u.held)) out.push(`<p class="faint">Last install: ${esc(RESULT[last.result] || last.result)}, ${esc(last.from_version)} to ${esc(last.to_version)}${last.ended_at ? ', ' + esc(ago(Date.now() / 1000 - last.ended_at)) : ''}. ${esc(last.message || '')}</p>`);
  return out.join('');
}

// 24 Dec 2026: the updater holds a release back when jobs on this computer use files it removes (sonomill/ops/lost_files.py)
function heldHtml(d) {
  const u = d.updater || {};
  if (!u.held || (u.progress && u.progress.state)) return '';
  return `<p class="up-need"><b>It removes files that jobs on this computer use.</b> ${esc(u.held)} Those jobs stop working until you change them, so Sonomill doesn't install this version by itself. docs/HEALTH.md says how to change a job.</p>`;
}

function nowHtml(d) {
  const l = d.latest;
  let lead;
  const again = d.updater && d.updater.restart && !(d.updater.progress && d.updater.progress.state) ? d.updater.restart : null;
  if (again) lead = `Sonomill ${again.version} is installed, but ${again.running} still runs. Restart Sonomill to start using the new version.`;
  else if (!d.enabled) lead = 'The check is off, so Sonomill does not look for new versions.';
  else if (d.updater && d.updater.progress && d.updater.progress.state === 'installing') lead = `Installing Sonomill ${d.updater.progress.version}. You have ${d.installed} until it finishes.`;
  else if (d.newer) lead = `Sonomill ${l.version} is out. You have ${d.installed}.`;
  else if (d.channel === 'stable' && d.installed_beta) lead = `You have the Beta ${d.installed}. On Stable it stays on this version until ${d.stable_from} or newer is released, then updates as usual.`;
  else if (d.error) lead = `You have ${d.installed}. Sonomill couldn't check whether there is a newer version.`;
  else if (d.checked_at) lead = `You have the newest ${d.channel === 'beta' ? 'version on the Beta channel' : 'version'}, ${d.installed}.`;
  else lead = `You have ${d.installed}. Sonomill has not checked for a newer version yet.`;
  const when = d.checked_at ? `${d.error ? 'Last successful check' : 'Last checked'} ${ago(Date.now() / 1000 - d.checked_at)}.` : '';
  return `<p class="up-lead">${esc(lead)}</p>
    ${again ? '<p class="up-how"><a class="btn pri" href="#/system/machines">Go to Restart Sonomill</a> If the card there can\'t restart it, close Sonomill and start it again.</p>' : ''}
    ${d.error && d.enabled ? `<p class="up-need">${esc(d.error)}. ${d.retry_at && d.retry_at > Date.now() / 1000 ? `Sonomill tries again by itself at about ${esc(hhmm(d.retry_at))}` : 'Sonomill tries again by itself shortly'}, or press Check now.</p>` : ''}
    ${d.newer && d.updater && !d.updater.can_install ? `<p class="up-how">${esc(d.updater.why_not)}.</p>` : ''}
    ${heldHtml(d)}
    <div class="up-row">
      ${d.newer && d.updater && d.updater.can_install && !d.updater.request && !(d.updater.progress && d.updater.progress.state) ? `<button type="button" class="btn pri" id="up-install">Install ${esc(l.version)}${d.updater.held ? ' anyway' : ''}</button>` : ''}
      ${d.newer ? `<a class="btn" href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">See what's new</a>` : ''}
      <button type="button" class="btn" id="up-check" ${d.enabled ? '' : 'disabled'}>Check now</button>
      <span class="faint">${esc(when)}</span>
    </div>${updaterHtml(d)}`;
}

function rulesHtml(d) {
  const st = d.settings || {};
  return `
    <label class="cs-check"><input type="checkbox" id="up-on" ${d.enabled ? 'checked' : ''}> <span><b>Check for a newer version ${d.channel === 'beta' ? 'every hour' : 'each week'}</b><small>${d.enabled
      ? `Sonomill asks GitHub for the list of releases ${d.channel === 'beta' ? 'every hour, because a Beta can come out after each change' : 'once a week'}. GitHub sees your server's address, nothing about your music.`
      : 'Off: Sonomill never asks GitHub for new versions.'}</small></span></label>
    <div class="switchrow"><div><b>Channel</b><div class="muted">${esc(CHANNEL_SUB[d.channel] || '')}</div></div>${seg('Update channel', CHANNEL, d.channel, 'ch')}</div>
    <label class="cs-check"><input type="checkbox" id="up-auto" ${st.auto ? 'checked' : ''} ${d.enabled ? '' : 'disabled'}> <span><b>Install updates by themselves</b><small>${st.auto
      ? 'Inside the window below, with a backup first and a step back if anything stops answering. You get a message either way.'
      : 'Off: nothing is installed until you press Install.'}</small></span></label>
    <div class="up-sub" ${st.auto ? '' : 'hidden'}>
      <label class="up-win" for="up-window"><span><b>Window</b> <span class="muted">server time, for example 03:00-05:00</span></span>
        <input class="inp plain" id="up-window" value="${esc(st.window)}" inputmode="numeric" maxlength="11" autocomplete="off"></label>
      ${d.channel === 'stable' ? `<label class="cs-check"><input type="checkbox" id="up-minor" ${st.allow_minor ? 'checked' : ''}> <span><b>Also minor updates</b><small>${st.allow_minor
        ? 'Installs 0.2 to 0.3 too. These can change how things work.' : 'Only patch updates (0.2.0 to 0.2.1) install by themselves.'}</small></span></label>` : ''}
    </div>
    <p class="faint">You hear about a new version here, on System &gt; Health, in a one-time popup, and through ntfy or your alert webhook when you set them up.</p>`;
}

export function mount(root) {
  root.innerHTML = `<div class="cs up sys-grid duo">
    ${section({ id: 'up-now', ic: 'refresh-cw', title: 'Your version', sub: '', body: waiting('Loading') })}
    ${section({ id: 'up-rules', ic: 'sliders', title: 'Update settings', sub: 'saved as soon as you change them', body: waiting('Loading') })}
  </div>`;
  tickWaits(root);
  let d = null, gone = false, busy = false, timer = 0, watching = null, misses = 0;
  const stage = x => (x && x.updater && x.updater.progress && x.updater.progress.state) || null;
  // keep checking while an install is queued or running; when it ends, say how it went
  const follow = () => {
    clearTimeout(timer);
    const st = stage(d);
    if (st) watching = d.updater.progress.version;
    else if (watching) {
      const last = (d.updater && d.updater.last) || {};
      toast(last.result === 'done' ? `Sonomill ${last.to_version} is installed${d.updater.restart ? '. Restart it to start using it' : ''}` : `Update ended: ${RESULT[last.result] || last.result || 'see below'}`);
      watching = null;
    }
    if (st && !gone) timer = setTimeout(load, POLL_MS);
  };

  const draw = () => {
    bodyOf(root, 'up-now').innerHTML = nowHtml(d);
    subOf(root, 'up-now').textContent = `${d.installed}, ${d.channel === 'beta' ? 'Beta' : 'Stable'} channel`;
    const b = bodyOf(root, 'up-rules');
    b.innerHTML = rulesHtml(d);
    const bar = b.querySelector('[aria-label="Update channel"]');
    if (bar) wireSeg(bar, 'ch', v => save({ channel: v }));
  };
  const load = async () => {
    try {
      const res = await getJSON('/api/panel/updates?fresh=1');
      if (gone) return;
      if (!res.data) throw new Error(res.summary || 'no data');
      d = res.data; misses = 0; draw(); follow();
    } catch (e) {
      if (gone) return;
      if (watching && misses++ < 60) {        // the update stops the dashboard for a few minutes: keep trying
        bodyOf(root, 'up-now').innerHTML = `<p class="up-how" role="status">Installing ${esc(watching)}. The dashboard is restarting; this page checks again by itself.</p>`;
        clearTimeout(timer); timer = setTimeout(load, POLL_MS);
        return;
      }
      bodyOf(root, 'up-now').innerHTML = unavailable('the update status (' + (e.message || e) + ')');
      bodyOf(root, 'up-rules').innerHTML = '';
    }
  };
  // a change made while another one is on its way is sent right after it
  let wanted = null;
  const save = async changes => {
    wanted = Object.assign(wanted || {}, changes);
    if (busy) return; busy = true;
    let ok = false;
    while (wanted && !gone) {
      const now = wanted; wanted = null;
      try { const r = await post(URL_ACT('save'), { changes: now }); if (r.data) d = r.data; ok = true; }
      catch (e) { ok = false; toast('Not saved: ' + ((e.data && e.data.error) || e.message || e)); }
    }
    if (ok) toast('Saved');
    busy = false; if (!gone && d) draw();
  };
  const free = () => { busy = false; if (wanted && !gone) save({}); };
  const click = async e => {
    const ins = e.target.closest('#up-install, #up-cancel');
    if (ins && !busy) {
      busy = true;
      try {
        const r = ins.id === 'up-install'
          ? await act('install', { tag: d.latest.tag }, `Install Sonomill ${d.latest.version}?`, 'Install')
          : await post(URL_ACT('cancel'), {});
        if (r) toast(r.message || 'Done');
      } catch (err) { toast('Not done: ' + ((err.data && err.data.error) || err.message || err)); }
      finally { free(); if (!gone) load(); }
      return;
    }
    const b = e.target.closest('#up-check'); if (!b || b.disabled || busy) return;
    busy = true; b.disabled = true; b.textContent = 'Checking...';
    try { const r = await post(URL_ACT('check'), {}); if (r.data) d = r.data; toast(r.message || 'Checked'); }
    catch (err) { toast('Check failed: ' + ((err.data && err.data.error) || err.message || err)); }
    finally { free(); if (!gone && d) draw(); }
  };
  const change = e => {
    const t = e.target;
    if (t.id === 'up-on') save({ check: t.checked });
    else if (t.id === 'up-auto') save({ auto: t.checked });
    else if (t.id === 'up-minor') save({ allow_minor: t.checked });
    else if (t.id === 'up-window') {
      if (/^\s*([01]\d|2[0-3]):[0-5]\d\s*-\s*([01]\d|2[0-3]):[0-5]\d\s*$/.test(t.value)) save({ window: t.value.replace(/\s/g, '') });
      else toast('Write the window as 03:00-05:00');
    }
  };
  root.addEventListener('click', click);
  root.addEventListener('change', change);
  load();
  return () => { gone = true; clearTimeout(timer); root.removeEventListener('click', click); root.removeEventListener('change', change); };
}
