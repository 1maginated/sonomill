// Settings > Server config. Saves the shared dashboard/config.json through a local-only dashboard action.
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

export function mount(root) {
  root.innerHTML = `<section class="card"><div class="chead"><div class="ct"><h3>Server configuration</h3>
    <div class="sum">One place for Sonomill’s server options. This is JSON; saved service keys and passwords stay in their separate secret stores.</div></div></div>
    <p class="muted">Edit paths, playlist sources, player options, networking, AI, and other features here. Values set by environment variables (Docker: <code>.env</code>) still take precedence. Use forward slashes in Windows paths, for example <code>C:/Music/library</code>. Save creates a backup first. Restart Sonomill after changing paths, network addresses, or model settings.</p>
    <label for="server-config-json"><b>dashboard/config.json</b></label>
    <textarea id="server-config-json" class="inp plain" spellcheck="false" autocapitalize="off" autocomplete="off" aria-label="Server configuration JSON" style="display:block;width:100%;min-height:34rem;margin-top:8px;font:var(--fs-small)/var(--lh-small) var(--mono)"></textarea>
    <div class="lx-btns" style="margin-top:12px"><button type="button" class="btn pri" id="server-config-save">Save configuration</button><button type="button" class="btn" id="server-config-reload">Reload</button><span id="server-config-status" class="muted" role="status" aria-live="polite"></span></div></section>`;
  const area = root.querySelector('#server-config-json');
  const button = root.querySelector('#server-config-save');
  const reload = root.querySelector('#server-config-reload');
  const status = root.querySelector('#server-config-status');
  let saved = '';
  let revision = '';
  let dead = false;
  const load = async () => {
    status.textContent = 'Loading…';
    try {
      const result = await getJSON('/api/panel/server_config?fresh=1');
      if (dead) return;
      saved = String(result.data && result.data.text || '{}\n').replace(/\r\n?/g, '\n');
      revision = String(result.data && result.data.revision || '');
      area.value = saved;
      button.disabled = true;
      status.textContent = 'Loaded';
    } catch (e) { if (!dead) status.textContent = e.message; }
  };
  const onInput = () => { button.disabled = area.value === saved; status.textContent = ''; };
  const onClick = async e => {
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
  load();
  return () => { dead = true; area.removeEventListener('input', onInput); root.removeEventListener('click', onClick); };
}
