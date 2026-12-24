// workersettings.js - Settings > Worker (#/settings/worker), 7 Dec 2026. Data and actions: panels\worker.py,
// rules: worker_settings.py and worker_rules.py (docs/WORKER.md). The second machine that takes heavy jobs: is it free now
// and which rule stops it, Pause / Resume, and its rules (profile, where a job goes when it is busy, active hours, limits).
// 14 Dec 2026 (roadmap 41b): "Free its memory" sets unload_idle_min (worker_free.py, item 33).
// 14 Dec 2026 (roadmap 37): Pair a Worker, a one-time code the Worker's installer asks for (worker_pairing.py).
// Built from the shared pieces (section, seg, switchrow, .inp, .btn, confirmDialog, toast); styles in pages.css "Worker".
import { esc, age } from '../util.js';
import { getJSON, post } from '../api.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';
import { isTyped, settle } from '../ui/typing.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, seg, wireSeg, waiting, tickWaits, unavailable } from '../ui/sections.js';

const URL_ACT = a => '/api/action/worker/' + a;
const STATE = {
  free: ['ok', 'Free', 'New jobs run on the Worker.'],
  busy: ['warn', 'Busy', 'New jobs go to the fallback below.'],
  paused: ['warn', 'Paused', 'Sonomill does not contact the Worker until you resume it.'],
  outside: ['idle', 'Outside active hours', 'Jobs go to the fallback until the hours start.'],
  off: ['idle', 'Switched off', 'Turn the laptop switch on in System, Machines to use it.'],
  unknown: ['idle', 'Not checked', 'Press Check now to ask the Worker.'],
};
const PROFILE = [['laptop', 'Laptop'], ['desktop', 'Always-on desktop']];
const PROFILE_SUB = {
  laptop: 'A computer you also use: only on mains power, and only while it is quiet.',
  desktop: 'A computer that stays on: no battery rule, and more room before it counts as busy.',
};
const FALLBACK = [
  ['server,cloud', 'This server, then a cloud model'],
  ['server', 'This server only'],
  ['cloud', 'A cloud model only'],
  ['cloud,server', 'A cloud model, then this server'],
  ['', 'Wait for the Worker'],
];
const LIMITS = [
  ['cpu_max_pct', 'Most CPU use to start a job', '%', 1, 100, 1],
  ['gpu_util_max_pct', 'Most GPU use to start a job', '%', 1, 100, 1],
  ['ram_free_min_gb', 'Least free memory to start a job', 'GB', 0, 512, 0.5],
  ['vram_free_min_gb', 'Least free video memory to start a job', 'GB', 0, 256, 0.5],
  ['gpu_temp_max_c', 'Hottest GPU to start a job', '°C', 40, 110, 1],
  ['running_ram_free_min_gb', 'A running job pauses below this free memory', 'GB', 0, 512, 0.5],
  ['running_gpu_temp_max_c', 'A running job pauses above this GPU heat', '°C', 40, 110, 1],
];
const PAUSES = [[60, '1 hour'], [240, '4 hours'], [null, 'Until I resume']];

async function act(action, body) {
  try { return await post(URL_ACT(action), body); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      if (!(await confirmDialog({ title: 'Save the Worker rules?', message: e.data.needs_confirm, confirmLabel: 'Save' }))) return null;
      return post(URL_ACT(action), Object.assign({}, body, { confirmed: true }));
    }
    throw e;
  }
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// 15 Dec 2026 (roadmap 37b): whether the Worker runs this server's Worker files. An older Worker that can't say reads as
// "Update recommended", never as an error. Nothing is shown before the server has heard from a Worker at all.
const FILES_TONE = { current: 'ok', update: 'info', unknown: 'info' };
export function filesHtml(f) {
  if (!f || (f.state === 'unknown' && !f.seen_at)) return '';
  return `<div class="wk-files">${statusPill(FILES_TONE[f.state] || 'info', 'Worker files: ' + f.label)}<p class="muted">${esc(f.text)}</p></div>`;
}

function statusHtml(d, busy) {
  const [tone, label, sub] = STATE[d.state] || STATE.unknown;
  const paused = d.state === 'paused';
  const checked = d.age === null || d.age === undefined ? '' : `Checked ${esc(age(d.age))} ago. `;
  return `<div class="wk-now">
      <div class="wk-state">${statusPill(tone, label)}<p class="wk-why">${esc(d.why.charAt(0).toUpperCase() + d.why.slice(1))}.</p></div>
      <p class="muted">${checked}${esc(sub)}${d.active ? ` ${d.active} job${d.active === 1 ? '' : 's'} running there now.` : ''}</p>
      ${filesHtml(d.files)}
    </div>
    <div class="wk-actions">
      <button type="button" class="btn" id="wk-check" ${busy ? 'disabled' : ''}>${icon('refresh-cw')}<span>${busy ? 'Checking…' : 'Check now'}</span></button>
      ${paused ? '<button type="button" class="btn pri" id="wk-resume">Resume</button>'
        : `<span class="wk-pause" role="group" aria-label="Pause the Worker"><span class="muted">Pause:</span>${PAUSES.map(([m, t]) =>
          `<button type="button" class="btn" data-pause="${m === null ? '' : m}">${t}</button>`).join('')}</span>`}
    </div>`;
}

function limitsHtml(draft) {
  return `<div class="wk-grid">${LIMITS.map(([k, label, unit, lo, hi, step]) =>
    `<label for="wk-${k}"><span>${esc(label)}</span><span class="wk-num"><input class="inp plain" id="wk-${k}" data-k="${k}" type="number"
      inputmode="decimal" min="${lo}" max="${hi}" step="${step}" value="${esc(draft[k])}"><span class="faint">${unit}</span></span></label>`).join('')}</div>`;
}

function formHtml(d, draft) {
  const fb = draft.fallback.join(',');
  const known = FALLBACK.some(([v]) => v === fb);
  const changed = !same(draft, d.settings);
  const preset = d.profiles[draft.profile] || {};
  const custom = Object.keys(preset).filter(k => draft[k] !== preset[k]).length;
  return `<div class="cs-two">
    <div class="cs-block"><h4>What kind of computer</h4>
      ${seg('Worker profile', PROFILE, draft.profile, 'profile')}
      <p class="muted cs-gap">${esc(PROFILE_SUB[draft.profile] || '')}</p>
    </div>
    <div class="cs-block"><h4>When the Worker is busy</h4>
      <div class="switchrow"><div><b>Send the job to</b><div class="muted">A cloud model needs a key in Services &amp; keys; without one it is skipped.</div></div>
        <select class="inp plain" id="wk-fallback" aria-label="Where a job goes when the Worker is busy">${(known ? FALLBACK : FALLBACK.concat([[fb, fb]])).map(([v, t]) =>
          `<option value="${esc(v)}" ${v === fb ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select></div>
      ${draft.fallback.length ? '' : `<label class="wk-inline" for="wk-wait"><span>Wait at most</span><span class="wk-num"><input class="inp plain" id="wk-wait" type="number" inputmode="numeric"
        min="0" max="1440" step="1" value="${esc(Math.round(draft.wait_sec / 60))}"><span class="faint">minutes, then give up</span></span></label>`}
    </div>
    <div class="cs-block"><h4>When it may be used</h4>
      <label class="wk-inline" for="wk-hours"><span>Active hours (this server's time)</span><input class="inp plain" id="wk-hours" value="${esc(draft.active_hours)}"
        placeholder="Any time" pattern="[0-2][0-9]:[0-5][0-9]-[0-2][0-9]:[0-5][0-9]" aria-describedby="wk-hours-h"></label>
      <p class="sx-foot" id="wk-hours-h">Leave empty for any time, or write a window such as 22:00-07:00. Outside it, jobs go to the fallback.</p>
      <label class="cs-check"><input type="checkbox" id="wk-ac" ${draft.require_ac ? 'checked' : ''}> <span><b>Only on mains power</b><small>On battery the Worker counts as busy.</small></span></label>
      <label class="cs-check"><input type="checkbox" id="wk-fs" ${draft.block_fullscreen ? 'checked' : ''}> <span><b>Not while a game or presentation is fullscreen</b><small>Other fullscreen windows, such as a remote desktop, do not count.</small></span></label>
    </div>
    <div class="cs-block"><h4>Free its memory</h4>
      <label class="wk-inline" for="wk-unload"><span>Unload Sonomill's models after</span><span class="wk-num"><input class="inp plain" id="wk-unload" type="number" inputmode="numeric"
        min="0" max="1440" step="1" value="${esc(draft.unload_idle_min)}" aria-describedby="wk-unload-h"><span class="faint">unused minutes</span></span></label>
      <p class="sx-foot" id="wk-unload-h">ComfyUI and LM Studio models leave the Worker's memory after this long without a job, and always when it pauses. The next job loads them again, which takes a little longer. 0 unloads only on a pause.</p>
    </div></div>
    <details class="cs-block wk-more" ${custom ? 'open' : ''}><summary><h4>Limits</h4><span class="muted">${custom ? `${custom} changed from the ${esc(draft.profile)} profile` : `the ${esc(draft.profile)} profile's values`}</span></summary>
      ${limitsHtml(draft)}
      <label class="wk-inline wk-progs" for="wk-progs"><span>Programs that mean busy, one per line</span>
        <textarea class="inp plain" id="wk-progs" rows="4" spellcheck="false" autocapitalize="off" placeholder="obs64.exe">${esc(draft.blocked_programs.join('\n'))}</textarea></label>
      <p class="sx-foot">Programs listed in an older covers-gate.json still count, even if you remove them here.</p>
    </details>
    <div class="cs-actions"><button type="button" class="btn pri" id="wk-save" ${changed ? '' : 'disabled'}>Save</button>
      <button type="button" class="btn" id="wk-reset" ${changed ? '' : 'disabled'}>Undo changes</button></div>`;
}

// pairserver:start
// 16 Dec 2026 (Milique): the -Server value for install.ps1. Opened through the Sonomill page's Admin tab (home is that
// page's address, such as /sonomill/), it is the address this page opens with, and the installer pairs through the
// listener page, which reaches the dashboard even when the dashboard listens on the server PC only. Opened on the
// dashboard itself, it is the page's host name with the dashboard port. A loopback name is no use on another computer:
// null, and the page asks for this server's address instead.
function pairServer(hostname, port, origin, home) {
  const h = String(hostname || '').toLowerCase();
  if (!h || h === 'localhost' || h === '[::1]' || h === '::1' || /^127\./.test(h)) return null;
  if (origin && typeof home === 'string' && home.startsWith('/')) return String(origin) + home.replace(/\/+$/, '');
  return h + ':' + (Number(port) || 4540);
}
// pairserver:end

function pairHtml(p, fresh, port) {
  const last = p && p.last;
  const lastLine = last ? `Last paired: <b>${esc(last.name || 'a Worker')}</b> at <span class="num">${esc(last.address)}:${esc(last.port)}</span>, ${esc(age(Date.now() / 1000 - last.at))} ago.`
    : 'No Worker has been paired with a code yet. A Worker set up with a copied token keeps working.';
  const host = pairServer(location.hostname, port, location.origin, (globalThis.SONO_ADMIN || {}).home);
  if (fresh) {
    const until = new Date(fresh.expires * 1000).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
    return `<p class="muted">${lastLine}</p>
      <p class="wk-code num" aria-label="Pairing code">${esc(fresh.code)}</p>
      <p class="muted">Works once, until ${esc(until)}. On the Worker computer, in PowerShell in the <code>worker</code> folder, run:</p>
      <pre class="wk-cmd"><code>./install.ps1 -Server ${esc(host || `<this server>:${Number(port) || 4540}`)} -RegisterTask</code></pre>
      ${host ? '' : '<p class="sx-foot">This page is open on this computer only, so put the address the Worker computer reaches this server with in place of &lt;this server&gt;.</p>'}
      <p class="sx-foot">It asks for this code, then sets up the token, this server's address and the Worker's port. Run it as administrator to add the firewall rule too; otherwise it prints the one command to run.</p>
      <div class="wk-actions"><button type="button" class="btn" id="wk-pair-cancel">Cancel the code</button></div>`;
  }
  return `<p class="muted">${lastLine}</p>
    ${p && p.waiting ? '<p class="muted">A pairing code is waiting. Make a new one to see it again; the old one stops working.</p>' : ''}
    <div class="wk-actions"><button type="button" class="btn pri" id="wk-pair">${p && p.waiting ? 'New pairing code' : 'Pair a Worker'}</button>
      ${p && p.waiting ? '<button type="button" class="btn" id="wk-pair-cancel">Cancel the code</button>' : ''}</div>`;
}

export function mount(root) {
  root.innerHTML = `<div class="cs wk sys-grid duo">
    ${section({ id: 'wk-now', ic: 'laptop', title: 'Worker now', sub: 'the second computer that runs heavy jobs', body: waiting('Loading the Worker') })}
    ${section({ id: 'wk-pair', ic: 'plus', title: 'Pair a Worker', sub: 'set up a new Worker with a short code instead of copying a file', body: waiting('Loading') })}
    ${section({ id: 'wk-rules', ic: 'sliders', title: 'Worker rules', sub: 'when it may be used, and what happens when it is busy', cls: 'full', body: waiting('Loading') })}
  </div>`;
  tickWaits(root);
  let d = null, draft = null, gone = false, checking = false, pairFresh = null;
  const drawPair = () => { bodyOf(root, 'wk-pair').innerHTML = pairHtml(d.pairing, pairFresh, d.pair_port); };

  const drawNow = () => {
    bodyOf(root, 'wk-now').innerHTML = statusHtml(d, checking);
    subOf(root, 'wk-now').textContent = `${d.settings.profile === 'desktop' ? 'Always-on desktop' : 'Laptop'} · when busy: ${d.fallback_words}`;
  };
  const drawRules = () => {
    const b = bodyOf(root, 'wk-rules');
    const keep = document.activeElement && b.contains(document.activeElement) ? document.activeElement.id : '';
    b.innerHTML = formHtml(d, draft);
    const p = b.querySelector('[aria-label="Worker profile"]');
    if (p) wireSeg(p, 'profile', v => {
      draft.profile = v;
      Object.assign(draft, d.profiles[v] || {});       // a new profile starts from its own limits
      drawRules();
    });
    if (keep) { const el = b.querySelector('#' + keep); if (el) el.focus(); }
  };
  const load = async () => {
    try {
      const res = await getJSON('/api/panel/worker?fresh=1');
      if (gone) return;
      d = res.data;
      if (!d) throw new Error(res.summary || 'no data');
      if (!draft || same(draft, d.settings)) draft = JSON.parse(JSON.stringify(d.settings));
      drawNow(); drawPair(); drawRules();
    } catch (e) {
      bodyOf(root, 'wk-now').innerHTML = unavailable('the Worker (' + (e.message || e) + ')');
      bodyOf(root, 'wk-rules').innerHTML = '';
      bodyOf(root, 'wk-pair').innerHTML = '';
    }
  };

  const change = e => {
    const t = e.target;
    if (!draft || (e.type === 'input' && !isTyped(t))) return;
    if (t.dataset.k) { const v = parseFloat(t.value); if (!Number.isNaN(v)) draft[t.dataset.k] = Number.isInteger(d.settings[t.dataset.k]) ? Math.round(v) : v; }
    else if (t.id === 'wk-fallback') draft.fallback = t.value ? t.value.split(',') : [];
    else if (t.id === 'wk-wait') draft.wait_sec = Math.max(0, Math.min(1440, parseInt(t.value, 10) || 0)) * 60;
    else if (t.id === 'wk-hours') draft.active_hours = t.value.trim();
    else if (t.id === 'wk-unload') draft.unload_idle_min = Math.max(0, Math.min(1440, parseInt(t.value, 10) || 0));
    else if (t.id === 'wk-ac') draft.require_ac = t.checked;
    else if (t.id === 'wk-fs') draft.block_fullscreen = t.checked;
    else if (t.id === 'wk-progs') draft.blocked_programs = t.value.split('\n').map(x => x.trim()).filter(Boolean);
    else return;
    if (isTyped(t)) settle(bodyOf(root, 'wk-rules'), t, formHtml(d, draft), e.type === 'change'); else drawRules();
  };
  const click = async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    try {
      if (b.id === 'wk-check') {
        checking = true; drawNow();
        const r = await post(URL_ACT('check'), {});
        checking = false;
        if (gone) return;
        Object.assign(d, r); drawNow();
      } else if (b.dataset.pause !== undefined) {
        b.disabled = true;
        const r = await post(URL_ACT('pause'), { minutes: b.dataset.pause ? Number(b.dataset.pause) : null });
        toast(r.message || 'Paused'); await load();
      } else if (b.id === 'wk-resume') {
        b.disabled = true;
        const r = await post(URL_ACT('resume'), {});
        toast(r.message || 'Resumed'); await load();
      } else if (b.id === 'wk-pair') {
        b.disabled = true;
        pairFresh = await post(URL_ACT('pair_start'), {});
        await load();
      } else if (b.id === 'wk-pair-cancel') {
        b.disabled = true;
        const r = await post(URL_ACT('pair_cancel'), {});
        pairFresh = null; toast(r.message || 'Cancelled'); await load();
      } else if (b.id === 'wk-reset') { draft = JSON.parse(JSON.stringify(d.settings)); drawRules(); }
      else if (b.id === 'wk-save') {
        b.disabled = true;
        const r = await act('save', { changes: draft });
        if (r) { toast(r.message || 'Saved'); draft = null; await load(); } else b.disabled = false;
      }
    } catch (err) {
      checking = false; if (d) drawNow();
      toast((err.data && err.data.error) || err.message || 'That did not work'); b.disabled = false;
    }
  };
  root.addEventListener('input', change);
  root.addEventListener('change', change);
  root.addEventListener('click', click);
  load();
  return () => { gone = true; root.removeEventListener('input', change); root.removeEventListener('change', change); root.removeEventListener('click', click); };
}
