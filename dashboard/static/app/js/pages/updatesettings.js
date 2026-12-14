// updatesettings.js - Settings > Updates (#/settings/updates), 14 Dec 2026, roadmaps 29 and 30. Data and actions: panels\updates.py,
// which reads updatecheck.py and updater.py. Shows the installed and newest version, checks now, asks the updater to install
// (Install now; the separate updater does the work at its next tick), shows the last install, and edits config.json "updates"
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

const RESULT = { done: 'Installed', rolled_back: 'Went back', stopped: 'Not installed', failed: 'Failed', running: 'Installing' };
const LAYOUT_HELP = {
  container: 'This dashboard runs in a container, so the updater runs on the host instead: see docs/UPDATING.md, "The updater".',
  pipx: 'This is a pipx install. Update it with pipx upgrade sonomill.',
};

function updaterHtml(d) {
  const u = d.updater || {}, last = u.last, out = [];
  if (u.request) out.push(`<p class="up-how">Waiting for the updater to install ${esc(u.request.tag)}. It runs every 15 minutes. <button type="button" class="btn" id="up-cancel">Cancel</button></p>`);
  if (LAYOUT_HELP[u.layout]) out.push(`<p class="up-need">${esc(LAYOUT_HELP[u.layout])}</p>`);
  else if (!u.running) out.push(`<p class="up-need">The updater hasn't run in the last hour, so Install now waits until it does. On Windows, run <code>contrib\\windows\\Register-UpdaterTask.ps1</code> once; other setups are in docs/UPDATING.md.</p>`);
  if (last) out.push(`<p class="faint">Last install: ${esc(RESULT[last.result] || last.result)}, ${esc(last.from_version)} to ${esc(last.to_version)}${last.ended_at ? ', ' + esc(ago(Date.now() / 1000 - last.ended_at)) : ''}. ${esc(last.message || '')}</p>`);
  return out.join('');
}

function nowHtml(d) {
  const l = d.latest;
  let lead;
  if (!d.enabled) lead = 'The weekly check is off, so Sonomill does not look for new versions.';
  else if (d.newer) lead = `Sonomill ${l.version} is out. You have ${d.installed}.`;
  else if (d.checked_at) lead = `You have the newest ${d.channel === 'beta' ? 'version on the Beta channel' : 'version'}, ${d.installed}.`;
  else lead = `You have ${d.installed}. Sonomill has not checked for a newer version yet.`;
  const when = d.checked_at ? `Last checked ${ago(Date.now() / 1000 - d.checked_at)}.` : '';
  return `<p class="up-lead">${esc(lead)}</p>
    ${d.error && d.enabled ? `<p class="up-need">The last check could not reach GitHub. Sonomill tries again in a few hours.</p>` : ''}
    ${d.newer && d.updater && !d.updater.can_install ? `<p class="up-how">${esc(d.updater.why_not)}.</p>` : ''}
    <div class="up-row">
      ${d.newer && d.updater && d.updater.can_install && !d.updater.request ? `<button type="button" class="btn pri" id="up-install">Install ${esc(l.version)}</button>` : ''}
      ${d.newer ? `<a class="btn" href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">See what's new</a>` : ''}
      <button type="button" class="btn" id="up-check" ${d.enabled ? '' : 'disabled'}>Check now</button>
      <span class="faint">${esc(when)}</span>
    </div>${updaterHtml(d)}`;
}

function rulesHtml(d) {
  const st = d.settings || {};
  return `
    <label class="cs-check"><input type="checkbox" id="up-on" ${d.enabled ? 'checked' : ''}> <span><b>Check for a newer version each week</b><small>${d.enabled
      ? 'Sonomill asks GitHub for the list of releases once a week. GitHub sees your server\'s address, nothing about your music.'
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
  root.innerHTML = `<div class="cs up sys-grid">
    ${section({ id: 'up-now', ic: 'refresh-cw', title: 'Your version', sub: '', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'up-rules', ic: 'sliders', title: 'Update settings', sub: 'saved as soon as you change them', cls: 'full', body: waiting('Loading') })}
  </div>`;
  tickWaits(root);
  let d = null, gone = false, busy = false;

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
      d = res.data; draw();
    } catch (e) {
      bodyOf(root, 'up-now').innerHTML = unavailable('the update status (' + (e.message || e) + ')');
      bodyOf(root, 'up-rules').innerHTML = '';
    }
  };
  const save = async changes => {
    if (busy) return; busy = true;
    try { const r = await post(URL_ACT('save'), { changes }); if (r.data) d = r.data; toast('Saved'); }
    catch (e) { toast('Not saved: ' + ((e.data && e.data.error) || e.message || e)); }
    finally { busy = false; if (!gone && d) draw(); }
  };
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
      finally { busy = false; if (!gone) load(); }
      return;
    }
    const b = e.target.closest('#up-check'); if (!b || b.disabled || busy) return;
    busy = true; b.disabled = true; b.textContent = 'Checking...';
    try { const r = await post(URL_ACT('check'), {}); if (r.data) d = r.data; toast(r.message || 'Checked'); }
    catch (err) { toast('Check failed: ' + ((err.data && err.data.error) || err.message || err)); }
    finally { busy = false; if (!gone && d) draw(); }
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
  return () => { gone = true; root.removeEventListener('click', click); root.removeEventListener('change', change); };
}
