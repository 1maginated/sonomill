// securitysettings.js - Settings > Sign-in and security (#/settings/security), 24 Dec 2026 (roadmap 78d). Who can get in and how:
// two-step sign-in, who can open the Admin tab, the sign-in rules, the devices that may use the dashboard, and the checklist before
// you share this server. Gathered from Listeners > Access and Settings > Connections; every value is still saved through the panel
// it had (panels\two_step.py, panels\exposure.py, panels\listeners.py), which asks first and tells the owner when it matters.
import { esc, copyText } from '../util.js';
import { getJSON } from '../api.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, seg, wireSeg, num, waiting, tickWaits, unavailable, checkRow } from '../ui/sections.js';
import { URL_ACT, same, field, textRow, lockNote, changesOf, readInto } from './exposureform.js';
import { PID, ask, whyNot, setupOf, toggle, runIn } from './listenershared.js';

const ACCESS = [['any', 'Wherever the page opens'], ['tailnet', 'Tailscale only'], ['local', 'This computer only']];
const ACCESS_SUB = {
  any: 'Navidrome admins can open the Admin tab from any address that reaches the listener page.',
  tailnet: 'Only through Tailscale. Visitors on a public link (Funnel or your domain) are refused, even with the right password.',
  local: 'Only on this computer. Use this when nobody needs to manage the server remotely.',
};

export function twoStepHtml(d) {
  const people = d.people.map(p => {
    const since = p.on && p.since ? ` since ${new Date(p.since * 1000).toLocaleDateString()}` : '';
    const text = p.on ? `On${since}. ${num(p.recovery_left)} recovery ${p.recovery_left === 1 ? 'code' : 'codes'} left.`
      : p.admin && d.required ? 'Off. The Admin tab stays closed for them until they turn it on.' : 'Off.';
    return `<div class="switchrow lx-gap"><div><b>${esc(p.name)}${p.admin ? ' (admin)' : ''}</b><div class="muted">${esc(text)}</div></div>${p.on
      ? `<button type="button" class="btn" data-two-off="${esc(p.id)}" aria-label="Turn off two-step sign-in for ${esc(p.name)}">Lost phone</button>` : ''}</div>`;
  }).join('');
  return `<div class="switchrow"><div><b>Require it for admins</b><div class="muted">On: the Admin tab opens only for admins who have two-step sign-in on. They can still use the listener page, where they turn it on under You. This dashboard's own address on the server isn't affected.${d.locked ? ` Set by ${esc(d.locked)}; change it there.` : ''}</div></div>${d.locked ? '' : toggle('Require two-step sign-in for admins', 'data-two', d.required)}</div>
    ${d.problem ? unavailable(d.problem) : d.error ? unavailable('the account list (' + d.error + ')') : people}
    <p class="muted lx-gap">Everyone turns it on for themselves, on the listener page under You. Lost phone turns it off for someone who can't get a code any more.</p>`;
}

export function rulesHtml(d, draft) {
  const acc = draft['admin_web.access'], changed = !same(draft, d.settings);
  return `<div class="cs-block"><h4>Admin tab</h4>
      <div class="switchrow"><div><b>${esc(field(d, 'admin_web.access').label)}</b><div class="muted">${esc(ACCESS_SUB[acc] || '')}</div>${lockNote(d, 'admin_web.access')}</div>
        ${d.locked['admin_web.access'] ? '' : seg('Who can open the Admin tab', ACCESS, acc, 'acc')}</div>
      <div class="cx-grid">${textRow(d, draft, 'admin_web.allow_ranges', { ph: 'e.g. 192.168.1.0/24' })}</div>
      <p class="sx-foot">The dashboard itself (port ${Number(d.dash_port) || 4540}) is never published. Admins always reach it through this Admin tab.</p>
    </div>
    <div class="cs-block"><h4>Signing in</h4>
      <div class="cx-grid">
        ${textRow(d, draft, 'listener_web.session_hours', { num: true })}
        ${textRow(d, draft, 'listener_web.keep_days', { num: true })}
        ${textRow(d, draft, 'listener_web.two_step_days', { num: true })}
        ${textRow(d, draft, 'listener_web.login_fails_per_10min', { num: true })}
        ${textRow(d, draft, 'listener_web.blocked_logins')}
        ${textRow(d, draft, 'listener_web.trusted_proxies')}
      </div>
      <p class="sx-foot">What people may do with their own password is in <a href="#/settings/people">Settings, People</a>.</p>
    </div>
    <div class="cs-actions"><button type="button" class="btn pri" id="sc-save" ${changed ? '' : 'disabled'}>Save</button>
      <button type="button" class="btn" id="sc-reset" ${changed ? '' : 'disabled'}>Undo changes</button></div>`;
}

// the devices box, the checklist and the grant; each is left out where it can't apply (panels\listeners.py _setup)
export function deviceCards(d) {
  const setup = setupOf(d), allow = new Set(d.devices), seen = new Set(d.tailnet.map(t => t.ip));
  const rows = d.tailnet.map(t => `<label class="lx-feat${t.mine ? '' : ' lock'}"><input type="checkbox" data-ip="${esc(t.ip)}" ${allow.has(t.ip) ? 'checked' : ''} ${t.mine ? '' : 'disabled'}>
      <span><b>${esc(t.name)}${t.self ? ' (this PC)' : ''}</b><small>${esc(t.ip)} · ${esc(t.os)} · ${t.mine ? (t.online ? 'online' : 'offline') : "someone else's device: cannot be allowed"}</small></span></label>`).join('') +
    d.devices.filter(ip => !seen.has(ip)).map(ip => `<label class="lx-feat"><input type="checkbox" data-ip="${esc(ip)}" checked><span><b>${esc(ip)}</b><small>in the list, not seen on the tailnet now</small></span></label>`).join('');
  const grant = `<p class="muted">Tailscale admin console, Access controls: replace any allow-all rule (<code>"src": ["*"]</code>) with this, keeping your ssh and tagOwners sections. Then Machines, this PC, Share, with their e-mail.</p>
    <pre class="logview lx-out">${esc(d.grant)}</pre><div class="lx-btns"><button type="button" class="btn" data-do="copygrant">Copy grant</button></div>
    <p class="muted lx-gap">Test from their device: <code>Test-NetConnection ${esc(d.server_ip)} -Port 4533</code> and <code>-Port 8766</code> must work; ${Number(d.dash_port) || 4540}, 2283, 22, 445, 3389 and 8085 must fail.</p>`;
  // without Tailscale there is no tailnet to pick devices from; the checklist's "Dashboard limited to your devices" row says who can open it
  return (!d.tailscale && !d.devices.length ? ''
    : section({ id: 'dev', ic: 'lock', title: 'Your devices', sub: d.devices.length ? `${d.devices.length} allowed; ${d.enforcing ? 'enforced' : 'saved, enforced after a dashboard restart'}` : 'none set: every device on your tailnet can open it', cls: 'full',
      body: `<p class="muted">Only ticked devices (and this PC) can use the dashboard.</p><div class="lx-feats lx-gap">${rows || unavailable('tailscale status did not answer.')}</div>
        <div class="lx-btns"><button type="button" class="btn pri" data-do="devices">Save devices</button></div><div class="lx-res" aria-live="polite"></div>` })) +
    section({ id: 'chk', ic: 'shield', title: 'Security checklist', sub: 'before you share this PC', cls: 'full', body: `<div class="cks">${d.checks.map(c => checkRow(c)).join('')}</div>` }) +
    // only when guests come in over Tailscale (no public link) or someone from another tailnet is shared in already
    (setup.grant ? section({ id: 'grant', ic: 'network', title: 'Tailscale grant', sub: setup.shared_in ? `${setup.shared_in} shared-in device(s); only Navidrome and the listen receiver for them` : 'only Navidrome and the listen receiver for shared-in people', cls: 'full', body: grant }) : '');
}

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx cs cx">
    ${section({ id: 'two', ic: 'shield', title: 'Two-step sign-in', sub: 'a code from a phone after the password, for a sign-in from somewhere new', cls: 'full', body: waiting('Reading who has it on') })}
    ${section({ id: 'rules', ic: 'lock', title: 'Who gets in', sub: 'used within a minute unless marked', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'chk', ic: 'shield', title: 'Security checklist', sub: 'before you share this PC', cls: 'full', body: waiting('Checking') })}</div>`;
  const stop = tickWaits(root);
  let gone = false, d = null, draft = null, lx = null;

  const loadTwo = async () => {
    try {
      const r = await getJSON('/api/panel/two_step?fresh=1');
      if (gone) return;
      if (!r || !r.data) throw new Error('no data');
      bodyOf(root, 'two').innerHTML = twoStepHtml(r.data);
    } catch (e) { if (!gone) bodyOf(root, 'two').innerHTML = unavailable('two-step sign-in (' + (e.message || e) + ')'); }
  };
  const drawRules = () => {
    const b = bodyOf(root, 'rules'), at = document.activeElement && b.contains(document.activeElement) ? document.activeElement.id : '';
    b.innerHTML = rulesHtml(d, draft);
    const a = b.querySelector('[aria-label="Who can open the Admin tab"]');
    if (a) wireSeg(a, 'acc', v => { draft['admin_web.access'] = v; drawRules(); const on = bodyOf(root, 'rules').querySelector(`[data-acc="${v}"]`); if (on) on.focus(); });
    if (at) { const el = b.querySelector('#' + at); if (el) el.focus(); }
  };
  const loadRules = async () => {
    try {
      const r = await getJSON('/api/panel/exposure?fresh=1');
      if (gone) return;
      if (!r.data) throw new Error(r.summary || 'no data');
      d = r.data; draft = JSON.parse(JSON.stringify(d.settings));
      drawRules();
    } catch (e) { if (!gone) bodyOf(root, 'rules').innerHTML = unavailable('the sign-in settings (' + (e.message || e) + ')'); }
  };
  const loadDevices = async () => {
    try {
      const r = await getJSON('/api/panel/' + PID + '?fresh=1');
      if (gone) return;
      if (!r.data) throw new Error('no data');
      lx = r.data;
      root.querySelectorAll('#sx-dev, #sx-chk, #sx-grant').forEach(x => x.remove());
      root.firstElementChild.insertAdjacentHTML('beforeend', deviceCards(lx));
    } catch (e) { if (!gone && !lx) bodyOf(root, 'chk').innerHTML = unavailable('the checklist (' + (e.message || e) + ')'); }
  };

  // typing only wakes the buttons: a redraw would take Save away from under the click
  const input = e => {
    if (!draft || !e.target.dataset.k) return;
    readInto(d, draft, e.target);
    root.querySelectorAll('#sc-save, #sc-reset').forEach(b => { b.disabled = same(draft, d.settings); });
  };
  const click = async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    if (b.id === 'sc-reset') { draft = JSON.parse(JSON.stringify(d.settings)); drawRules(); return; }
    if (b.dataset.do === 'copygrant') { copyText(lx.grant); toast('Grant copied'); return; }
    if (b.dataset.do === 'devices') {
      const ips = Array.from(root.querySelectorAll('[data-ip]:checked')).map(x => x.dataset.ip);
      if (await runIn(b, 'devices', { ips })) loadDevices();
      return;
    }
    const off = b.dataset.twoOff, need = b.dataset.two;
    if (b.id !== 'sc-save' && off === undefined && (need === undefined || b.getAttribute('aria-pressed') === 'true')) return;
    b.disabled = true;
    try {
      const r = b.id === 'sc-save' ? await ask(URL_ACT('save'), { changes: changesOf(d, draft) }, 'Save the sign-in settings?', 'Save')
        : off !== undefined ? await ask('/api/action/two_step/off', { id: off }, 'Turn off two-step sign-in?', 'Turn it off')
          : await ask('/api/action/two_step/require', { on: need === '1' }, need === '1' ? 'Require it for admins?' : 'Stop requiring it?', need === '1' ? 'Require it' : 'Stop requiring it');
      if (r) { toast(r.message || 'Saved'); await (b.id === 'sc-save' ? loadRules() : loadTwo()); }
    } catch (err) { toast(whyNot(err)); }
    b.disabled = false;
  };
  root.addEventListener('input', input);
  root.addEventListener('click', click);
  loadTwo(); loadRules(); loadDevices();
  return () => { gone = true; stop(); root.removeEventListener('input', input); root.removeEventListener('click', click); };
}
