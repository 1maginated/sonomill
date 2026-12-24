// bridgesettings.js - the Sonomill plugin's card on Settings > Navidrome (navidromesettings.js), 21 Dec 2026, roadmap 51 step 2. Data and actions:
// panels\bridge.py, which reads sonomill/ops/bridge.py. Says whether the Sonomill Bridge is in Navidrome and connected,
// and Connect puts it in, points it at the receiver and switches it on (after asking). The token never reaches the page.
// Built from the shared pieces (section, confirmDialog, toast) like Settings > Startup.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, waiting, unavailable } from '../ui/sections.js';

const URL_ACT = '/api/action/bridge/connect';
const CAN_CONNECT = ['off', 'needs_copy', 'needs_setup', 'outdated'];

async function connect() {
  try { return await post(URL_ACT, {}); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      const ok = await confirmDialog({ title: 'Connect the Navidrome plugin?', message: e.data.needs_confirm, confirmLabel: 'Connect' });
      if (!ok) return null;
      return post(URL_ACT, { confirmed: true });
    }
    throw e;
  }
}

export function bodyHtml(d) {
  const out = [`<p>${esc(d.sentence || '')}</p>`];
  if (d.state === 'on') {
    const m = d.instant_mix || {};                   // whether Navidrome really asks Sonomill, and what to do when it doesn't
    if (m.sentence) out.push(`<p>${esc(m.sentence)}</p>`);
    if (m.how) out.push(`<p class="muted">${esc(m.how)}</p><p><code>${esc(m.code || '')}</code></p>`);
  }
  if (d.event_url && CAN_CONNECT.includes(d.state)) {
    out.push(`<p class="muted">Navidrome will send plays to <code>${esc(d.event_url)}</code>.</p>`);
  }
  const act = !CAN_CONNECT.includes(d.state) ? '' : `<p><button type="button" class="btn pri" id="br-connect">${d.state === 'outdated' ? 'Update plugin' : 'Connect'}</button></p>`;
  return act ? `<div class="set-split"><div>${out.join('')}</div>${act}</div>` : out.join('');
}

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx">${section({ id: 'br', ic: 'puzzle', title: 'Sonomill plugin', sub: '', cls: 'full', body: waiting('Checking Navidrome') })}</div>`;
  let gone = false, busy = false;
  const load = async () => {
    try {
      const res = await getJSON('/api/panel/bridge?fresh=1');
      if (gone) return;
      if (!res.data) throw new Error(res.summary || 'no data');
      bodyOf(root, 'br').innerHTML = bodyHtml(res.data);
      subOf(root, 'br').textContent = res.data.title || '';
    } catch (e) {
      if (!gone) bodyOf(root, 'br').innerHTML = unavailable('the Navidrome plugin (' + (e.message || e) + ')');
    }
  };
  const click = async e => {
    const b = e.target.closest('#br-connect');
    if (!b || busy) return;
    busy = true; b.disabled = true;
    try { const r = await connect(); if (r) toast(r.message || 'Connected'); }
    catch (err) { toast('Not connected: ' + ((err.data && err.data.error) || err.message || err)); }
    finally { busy = false; if (!gone) load(); }
  };
  root.addEventListener('click', click);
  load();
  return () => { gone = true; root.removeEventListener('click', click); };
}
