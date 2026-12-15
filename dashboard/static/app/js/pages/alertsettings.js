// alertsettings.js - Settings > Alerts (14 Dec 2026, roadmap item 39). Which health checks reach the phone and from which
// level, how often a problem is repeated, a test button, and a short guide to setting up ntfy on a phone.
// Data and actions: panels/alert_settings.py (list, save, test). Choices are saved in config.json "alerts"; the addresses
// stay in Settings > Services & keys and never reach this page.
import { esc } from '../util.js';
import { post } from '../api.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { ago } from '../ui/sections.js';

const URL_ACT = a => '/api/action/alert_settings/' + a;
const WORDS = { warn: 'Warnings and problems', bad: 'Problems only', off: 'Off' };

function when(t) {
  if (!t) return '';
  const d = new Date(t * 1000);
  return isNaN(d) ? '' : d.toLocaleString(undefined, { weekday: 'short', hour: '2-digit', minute: '2-digit' });
}

const NAMES = { ntfy: 'ntfy', webhook: 'Webhook', heartbeat: 'Check-in' };
const TO = { ntfy: 'ntfy', webhook: 'the webhook', heartbeat: 'the check-in address' };
const failed = r => !!(r && r.fail_at && r.fail_at >= (r.ok_at || 0));

// 15 Dec 2026: what happened to the last message each address was sent, not only whether an address is set.
export function targetPill(kind, r, now = Date.now() / 1000) {
  const n = NAMES[kind];
  if (failed(r)) return statusPill('warn', n + ': last send failed');
  if (r && r.ok_at) return statusPill('ok', n + ': last one went through ' + ago(Math.max(0, now - r.ok_at)));
  return statusPill('info', n + ' set, nothing sent yet');
}

export function failNote(delivery) {
  const bad = Object.entries(delivery || {}).filter(([, r]) => failed(r));
  if (!bad.length) return '';
  const lines = bad.map(([k, r]) => `The last message to ${esc(TO[k])} failed on ${esc(when(r.fail_at))}: ${esc(r.why || 'sending failed')}.`).join(' ');
  return `<p class="sx-foot al-fail" role="status">${lines} Check the address in <a href="#/settings/keys">Services &amp; keys</a>,
    then send a test.</p>`;
}

function checkRow(c, usual) {
  const id = esc(c.key.replace(/[^a-z0-9]/gi, '-'));
  const opt = (v, label) => `<option value="${v}"${c.choice === v ? ' selected' : ''}>${esc(label)}</option>`;
  return `<li class="al-row" data-key="${esc(c.key)}">
    <div class="al-text"><label class="al-name" for="al-${id}">${esc(c.name)}</label>
      <p class="sx-foot">${esc(c.what)}${c.last_sent ? ' Last sent ' + esc(when(c.last_sent)) + '.' : ''}</p></div>
    <select class="inp plain al-pick" id="al-${id}" data-check>
      ${opt('default', 'Usual (' + WORDS[usual].toLowerCase() + ')')}${opt('warn', WORDS.warn)}${opt('bad', WORDS.bad)}${opt('off', WORDS.off)}
    </select>
  </li>`;
}

function guide(t) {
  const set = t.ntfy || t.webhook;
  return `<details class="al-guide"${set ? '' : ' open'}><summary>Set up alerts on your phone</summary>
    <ol class="al-steps">
      <li>Install the free <b>ntfy</b> app on your phone (Android or iPhone). No account is needed.</li>
      <li>In the app, tap <b>+</b> and subscribe to a topic with a long name nobody could guess, for example
        <code>sonomill-</code> followed by random letters. Anyone who knows the name can read the alerts.</li>
      <li>Open <a href="#/settings/keys">Settings, Services &amp; keys</a> and paste <code>https://ntfy.sh/</code> and your topic
        name as <b>Phone alerts (ntfy)</b>.</li>
      <li>Come back here and press <b>Send a test</b>. It should arrive within a few seconds.</li>
    </ol>
    <p class="sx-foot">Discord, Slack or another service works too: paste its webhook address as <b>Alert webhook</b> in the same
      place. For a warning when the whole server is off, see <b>Check-in address</b> there.</p></details>`;
}

export function mount(root) {
  let alive = true;
  root.innerHTML = `<section class="card" aria-labelledby="al-t"><div class="chead"><span class="ico">${icon('bell')}</span><div class="ct">
      <h3 id="al-t">Alerts</h3><div class="sum">Which problems reach your phone, and how often you're reminded.</div></div></div>
    <div id="al-body"><p class="calm">Loading…</p></div></section>`;
  const body = root.querySelector('#al-body');

  function draw(d) {
    const t = d.targets, dl = d.delivery || {};
    const where = t.ntfy || t.webhook;
    const pills = ['ntfy', 'webhook', 'heartbeat'].filter(k => t[k]).map(k => targetPill(k, dl[k])).join('');
    body.innerHTML = `
      <div class="al-where">${where ? pills : statusPill('info', 'No phone alerts set up') + (t.heartbeat ? targetPill('heartbeat', dl.heartbeat) : '')}
        <button type="button" class="btn sm" data-test${where ? '' : ' disabled'}>Send a test</button></div>
      ${failNote(dl)}
      ${guide(t)}
      <div class="al-main">
        <label class="al-on"><input type="checkbox" data-f="enabled"${d.enabled ? ' checked' : ''}> <b>Send alerts</b></label>
        <span class="al-field"><label class="al-lab" for="al-min">Usual level</label>
          <select class="inp plain" id="al-min" data-f="min_level">
            <option value="warn"${d.min_level === 'warn' ? ' selected' : ''}>${WORDS.warn}</option>
            <option value="bad"${d.min_level === 'bad' ? ' selected' : ''}>${WORDS.bad}</option></select></span>
        <span class="al-field"><label class="al-lab" for="al-rep">Remind me every</label>
          <input class="inp plain al-short" id="al-rep" type="number" min="1" max="168" step="1" data-f="repeat_hours" value="${esc(d.repeat_hours)}"> hours</span>
      </div>
      <ul class="al-list">${d.checks.map(c => checkRow(c, d.min_level)).join('')}</ul>
      <div class="al-act"><button type="button" class="btn pri sm" data-save>Save</button></div>
      <p class="sx-foot">A problem is sent once, again after the reminder time if it lasts, and once more when it's fixed. Security
        changes and password reset requests always reach you, so they aren't listed here.</p>`;
    body.dataset.before = JSON.stringify(read());
  }

  function read() {
    const out = {
      enabled: body.querySelector('[data-f=enabled]').checked,
      min_level: body.querySelector('[data-f=min_level]').value,
      repeat_hours: Number(body.querySelector('[data-f=repeat_hours]').value),
      checks: {},
    };
    body.querySelectorAll('.al-row').forEach(li => { out.checks[li.dataset.key] = li.querySelector('[data-check]').value; });
    return out;
  }

  function changes() {
    const before = JSON.parse(body.dataset.before || '{}'), now = read(), out = {};
    for (const k of ['enabled', 'min_level', 'repeat_hours']) if (now[k] !== before[k]) out[k] = now[k];
    const ch = {};
    for (const [k, v] of Object.entries(now.checks)) if ((before.checks || {})[k] !== v) ch[k] = v;
    if (Object.keys(ch).length) out.checks = ch;
    return out;
  }

  async function load() {
    try {
      const d = await post(URL_ACT('list'), {});
      if (alive) draw(d);
    } catch (e) {
      if (alive) body.innerHTML = `<p class="calm">Unavailable: ${esc(e.message || e)}</p>`;
    }
  }

  async function act(name, payload) {
    try {
      const r = await post(URL_ACT(name), payload);
      toast(r.message || 'Done');
      if (r.data && alive) draw(r.data);
    } catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        if (!await confirmDialog({ title: 'Change alerts?', message: e.data.needs_confirm, confirmLabel: 'Save' })) return;
        return act(name, Object.assign({}, payload, { confirmed: true }));
      }
      toast(e.message || 'Not saved');
      if (name === 'test' && alive) load();     // a failed test is recorded too, so show it
    }
  }

  const onClick = ev => {
    if (ev.target.closest('[data-test]')) act('test', {});
    else if (ev.target.closest('[data-save]')) {
      const c = changes();
      if (!Object.keys(c).length) { toast('Nothing changed.'); return; }
      act('save', { changes: c });
    }
  };
  root.addEventListener('click', onClick);
  load();
  return () => { alive = false; root.removeEventListener('click', onClick); };
}
