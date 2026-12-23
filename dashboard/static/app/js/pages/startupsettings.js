// startupsettings.js - Settings > Startup (#/settings/startup), 20 Dec 2026, roadmap 64 step 2. Data and actions:
// panels\startup.py, which reads sonomill/ops/startup.py. Says how Sonomill starts on this computer and, for a pipx
// install, switches "Start Sonomill with this PC" on or off (the same steps as `sonomill service install|remove`).
// Docker and the original server's own scheduled tasks start Sonomill already; the page then only says so.
// Built from the shared pieces (section, cs-check, confirmDialog, toast) like Settings > Updates.
import { esc, codeText } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, waiting, unavailable } from '../ui/sections.js';

const URL_ACT = '/api/action/startup/set', URL_SHORT = '/api/action/startup/shortcuts';
const HOW = { windows: 'Windows scheduled task', systemd: 'systemd user service', docker: 'Docker', tasks: 'scheduled tasks', git: 'git checkout' };

async function setOn(on) {
  const body = { on };
  try { return await post(URL_ACT, body); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      const ok = await confirmDialog({ title: on ? 'Start Sonomill by itself?' : 'Stop starting by itself?',
        message: e.data.needs_confirm, confirmLabel: on ? 'Switch on' : 'Switch off' });
      if (!ok) return null;
      return post(URL_ACT, Object.assign({}, body, { confirmed: true }));
    }
    throw e;
  }
}

export function bodyHtml(d) {
  const lead = `<p>${codeText(d.sentence || '')}</p>`;
  if (!d.can_switch) return lead;
  return `<div class="set-split">${lead}<label class="cs-check"><input type="checkbox" id="st-on" ${d.on ? 'checked' : ''}> <span><b>Start Sonomill with this PC</b><small>${d.on
    ? 'On. Switch off to start it yourself with sonomill run.'
    : 'Off. Sonomill stops when this PC restarts, until you start it again.'}</small></span></label>${d.how === 'windows' && d.shortcuts != null
    ? `<label class="cs-check"><input type="checkbox" id="st-short" ${d.shortcuts ? 'checked' : ''}> <span><b>Sonomill icon on the desktop and in the Start menu</b><small>It opens this dashboard, and starts Sonomill first if it's off.</small></span></label>` : ''}</div>`;
}

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx">${section({ id: 'st-how', ic: 'power', title: 'Start with this PC', sub: '', cls: 'full', body: waiting('Checking how Sonomill starts') })}</div>`;
  let gone = false, busy = false, d = null;
  const draw = () => {
    bodyOf(root, 'st-how').innerHTML = bodyHtml(d);
    subOf(root, 'st-how').textContent = HOW[d.how] || '';
  };
  const load = async () => {
    try {
      const res = await getJSON('/api/panel/startup?fresh=1');
      if (gone) return;
      if (!res.data) throw new Error(res.summary || 'no data');
      d = res.data; draw();
    } catch (e) {
      if (!gone) bodyOf(root, 'st-how').innerHTML = unavailable('how Sonomill starts (' + (e.message || e) + ')');
    }
  };
  const change = async e => {
    const t = e.target;
    if ((t.id !== 'st-on' && t.id !== 'st-short') || busy) return;
    busy = true; t.disabled = true;
    try { const r = await (t.id === 'st-short' ? post(URL_SHORT, { on: t.checked }) : setOn(t.checked)); if (r) toast(r.message || 'Saved'); }
    catch (err) { toast('Not changed: ' + ((err.data && err.data.error) || err.message || err)); }
    finally { busy = false; if (!gone) load(); }
  };
  root.addEventListener('change', change);
  load();
  return () => { gone = true; root.removeEventListener('change', change); };
}
