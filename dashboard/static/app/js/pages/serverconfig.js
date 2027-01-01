// Settings > Server config (time zone card, then the JSON editor). Saves the shared dashboard/config.json through a local-only dashboard action.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';

const ENDPOINT = '/api/action/server_config/save';

async function save(text, revision) {
  try { return await post(ENDPOINT, { text, revision }); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.conflict) throw new Error(e.data.error || 'Configuration changed. Reload and reapply your edits.');
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      if (!(await confirmDialog({ title: 'Save server settings?', message: e.data.needs_confirm, confirmLabel: 'Save' }))) return null;
      return post(ENDPOINT, { text, revision, confirmed: true });
    }
    throw e;
  }
}

// 10 Dec 2026 (idea from navidrome-stat): the time zone Sonomill counts days and hours in (config.json "timezone").
// Empty = this computer's own zone. The list is the browser's IANA list; the server checks the name again.
const offsetText = z => (z ? `UTC${z.slice(0, 3)}:${z.slice(3)}` : '');
function zones() {
  try { return Intl.supportedValuesOf('timeZone'); } catch { return []; }
}
function zoneCard(tz) {
  const list = zones();
  const here = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone; } catch { return ''; } })();
  const names = tz.saved && !list.includes(tz.saved) ? [tz.saved, ...list] : list;
  return `<section class="card ap" aria-labelledby="tz-h"><div class="chead"><div class="ct"><h3 id="tz-h">Time zone</h3>
    <div class="sum">Decides when a day starts for plays per day, streaks, “today” and the hours on the listening charts.</div></div></div>
    <div class="switchrow"><div><label for="tz-pick"><b>Count days in</b></label><div class="muted" id="tz-now">${esc(tz.saved ? `${tz.saved.replace(/_/g, " ")}, ${offsetText(tz.offset)}. ` : `This computer's zone, ${offsetText(tz.own_offset)}. `)}Server time now: <span class="num">${esc(tz.now)}</span></div></div>
    <select class="inp plain" id="tz-pick" aria-describedby="tz-now"><option value="">This computer's zone (${esc(offsetText(tz.own_offset))})</option>${names.map(n => `<option value="${esc(n)}"${n === tz.saved ? ' selected' : ''}>${esc(n.replace(/_/g, ' '))}${n === here ? ' (this browser)' : ''}</option>`).join('')}</select></div>
    ${tz.env ? '<p class="muted">The SONO_TZ environment variable is set on this server and wins over this setting.</p>' : ''}
    <div class="lx-btns" style="margin-top:12px"><button type="button" class="btn pri" id="tz-save" disabled>Save time zone</button><span id="tz-status" class="muted" role="status" aria-live="polite"></span></div></section>`;
}

export function mount(root) {
  root.innerHTML = `<div id="tz-slot"></div><section class="card"><div class="chead"><div class="ct"><h3>Server configuration</h3>
    <div class="sum">One place for Sonomill’s server options. This is JSON; saved service keys and passwords stay in their separate secret stores.</div></div></div>
    <p class="muted">Edit paths, playlist sources, player options, networking, AI, and other features here. Values set by environment variables (Docker: <code>.env</code>) still take precedence. Use forward slashes in Windows paths, for example <code>C:/Music/library</code>. Save creates a backup first. Restart Sonomill after changing paths, network addresses, or model settings.</p>
    <label for="server-config-json"><b>dashboard/config.json</b></label>
    <textarea id="server-config-json" class="inp plain code-edit" spellcheck="false" autocapitalize="off" autocomplete="off" wrap="off" aria-label="Server configuration JSON"></textarea>
    <div class="lx-btns" style="margin-top:12px"><button type="button" class="btn pri" id="server-config-save">Save configuration</button><button type="button" class="btn" id="server-config-reload">Reload</button><span id="server-config-status" class="muted" role="status" aria-live="polite"></span></div></section>`;
  const area = root.querySelector('#server-config-json');
  const button = root.querySelector('#server-config-save');
  const reload = root.querySelector('#server-config-reload');
  const status = root.querySelector('#server-config-status');
  let saved = '';
  let revision = '';
  let dead = false;
  let zoneSaved = '';
  let turn = 0;
  const onZone = e => {
    if (e.target.id === 'tz-pick') { root.querySelector('#tz-save').disabled = e.target.value === zoneSaved; root.querySelector('#tz-status').textContent = ''; }
  };
  const saveZone = async () => {
    const pick = root.querySelector('#tz-pick'), btn = root.querySelector('#tz-save'), st = root.querySelector('#tz-status');
    if (area.value !== saved) { st.textContent = 'Save or reload your edits to config.json below first.'; return; }
    btn.disabled = true; pick.disabled = true; area.readOnly = true; st.textContent = 'Saving…';      // the text is read again after this
    try {
      const r = await post('/api/action/server_config/timezone', { timezone: pick.value });
      if (dead) return;
      zoneSaved = pick.value;
      revision = String(r.revision || revision);
      toast(r.message || 'Time zone saved');
      st.textContent = 'Saved';
      load();
    } catch (err) { area.readOnly = false; st.textContent = err.message; pick.disabled = false; btn.disabled = pick.value === zoneSaved; }
  };
  const load = async () => {
    const mine = ++turn;
    status.textContent = 'Loading…';
    area.readOnly = true;                    // the answer replaces the text, so nothing can be typed until it is here
    try {
      const result = await getJSON('/api/panel/server_config?fresh=1');
      if (dead || mine !== turn) return;
      saved = String(result.data && result.data.text || '{}\n').replace(/\r\n?/g, '\n');
      revision = String(result.data && result.data.revision || '');
      area.value = saved;
      button.disabled = true;
      status.textContent = 'Loaded';
      const tz = result.data && result.data.timezone;
      if (tz) { root.querySelector('#tz-slot').innerHTML = zoneCard(tz); zoneSaved = tz.saved || ''; }
    } catch (e) { if (!dead && mine === turn) status.textContent = e.message; }
    finally { if (mine === turn) area.readOnly = false; }
  };
  const onInput = () => { button.disabled = area.value === saved; status.textContent = ''; };
  const onClick = async e => {
    if (e.target.closest('#tz-save')) { saveZone(); return; }
    if (e.target.closest('#server-config-reload')) {
      if (area.value !== saved && !(await confirmDialog({ title: 'Discard unsaved edits?', message: 'Reloading replaces the text with the saved configuration.', confirmLabel: 'Discard and reload' }))) return;
      load(); return;
    }
    if (!e.target.closest('#server-config-save')) return;
    let value;
    try {
      value = JSON.parse(area.value);
      if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Use a JSON object at the top level.');
    } catch (err) { status.textContent = err.message; return; }
    button.disabled = true;
    area.disabled = true;
    reload.disabled = true;
    status.textContent = 'Saving…';
    try {
      const result = await save(JSON.stringify(value, null, 2) + '\n', revision);
      if (!result) { status.textContent = 'Not saved'; return; }
      if (dead) return;
      saved = JSON.stringify(value, null, 2) + '\n';
      revision = String(result.revision || revision);
      area.value = saved;
      status.textContent = result.message || 'Saved';
      toast(result.message || 'Saved');
    } catch (err) { status.textContent = err.message; }
    finally {
      area.disabled = false;
      reload.disabled = false;
      if (!dead) button.disabled = area.value === saved;
    }
  };
  area.addEventListener('input', onInput);
  root.addEventListener('click', onClick);
  root.addEventListener('change', onZone);
  load();
  return () => { dead = true; area.removeEventListener('input', onInput); root.removeEventListener('click', onClick); root.removeEventListener('change', onZone); };
}
