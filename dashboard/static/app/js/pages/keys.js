// keys.js - Settings > Services and keys (2 Dec 2026). Each install brings its own keys and contact; nothing defaults to anyone else's.
// Data and actions: panels/keys.py (list, set, clear, cookie, test). A saved key is never sent back to the browser: rows show
// where the value comes from and at most its last 4 characters. Paste fields are type=password with autocomplete off.
// 19 Dec 2026 (roadmap 61, owner's notes): a row is green only when a test reached its service with the saved value ("Works");
// "Saved, not tested" stays grey. Rows marked auto are tested right after Save; ntfy and the webhook send a real test alert,
// and the backup runs restic, so those only test when pressed.
import { esc, age, codeText } from '../util.js';
import { post } from '../api.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';

const URL_ACT = a => '/api/action/keys/' + a;
const SOURCE = {
  env: 'Set by an environment variable',
  settings: 'Saved here',
  'older key file': 'From an older key file next to Sonomill',
  'config.json': 'From config.json (sources.musicbrainz_contact)',
};

const TEST_LABEL = { auto: 'Test', button: 'Test', send: 'Send a test alert' };

function testState(r) {
  const t = r.test;
  if (!r.set) return statusPill(r.id === 'musicbrainz_contact' ? 'warn' : 'idle', 'Not set');
  if (!t || t.ok == null) return statusPill('idle', 'Saved, not tested');
  return t.ok ? statusPill('ok', 'Works') : statusPill('bad', 'Not working');
}

function testLine(r) {
  const t = r.test;
  if (!r.set || !t || !t.why) return '';
  const when = t.at ? `Checked ${esc(age(Date.now() / 1000 - t.at))} ago: ` : '';
  return `<p class="kx-test ${t.ok === false ? 'bad' : ''}" role="status">${when}${esc(t.why)}</p>`;
}

// 22 Dec 2026 (roadmap 63, owner's notes): the hosted AI key works together with an address and a model, which are on AI models.
const MORE = { ai_api_key: '<a class="btn sm" href="#/settings/models">Address and model</a>' };

function keyRow(r) {
  const state = testState(r);
  const shown = r.set ? `<span class="num">${esc(r.shown)}</span> <span class="faint">${esc(SOURCE[r.source] || r.source)}</span>` : '';
  const help = (r.get_url ? `<a href="${esc(r.get_url)}" target="_blank" rel="noopener noreferrer">${r.kind === 'contact' ? 'Why MusicBrainz asks' : 'Get a key'} ${icon('external-link')}</a> ` : '') + codeText(r.get_hint || '');
  const type = r.kind === 'secret' ? 'password' : 'text';
  const field = r.editable
    ? `<form class="kx-form" data-id="${esc(r.id)}" autocomplete="off">
        <label class="kx-lab" for="kx-${esc(r.id)}">${r.set ? 'Replace with' : (r.kind === 'contact' ? 'Your e-mail or web address' : 'Paste the key')}</label>
        <div class="kx-inrow"><input class="inp plain" id="kx-${esc(r.id)}" name="value" type="${type}" ${type === 'text' ? 'inputmode="email"' : ''}
          autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="512" placeholder="${esc(r.placeholder || (r.kind === 'secret' ? 'Paste the key' : ''))}">
        <button type="submit" class="btn pri sm">Save</button>
        ${r.set && r.source === 'settings' ? '<button type="button" class="btn sm" data-clear>Remove</button>' : ''}</div></form>`
    : `<p class="sx-foot">Change it in the environment variable <code>${esc(r.env)}</code> (Docker: the .env file), then restart.</p>`;
  return `<li class="kx-row" id="kxr-${esc(r.id)}"><div class="kx-info">
    <div class="kx-head"><b>${esc(r.label)}</b>${state}${r.local_only ? '<span class="faint kx-own">Owner only</span>' : ''}</div>
    <p class="muted kx-what">${codeText(r.what)}</p>
    ${shown ? `<p class="kx-shown">${shown}</p>` : ''}
    ${testLine(r)}
    ${r.set && r.test_kind ? `<p class="kx-tests"><button type="button" class="btn sm" data-test="${esc(r.id)}">${esc(TEST_LABEL[r.test_kind] || 'Test')}</button> ${MORE[r.id] || ''}</p>` : (MORE[r.id] ? `<p class="kx-tests">${MORE[r.id]}</p>` : '')}
    <p class="sx-foot">Used by: ${esc(r.used_by)}${help ? '. ' + help : ''}</p></div>
    ${field}</li>`;
}

function cookieRow(r, owner) {
  const state = r.set ? statusPill('ok', 'Set') : statusPill('idle', 'Off');
  const body = owner && r.editable
    ? `<form class="kx-cookie" data-id="${esc(r.id)}" autocomplete="off"><label class="kx-lab" for="kc-${esc(r.id)}">Browser name or cookies.txt path</label>
        <div class="kx-inrow"><input class="inp plain" id="kc-${esc(r.id)}" name="value" type="text" spellcheck="false" maxlength="400" value="${esc(r.value || '')}" placeholder="empty = no cookies">
        <button type="submit" class="btn pri sm">Save</button></div></form>`
    : `<p class="sx-foot">${r.source === 'env' ? 'Set by an environment variable.' : 'Changed from the server PC, the owner’s devices or the Admin tab.'}</p>`;
  return `<li class="kx-row"><div class="kx-info"><div class="kx-head"><b>${esc(r.label)}</b>${state}</div>
    <p class="muted kx-what">${esc(r.what)} ${r.get_url ? `<a href="${esc(r.get_url)}" target="_blank" rel="noopener noreferrer">How to export cookies ${icon('external-link')}</a>` : ''}</p></div>${body}</li>`;
}

export function mount(root) {
  let alive = true;
  root.innerHTML = `<div class="kx">
    <section class="card" aria-labelledby="kx-t"><div class="chead"><span class="ico">${icon('lock')}</span><div class="ct"><h3 id="kx-t">Services and keys</h3>
      <div class="sum">Your own keys and contact for the outside services Sonomill talks to. Nothing here comes preset.</div></div></div>
      <div id="kx-body"><p class="calm">Loading…</p></div></section>
    <section class="card" aria-labelledby="kx-c"><div class="chead"><span class="ico">${icon('shield')}</span><div class="ct"><h3 id="kx-c">Download logins</h3>
      <div class="sum">Cookies are full logins to your accounts. Keep cookie files private.</div></div></div>
      <div id="kx-cookies"><p class="calm">Loading…</p></div></section></div>`;
  const body = root.querySelector('#kx-body'), cbody = root.querySelector('#kx-cookies');

  async function load() {
    try {
      const d = await post(URL_ACT('list'), {});
      if (!alive) return;
      body.innerHTML = `<ul class="kx-list">${d.rows.map(keyRow).join('')}</ul>
        <p class="sx-foot">Saved keys stay on this server in <code>${esc(d.store)}</code> and are never shown again in full. An environment variable
        <code>SONO_&lt;NAME&gt;</code> wins over a key saved here. Changes apply from each job’s next run.</p>`;
      cbody.innerHTML = `<ul class="kx-list">${d.cookies.map(r => cookieRow(r, d.owner)).join('')}</ul>`;
    } catch (e) {
      if (!alive) return;
      body.innerHTML = `<p class="calm">Unavailable: ${esc(e.message || e)}</p>`;
      cbody.innerHTML = '';
    }
  }

  async function act(name, payload) {
    try {
      const r = await post(URL_ACT(name), payload);
      toast(r.message || 'Saved');
      await load();
      if (name === 'set' && r.row && r.row.test_kind === 'auto') return act('test', { id: r.row.id });
    } catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        if (!await confirmDialog({ title: 'Remove this key?', message: e.data.needs_confirm, confirmLabel: 'Remove', danger: true })) return;
        return act(name, Object.assign({}, payload, { confirmed: true }));
      }
      toast(e.message || 'Not saved');
    }
  }

  const onSubmit = ev => {
    const f = ev.target.closest('form.kx-form, form.kx-cookie');
    if (!f) return;
    ev.preventDefault();
    const inp = f.querySelector('input[name=value]'), value = inp.value.trim();
    if (f.classList.contains('kx-cookie')) { act('cookie', { id: f.dataset.id, value }); return; }
    if (!value) { toast('Paste a value first, or use Remove.'); inp.focus(); return; }
    inp.value = '';                                   // the key leaves the page as soon as it is sent
    act('set', { id: f.dataset.id, value });
  };
  const onClick = ev => {
    const t = ev.target.closest('[data-test]');
    if (t) {
      const label = t.textContent;
      t.disabled = true;                                // a button stays disabled while its own request runs
      t.textContent = 'Testing…';
      act('test', { id: t.dataset.test }).finally(() => { t.disabled = false; t.textContent = label; });
      return;
    }
    const b = ev.target.closest('[data-clear]');
    if (!b) return;
    act('clear', { id: b.closest('form').dataset.id });
  };
  root.addEventListener('submit', onSubmit);
  root.addEventListener('click', onClick);
  load();
  return () => { alive = false; root.removeEventListener('submit', onSubmit); root.removeEventListener('click', onClick); };
}
