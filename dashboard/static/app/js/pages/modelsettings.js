// modelsettings.js - Settings > AI models (#/settings/models), 14 Dec 2026, roadmap 38. Data and actions: panels\model_presets.py,
// which reads model_presets.py. Shows this computer's memory, cores and graphics card, the suggested preset and why, and lets
// the owner pick Standard or Light (confirm first; the change writes config.json and keeps the old choices for switching back).
// Built from the shared pieces (section, cs-check, .btn, confirmDialog, toast) like Settings > Updates.
// 21 Dec 2026 (roadmap 63, step 1): "AI services" above it, from panels\ai_services.py (sonomill.models.services): each
// service with a Test, the default order, and which service each job tries first. Styles in pages.css "AI services".
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, waiting, tickWaits, unavailable } from '../ui/sections.js';
import { ask, whyNot } from './listenershared.js';
import { fieldsHtml, readFields } from './settingfields.js';

const URL_ACT = '/api/action/model_presets/apply';
const AI_ACT = a => `/api/action/ai_services/${a}`;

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

const nameOf = (st, k) => ((st.services || []).find(r => r.kind === k) || {}).label || k;

// 22 Dec 2026 (roadmap 63, owner's notes: "hosted api key has nothing to test against"): the key sits beside its address and
// model. It is the same Hosted AI key as in Services and keys, and is never sent back to the page.
function keyHtml(k) {
  if (!k) return '';
  if (k.env) return '<small class="faint">The key comes from the environment variable SONO_AI_API_KEY. It goes only to this address.</small>';
  return `<label class="wk-inline" for="ai-key"><span>${k.set ? 'Replace the key' : 'Key'}</span><input class="inp plain" id="ai-key" type="password" data-key autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="512" placeholder="${k.set ? 'A key is saved' : 'Paste the key'}"></label>
    <small class="faint">The key goes only to this address. Save stores all three and tests them.</small>`;
}

function svcHtml(r, res) {
  const state = !r.enabled ? '<span class="pill">Off</span>'
    : r.skip_today ? '<span class="pill warn">Stopped for today</span>'
    : r.on_break ? '<span class="pill">Short break</span>'
    : r.ready ? '<span class="pill">On</span>' : '<span class="pill warn">Not ready</span>';
  const note = r.enabled && !r.ready ? `<small>${esc(r.why_not)}.</small>` : r.skip_today ? `<small>${esc(r.skip_today)}.</small>`
    : r.enabled && r.on_break ? `<small>Asked for fewer requests a minute; used again in about ${esc(r.on_break)}.</small>` : '';
  const used = r.cloud && r.enabled ? `<small>${r.calls_today} call${r.calls_today === 1 ? '' : 's'} today${r.daily_limit ? ` of ${r.daily_limit}` : ''} (UTC day).</small>` : '';
  let fields = '';
  if (r.kind === 'local') {
    fields = `<label class="wk-inline" for="ai-app"><span>App on this PC</span><select class="inp plain" id="ai-app" data-kind="local" data-f="app">
      <option value="lmstudio" ${r.app === 'lmstudio' ? 'selected' : ''}>LM Studio</option><option value="ollama" ${r.app === 'ollama' ? 'selected' : ''}>Ollama</option></select></label>`;
  } else if (r.kind === 'hosted') {
    fields = `<div class="wk-grid">
      <label class="wk-inline" for="ai-url"><span>Address</span><input class="inp plain" id="ai-url" data-f="url" value="${esc(r.url)}" inputmode="url" autocomplete="off" spellcheck="false" placeholder="https://generativelanguage.googleapis.com/v1beta/openai"></label>
      <label class="wk-inline" for="ai-model"><span>Model</span><input class="inp plain" id="ai-model" data-f="model" value="${esc(r.model)}" autocomplete="off" spellcheck="false" placeholder="gemini-3.5-flash-lite"></label>
      <label class="wk-inline" for="ai-lim-hosted"><span>Most calls a day (0 = no limit)</span><span class="wk-num"><input class="inp plain" id="ai-lim-hosted" data-f="daily_limit" type="number" inputmode="numeric" min="0" value="${r.daily_limit ?? 500}"></span></label></div>
      ${keyHtml(r.key)}`;
  } else if (r.kind === 'freellm') {
    fields = `<label class="wk-inline" for="ai-lim-freellm"><span>Most calls a day (0 = no limit)</span><span class="wk-num"><input class="inp plain" id="ai-lim-freellm" data-f="daily_limit" type="number" inputmode="numeric" min="0" value="${r.daily_limit ?? 500}"></span></label>`;
  }
  const save = r.kind === 'hosted' || r.kind === 'freellm' ? `<button type="button" class="btn" data-save="${r.kind}">Save</button>` : '';
  return `<div class="ai-svc" data-kind="${esc(r.kind)}">
    <label class="cs-check"><input type="checkbox" data-on="${esc(r.kind)}" ${r.enabled ? 'checked' : ''}>
      <span><b>${esc(r.label)} ${r.cloud ? '<span class="pill">Cloud</span> ' : ''}${state}</b><small>${esc(r.what)}</small>
        ${r.address ? `<small>Address: <code>${esc(r.address)}</code></small>` : ''}${note}${used}</span></label>
    ${fields}
    <div class="wk-actions">${save}<button type="button" class="btn" data-test="${esc(r.kind)}">Test</button>
      <span class="ai-res muted" role="status" aria-live="polite">${res ? esc(res) : ''}</span></div></div>`;
}

function orderHtml(st) {
  const on = (st.services || []).filter(r => r.enabled).map(r => r.kind);
  const def = st.default || [];
  const add = on.filter(k => !def.includes(k));
  const items = def.map((k, i) => `<li><span>${i + 1}. ${esc(nameOf(st, k))}</span><span class="ai-moves">
      <button type="button" class="btn" data-mv="${k}" data-d="-1" ${i ? '' : 'disabled'} aria-label="Move ${esc(nameOf(st, k))} up">Up</button>
      <button type="button" class="btn" data-mv="${k}" data-d="1" ${i < def.length - 1 ? '' : 'disabled'} aria-label="Move ${esc(nameOf(st, k))} down">Down</button>
      <button type="button" class="btn" data-rm="${k}" aria-label="Take ${esc(nameOf(st, k))} out of the order">Take out</button></span></li>`).join('');
  const jobs = (st.jobs || []).map(j => {
    const first = j.own ? j.order[0] : '';
    const opts = [`<option value="" ${first ? '' : 'selected'}>The default order</option>`]
      .concat(on.map(k => `<option value="${k}" ${first === k ? 'selected' : ''}>${esc(nameOf(st, k))} first</option>`)).join('');
    const now = j.now.length ? j.now.map(k => nameOf(st, k)).join(', then ') : 'no AI right now';
    return `<div class="ai-job"><label class="wk-inline" for="ai-job-${j.id}"><span><b>${esc(j.label)}</b></span>
      <select class="inp plain" id="ai-job-${j.id}" data-job="${j.id}">${opts}</select></label>
      <small>Sends: ${esc(j.sends)}</small><small class="faint">Tries: ${esc(now)}.</small></div>`;
  }).join('');
  return `<p class="up-how muted">Every job tries the first service, and the next one when it's busy, refuses or is used up for the day.</p>
    ${def.length ? `<ol class="ai-order">${items}</ol>` : '<p class="up-need">No service is in the order, so the AI extras are off.</p>'}
    ${add.length ? `<div class="wk-actions"><select class="inp plain" id="ai-add" aria-label="Service to add">${add.map(k => `<option value="${k}">${esc(nameOf(st, k))}</option>`).join('')}</select>
      <button type="button" class="btn" id="ai-add-go">Add to the order</button></div>` : ''}
    <h4 class="ai-h">Per job</h4><div class="ai-jobs">${jobs}</div>
    <p class="faint">A hosted model can go first where it helps most, and this PC first where privacy or cost matters. A job keeps its own checks whichever service answers.</p>`;
}

// 24 Dec 2026 (roadmap 85): sound data, which "songs that sound alike" is built from; panels\sound_data.py
function soundHtml(s) {
  const l = s.last || {}, total = l.total || 0, have = Math.max(s.have || 0, l.have || 0), left = Math.max(0, total - (l.have || 0) - (l.failed || 0));
  let now = '';
  if (s.on && l.problem) now = `<p class="up-need">${esc(l.state)}.</p>`;
  else if (s.on && s.windows_tasks) now = '<p class="up-need">This server runs its jobs as Windows scheduled tasks, so add one that runs <code>python -m sonomill.audio.sound_data</code> every hour.</p>';
  else if (s.on && total && left) now = `<p class="up-how muted">${have} of ${total} songs have it.${l.per_song ? ` About ${esc(l.per_song)} s a song on this computer.` : ''} It works on the rest a while every hour${/^waiting/.test(l.state || '') ? ` (${esc(l.state)})` : ''}.</p>`;
  else if (s.on && total) now = `<p class="up-how muted">All done: ${have} songs have it. New songs get it within the hour.</p>`;
  else if (s.on) now = '<p class="up-how muted">It starts within a minute. The first round downloads the model.</p>';
  else if (have) now = `<p class="up-how muted">${have} songs have it already, and it stays in use.</p>`;
  const bad = l.failed ? `<p class="faint">${l.failed} song${l.failed === 1 ? '' : 's'} could not be read.</p>` : '';
  return `<label class="cs-check"><input type="checkbox" id="md-sound-on" ${s.on ? 'checked' : ''}> <span><b>Listen to my songs</b>
      <small>Sonomill works out how each song sounds, so it can find songs that sound alike. Radio, New in your rotation, the lists made from your taste and Sonomill's picks in Instant Mix need it.</small>
      <small>Runs on this computer's processor, no graphics card needed. Downloads a 118 MB model once. Your music files are only read, and nothing is sent anywhere.</small></span></label>${now}${bad}`;
}

// 24 Dec 2026 (roadmap 78f): the Ask box and the models of single jobs, which only config.json had; panels\ai_helpers.py
const HELP = {
  'assistant.enabled': ['Answer questions', 'On <a href="#/system/ask">System, Ask</a>. It reads this dashboard and changes nothing.'],
  'assistant.wake': ['Start its model when needed', "Opens LM Studio on this computer when it isn't running."],
  'assistant.model': ['Model', 'Empty: the usual one.'],
  'assistant.wake_idle_min': ['Unload it after', 'Minutes without a question, 5 to 1440.'],
  'cover_vision_model': ['Cover review', 'Looks at AI covers. Empty: the usual big model.'],
  'playlist_box.model': ['Playlist box', 'Turns what somebody types into a playlist.'],
  'playlist_box.model_url': ['Playlist box, address', 'Where that model runs.'],
  'playlist_box.big_model': ['Playlist box, bigger model', 'For names of games and shows, when that is picked on <a href="#/library/playlist">Playlist box</a>.'],
  'playlist_box.big_model_url': ['Playlist box, address of the bigger model', 'Usually the Worker.'],
};
const HELPERS = { ask: ['assistant.enabled', 'assistant.wake', 'assistant.model', 'assistant.wake_idle_min'],
  jobs: ['cover_vision_model', 'playlist_box.model', 'playlist_box.model_url', 'playlist_box.big_model', 'playlist_box.big_model_url'] };
export const helperHtml = (id, d) => `<div class="lx pp">${fieldsHtml(HELPERS[id], d, { text: HELP, prefix: 'mo-' })}
  <div class="lx-btns"><button type="button" class="btn pri" data-helper="${id}">Save settings</button></div></div>`;

export function mount(root) {
  root.innerHTML = `<div class="cs up md sys-grid duo">
    ${section({ id: 'md-ai', ic: 'sparkles', title: 'AI services', sub: '', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'md-order', ic: 'layers', title: 'Which service goes first', sub: '', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'md-sound', ic: 'music', title: 'Sound data', sub: '', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'md-pc', ic: 'cpu', title: 'This computer', sub: '', body: waiting('Checking this computer') })}
    ${section({ id: 'md-set', ic: 'sparkles', title: 'Model preset', sub: 'asks before it changes anything', body: waiting('Loading') })}
    ${section({ id: 'md-ask', ic: 'bot', title: 'Ask box', sub: 'questions about this server, answered by a model', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'md-jobs', ic: 'cpu', title: 'Models for single jobs', sub: 'only when a job should use another one than usual', cls: 'full', body: waiting('Loading') })}
  </div>`;
  tickWaits(root);
  let d = null, gone = false, busy = false, ai = null;
  const results = {};
  const drawAi = () => {
    bodyOf(root, 'md-ai').innerHTML = (ai.services || []).map(r => svcHtml(r, results[r.kind])).join('');
    const on = (ai.services || []).filter(r => r.enabled).length;
    subOf(root, 'md-ai').textContent = `${on} on`;
    bodyOf(root, 'md-order').innerHTML = orderHtml(ai);
    subOf(root, 'md-order').textContent = ai.default.length ? `first: ${nameOf(ai, ai.default[0])}` : 'none';
  };
  const loadAi = async () => {
    try {
      const res = await getJSON('/api/panel/ai_services?fresh=1');
      if (gone) return;
      if (!res.data) throw new Error(res.summary || 'no data');
      ai = res.data; drawAi();
    } catch (e) {
      bodyOf(root, 'md-ai').innerHTML = unavailable('the AI services (' + (e.message || e) + ')');
      bodyOf(root, 'md-order').innerHTML = '';
    }
  };
  const aiPost = async (action, body, confirmTitle, confirmLabel) => {
    if (busy) return null; busy = true;
    try {
      let r;
      try { r = await post(AI_ACT(action), body); }
      catch (e) {
        if (!(e.status === 409 && e.data && e.data.needs_confirm)) throw e;
        const ok = await confirmDialog({ title: confirmTitle, message: e.data.needs_confirm, confirmLabel });
        if (!ok) return null;
        r = await post(AI_ACT(action), Object.assign({}, body, { confirmed: true }));
      }
      if (r && r.data) ai = r.data;
      return r;
    } catch (e) { toast('Not changed: ' + ((e.data && e.data.error) || e.message || e)); return null; }
    finally { busy = false; if (!gone && ai) drawAi(); }
  };
  const drawSound = s => {
    if (gone) return;
    bodyOf(root, 'md-sound').innerHTML = soundHtml(s);
    subOf(root, 'md-sound').textContent = s.on ? 'on' : 'off';
  };
  const loadSound = async () => {
    try {
      const res = await getJSON('/api/panel/sound_data?fresh=1');
      if (!res.data) throw new Error(res.summary || 'no data');
      drawSound(res.data);
    } catch (e) { if (!gone) bodyOf(root, 'md-sound').innerHTML = unavailable('sound data (' + (e.message || e) + ')'); }
  };
  const setSound = async box => {
    box.disabled = true;
    try {
      const r = await post('/api/action/sound_data/switch', { on: box.checked });
      toast(r.message || 'Saved'); drawSound(r.data);
    } catch (e) { toast('Not changed: ' + ((e.data && e.data.error) || e.message || e)); loadSound(); }
  };
  const loadHelpers = () => getJSON('/api/panel/ai_helpers?fresh=1').then(r => {
    if (gone) return;
    if (!r.data) throw new Error(r.summary || 'no data');
    Object.keys(HELPERS).forEach(id => { bodyOf(root, 'md-' + id).innerHTML = helperHtml(id, r.data); });
  }).catch(e => { if (!gone) Object.keys(HELPERS).forEach(id => { bodyOf(root, 'md-' + id).innerHTML = unavailable('these settings (' + (e.message || e) + ')'); }); });
  const saveHelper = async b => {
    const id = b.dataset.helper, box = bodyOf(root, 'md-' + id);
    b.disabled = true;
    try { const r = await ask('/api/action/ai_helpers/save', { changes: readFields(box) }, 'Please confirm', 'Yes, save'); if (r) { toast(r.message); if (!gone) box.innerHTML = helperHtml(id, r.data); } }
    catch (e) { toast(whyNot(e)); }
    b.disabled = false;
  };
  const setOrder = async (job, kinds) => { const r = await aiPost('order', { job, kinds }); if (r) toast(r.message || 'Saved'); };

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
  const change = async e => {
    const t = e.target;
    if (t.id === 'md-sound-on') { setSound(t); return; }
    if (t.name === 'md-preset' && t.checked && d && t.value !== d.current) apply(t.value);
    if (!ai) return;
    if (t.dataset.on) {
      const r = await aiPost('save', { kind: t.dataset.on, enabled: t.checked }, 'Switch on a cloud service?', 'Switch on');
      if (r) toast(r.message || 'Saved');
    } else if (t.dataset.kind === 'local' && t.dataset.f === 'app') {
      const r = await aiPost('save', { kind: 'local', app: t.value });
      if (r) toast(r.message || 'Saved');
    } else if (t.dataset.job) {
      const k = t.value;
      setOrder(t.dataset.job, k ? [k].concat(ai.default.filter(x => x !== k)) : []);
    }
  };
  const click = async e => {
    const b = e.target.closest('button');
    if (b && b.dataset.helper) { saveHelper(b); return; }
    if (!b || !ai || !root.contains(b)) return;
    if (b.dataset.test) {
      const k = b.dataset.test;
      results[k] = 'Testing…'; drawAi();
      const r = await aiPost('test', { kind: k });
      results[k] = r ? r.message : '';
      if (!gone) drawAi();
    } else if (b.dataset.save) {
      const k = b.dataset.save, box = root.querySelector(`.ai-svc[data-kind="${k}"]`), body = { kind: k };
      box.querySelectorAll('input[data-f]').forEach(i => { body[i.dataset.f] = i.dataset.f === 'daily_limit' ? Number(i.value) : i.value.trim(); });
      const typed = box.querySelector('[data-key]'), key = typed ? typed.value.trim() : '';
      if (key && !body.url) { toast('Add the address too, so the key has somewhere to go.'); return; }
      const r = await aiPost('save', body, 'Use this hosted service?', 'Use it');
      if (!r) return;                                  // not saved, or the owner said no: the key isn't saved either
      if (key) {
        try { await post('/api/action/keys/set', { id: 'ai_api_key', value: key }); }
        catch (e) { toast('The address is saved, but not the key: ' + ((e.data && e.data.error) || e.message || e)); return; }
      }
      toast(r.message || 'Saved');
      if (k === 'hosted' && body.url) {
        results[k] = 'Testing…'; if (!gone) drawAi();
        const t = await aiPost('test', { kind: k });
        results[k] = t ? t.message : '';
        if (!gone) drawAi();
      }
    } else if (b.dataset.mv) {
      const lst = ai.default.slice(), i = lst.indexOf(b.dataset.mv), j = i + Number(b.dataset.d);
      if (i < 0 || j < 0 || j >= lst.length) return;
      [lst[i], lst[j]] = [lst[j], lst[i]];
      setOrder('default', lst);
    } else if (b.dataset.rm) {
      setOrder('default', ai.default.filter(x => x !== b.dataset.rm));
    } else if (b.id === 'ai-add-go') {
      const v = root.querySelector('#ai-add').value;
      if (v) setOrder('default', ai.default.concat([v]));
    }
  };
  root.addEventListener('change', change);
  root.addEventListener('click', click);
  load();
  loadAi();
  loadSound();
  loadHelpers();
  return () => { gone = true; root.removeEventListener('change', change); root.removeEventListener('click', click); };
}
