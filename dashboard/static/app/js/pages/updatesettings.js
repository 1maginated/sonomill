// updatesettings.js - Settings > Updates (#/settings/updates), 14 Dec 2026, roadmap 29. Data and actions: panels\updates.py, which
// reads updatecheck.py. Shows the installed and newest version, checks now, and edits config.json "updates" (check on or off,
// Stable or Beta channel). Each change saves at once. Installing an update is roadmap item 30; until then the release page
// says how. Built from the shared pieces (section, seg, cs-check, .btn, toast) like Settings > Lyrics.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, subOf, seg, wireSeg, waiting, tickWaits, unavailable, ago } from '../ui/sections.js';

const URL_ACT = a => '/api/action/updates/' + a;
const CHANNEL = [['stable', 'Stable'], ['beta', 'Beta']];
const CHANNEL_SUB = {
  stable: 'Only finished releases.',
  beta: 'Also test versions before they are finished. For beta testers: they can have bugs.',
};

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
    ${d.newer ? `<p class="up-how">Installing from this page comes with automatic updates. Until then, the release page says what changed and how to update.</p>` : ''}
    <div class="up-row">
      ${d.newer ? `<a class="btn pri" href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">See what's new</a>` : ''}
      <button type="button" class="btn" id="up-check" ${d.enabled ? '' : 'disabled'}>Check now</button>
      <span class="faint">${esc(when)}</span>
    </div>`;
}

function rulesHtml(d) {
  return `
    <label class="cs-check"><input type="checkbox" id="up-on" ${d.enabled ? 'checked' : ''}> <span><b>Check for a newer version each week</b><small>${d.enabled
      ? 'Sonomill asks GitHub for the list of releases once a week. GitHub sees your server\'s address, nothing about your music.'
      : 'Off: Sonomill never asks GitHub for new versions.'}</small></span></label>
    <div class="switchrow"><div><b>Channel</b><div class="muted">${esc(CHANNEL_SUB[d.channel] || '')}</div></div>${seg('Update channel', CHANNEL, d.channel, 'ch')}</div>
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
    const b = e.target.closest('#up-check'); if (!b || b.disabled || busy) return;
    busy = true; b.disabled = true; b.textContent = 'Checking...';
    try { const r = await post(URL_ACT('check'), {}); if (r.data) d = r.data; toast(r.message || 'Checked'); }
    catch (err) { toast('Check failed: ' + ((err.data && err.data.error) || err.message || err)); }
    finally { busy = false; if (!gone && d) draw(); }
  };
  const change = e => { if (e.target.id === 'up-on') save({ check: e.target.checked }); };
  root.addEventListener('click', click);
  root.addEventListener('change', change);
  load();
  return () => { gone = true; root.removeEventListener('click', click); root.removeEventListener('change', change); };
}
