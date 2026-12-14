// modelsettings.js - Settings > AI models (#/settings/models), 14 Dec 2026, roadmap 38. Data and actions: panels\model_presets.py,
// which reads model_presets.py. Shows this computer's memory, cores and graphics card, the suggested preset and why, and lets
// the owner pick Standard or Light (confirm first; the change writes config.json and keeps the old choices for switching back).
// Built from the shared pieces (section, cs-check, .btn, confirmDialog, toast) like Settings > Updates.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, waiting, tickWaits, unavailable } from '../ui/sections.js';

const URL_ACT = '/api/action/model_presets/apply';

function hwHtml(d) {
  const h = d.hardware || {}, parts = [];
  parts.push(h.ram_gb ? `${h.ram_gb} GB of RAM` : 'RAM unknown');
  parts.push(h.cores ? `${h.cores} processor cores` : 'cores unknown');
  parts.push(h.vram_gb ? `a graphics card with ${h.vram_gb} GB` : 'no NVIDIA graphics card found');
  const same = d.suggested === d.current;
  return `<p class="up-lead">${esc(d.why)}</p>
    <p class="up-how muted">This computer: ${esc(parts.join(', '))}.</p>
    ${same ? '' : `<p class="up-need">You're using the ${esc(d.current)} models; ${esc(d.suggested)} is suggested.</p>`}`;
}

function presetsHtml(d) {
  const rows = (d.presets || []).map(p => `
    <label class="cs-check md-row"><input type="radio" name="md-preset" value="${esc(p.id)}" ${p.id === d.current ? 'checked' : ''}>
      <span><b>${esc(p.label)}${p.id === d.suggested ? ' <span class="pill">Suggested</span>' : ''}</b>
        <small>${esc(p.what)} Model: <code>${esc(p.model)}</code>. Needs ${esc(p.needs)}.</small>
        ${p.note ? `<small>${esc(p.note)}</small>` : ''}</span></label>`).join('');
  const how = d.backend === 'ollama'
    ? 'With Ollama, Sonomill downloads the model for the AI extras that are on.'
    : 'With LM Studio, load the model there yourself after switching.';
  return `<fieldset class="md-set"><legend class="sr-only">Model preset</legend>${rows}</fieldset>
    <p class="faint">${esc(how)} Jobs use the new models from their next run. Switching back to Standard restores what you had before.</p>`;
}

export function mount(root) {
  root.innerHTML = `<div class="cs up sys-grid">
    ${section({ id: 'md-pc', ic: 'cpu', title: 'This computer', sub: '', cls: 'full', body: waiting('Checking this computer') })}
    ${section({ id: 'md-set', ic: 'sparkles', title: 'Model preset', sub: 'asks before it changes anything', cls: 'full', body: waiting('Loading') })}
  </div>`;
  tickWaits(root);
  let d = null, gone = false, busy = false;

  const draw = () => {
    bodyOf(root, 'md-pc').innerHTML = hwHtml(d);
    subOf(root, 'md-pc').textContent = `suggested: ${d.suggested}`;
    bodyOf(root, 'md-set').innerHTML = presetsHtml(d);
    subOf(root, 'md-set').textContent = `using ${d.current}`;
  };
  const load = async () => {
    try {
      const res = await getJSON('/api/panel/model_presets?fresh=1');
      if (gone) return;
      if (!res.data) throw new Error(res.summary || 'no data');
      d = res.data; draw();
    } catch (e) {
      bodyOf(root, 'md-pc').innerHTML = unavailable('the AI model settings (' + (e.message || e) + ')');
      bodyOf(root, 'md-set').innerHTML = '';
    }
  };
  const apply = async preset => {
    if (busy) return; busy = true;
    try {
      let r;
      try { r = await post(URL_ACT, { preset }); }
      catch (e) {
        if (!(e.status === 409 && e.data && e.data.needs_confirm)) throw e;
        const ok = await confirmDialog({ title: preset === 'light' ? 'Use the light models?' : 'Use the standard models?',
          message: e.data.needs_confirm, confirmLabel: preset === 'light' ? 'Use light models' : 'Use standard models' });
        if (!ok) return;
        r = await post(URL_ACT, { preset, confirmed: true });
      }
      if (r && r.data) d = r.data;
      if (r) toast(r.message || 'Saved');
    } catch (e) { toast('Not changed: ' + ((e.data && e.data.error) || e.message || e)); }
    finally { busy = false; if (!gone && d) draw(); }
  };
  const change = e => {
    const t = e.target;
    if (t.name === 'md-preset' && t.checked && d && t.value !== d.current) apply(t.value);
  };
  root.addEventListener('change', change);
  load();
  return () => { gone = true; root.removeEventListener('change', change); };
}
