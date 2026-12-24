// listenershared.js - what the pages that read the listeners panel share (panels\\listeners.py): Listeners, and Settings > People,
// Sign-in and security and Connections. 24 Dec 2026 (roadmap 78d), moved here from listeners.js.
import { esc } from '../util.js';
import { icon } from '../ui/icon.js';
import { post } from '../api.js';
import { confirmDialog } from '../ui/confirm.js';
import { toast } from '../ui/toast.js';
import { waiting } from '../ui/sections.js';

export const PID = 'listeners';

// one write: ask the server, show its confirmation sentence if it wants one, then send again with confirmed: true. null = the
// person said no.
export async function ask(url, body, title = 'Please confirm', confirmLabel = 'Yes, go ahead') {
  try { return await post(url, body); }
  catch (e) {
    if (!(e.status === 409 && e.data && e.data.needs_confirm)) throw e;
    if (!(await confirmDialog({ title, message: e.data.needs_confirm, confirmLabel }))) return null;
    return post(url, Object.assign({}, body, { confirmed: true }));
  }
}
export const act = (action, body) => ask(`/api/action/${PID}/${action}`, body);
export const whyNot = e => (e.data && e.data.error) || e.message || String(e);

// 10 Dec 2026: what this install has (panels\listeners.py _setup), so boxes that cannot apply stay hidden. An older server sends
// no "setup": fall back to the fields it does send.
export const setupOf = d => d.setup || { tailscale: !!d.tailscale, public_link: !!d.public_url, shared_in: (d.tailnet || []).filter(t => !t.mine).length,
  fast_path: !!d.direct, grant: !!d.tailscale && (!d.public_url || (d.tailnet || []).some(t => !t.mine)) };
export const outBox = lines => (lines && lines.length ? `<pre class="logview lx-out">${esc(lines.join('\n'))}</pre>` : '');
export const toggle = (label, attr, on) => `<div class="toggle" role="group" aria-label="${esc(label)}"><button type="button" ${attr}="1" aria-pressed="${!!on}">On</button><button type="button" ${attr}="0" aria-pressed="${!on}">Off</button></div>`;


// a button that writes to the listeners panel: says it is working, then what came of it, in the card's own .lx-res
export async function runIn(btn, action, body, res) {
  btn.disabled = true;
  const box = res || btn.closest('.sx-body').querySelector('.lx-res');
  if (box) box.innerHTML = waiting('Working');
  try {
    const r = await act(action, body);
    if (!r) { if (box) box.innerHTML = ''; return null; }
    if (box) box.innerHTML = `<p class="calm-line">${icon(r.ok === false ? 'triangle-alert' : 'circle-check')}${esc(r.message || 'Done')}</p>${outBox(r.lines)}`;
    toast(r.message || 'Done');
    return r;
  } catch (e) {
    if (box) box.innerHTML = `<p class="calm-line">${icon('triangle-alert')}${esc(e.message || e)}</p>`;
    toast(e.message || String(e));
    return null;
  } finally { btn.disabled = false; }
}
