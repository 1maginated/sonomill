// personaccount.js - a person's Navidrome account and the apps they play with, on their card on Listeners > People (24 Dec 2026,
// roadmap 78i): name, email, admin, and per app a limit on the sound quality. Also the accounts nobody registered here.
// Data and actions: panels/nd_people.py. listeners.js draws and refreshes; what these buttons do is wired here.
import { esc } from '../util.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, plural, waiting, ago } from '../ui/sections.js';
import { ask, whyNot, toggle } from './listenershared.js';

export const PANEL = 'nd_people';
const OLD_DAYS = 60;                                    // apps nobody used for this long are folded away
const OFFERED = [320, 256, 192, 160, 128, 96, 64];      // Navidrome knows a few more; one that is set already is added to the list
const mbAnHour = k => Math.round(k * 0.45);             // kilobits a second for 3600 s, in megabytes
const since = t => (Date.now() - Date.parse(t)) / 1000;

const opts = (list, cur) => list.map(([v, t]) => `<option value="${esc(v)}"${String(v) === String(cur) ? ' selected' : ''}>${esc(t)}</option>`).join('');
const rates = cur => [[0, 'No limit'], ...[...new Set([...OFFERED, cur])].filter(Boolean).sort((a, b) => b - a).map(k => [k, `${k} kbps, ${mbAnHour(k)} MB an hour`])];

function appRow(a, d, open, login) {
  const key = `app:${login}:${a.id}`, on = open(key);
  return `<li class="pa-app" data-app="${esc(a.id)}"><div class="pa-top"><div class="sm-n"><b>${esc(a.name)}</b><span class="muted">${esc([a.device, a.seen ? 'used ' + ago(since(a.seen)) : 'never used'].filter(Boolean).join(', '))}</span></div>
      <label class="pa-pick"><span>At most</span><select class="inp" data-pa-set="bitrate" aria-label="Highest sound quality for ${esc(a.name)}">${opts(rates(a.bitrate), a.bitrate)}</select></label></div>
    <details class="lx-more" data-more="${esc(key)}" data-drawn="${on ? 1 : 0}"${on ? ' open' : ''}><summary>More for this app</summary><div class="pa-more">
      ${d.formats.length ? `<label class="lx-num"><span><b>Sound format</b><small>One format for every song, for an app that can't play some.</small></span><select class="inp" data-pa-set="format">${opts([['', 'As the app asks'], ...d.formats.map(f => [f.id, 'Always ' + f.name])], a.format)}</select></label>` : ''}
      <label class="lx-feat"><input type="checkbox" data-pa-set="plays"${a.plays ? ' checked' : ''}><span><b>Pass plays on</b><small>To their Last.fm or ListenBrainz, if they connected one under You > Your music apps. Sonomill counts the plays either way.</small></span></label>
      <div class="lx-btns"><button type="button" class="btn" data-pa="forget">Take off the list</button></div></div></details></li>`;
}

export function appsHtml(a, d, open = () => false) {
  if (!a.apps.length) return '<h4 class="lx-h">Apps and devices</h4><p class="muted">No app has signed in yet.</p>';
  const old = a.apps.filter(x => !x.seen || since(x.seen) > OLD_DAYS * 86400), now = a.apps.filter(x => !old.includes(x)), key = 'old:' + a.login, on = open(key);
  const list = l => `<ul class="kx-list pa-list">${l.map(x => appRow(x, d, open, a.login)).join('')}</ul>`;
  return `<h4 class="lx-h">Apps and devices</h4>${now.length ? list(now) : ''}
    ${old.length ? `<details class="lx-more" data-more="${esc(key)}" data-drawn="${on ? 1 : 0}"${on ? ' open' : ''}><summary>${old.length} not used for ${OLD_DAYS} days</summary>${list(old)}</details>` : ''}
    <p class="sx-foot">A limit saves mobile data. It counts for songs an app streams, not for songs it downloads, and an app that asks for the original file still gets it. After an update an app can show up as a new one, without its limit.</p>`;
}

export function accountHtml(a) {
  const id = 'pa-' + a.login.replace(/[^\w-]/g, '_');
  return `<h4 class="lx-h">Navidrome account</h4><p class="muted">Signs in as <b>${esc(a.login)}</b>${a.seen ? `, last seen ${esc(ago(since(a.seen)))}` : ', never signed in'}.</p>
    <div class="lx-nums lx-gap"><label class="lx-num" for="${id}-n"><span><b>Name</b><small>What they see on their own pages.</small></span><input class="inp plain" id="${id}-n" data-pa-name type="text" maxlength="60" autocomplete="off" value="${esc(a.name)}"></label>
      <label class="lx-num" for="${id}-e"><span><b>Email</b><small>Optional. Sonomill sends nothing to it.</small></span><input class="inp plain" id="${id}-e" data-pa-email type="email" maxlength="200" autocomplete="off" value="${esc(a.email)}"></label></div>
    <div class="lx-btns"><button type="button" class="btn" data-pa="person">Save name and email</button></div>
    <div class="switchrow lx-gap"><div><b>Admin</b><div class="muted">${a.lock ? esc(a.lock) : "Can change everything here, and sees everybody's music in Navidrome."}</div></div>${a.lock ? '<span class="tag solid">Admin</span>' : toggle(`${a.name || a.login} is an admin`, 'data-pa-admin', a.admin)}</div>`;
}

// what goes on the card of somebody registered here; nd = the panel's data, null while it loads
export function personHtml(uid, nd, open) {
  if (!nd) return `<h4 class="lx-h">Apps and devices</h4>${waiting('Asking Navidrome')}`;
  if (nd.error) return `<h4 class="lx-h">Apps and devices</h4><p class="calm-line">${icon('triangle-alert')}${esc(nd.error)}</p>`;
  const a = nd.accounts.find(x => x.uid === uid);
  return a ? `<div data-pa-login="${esc(a.login)}">${appsHtml(a, nd, open)}${accountHtml(a)}</div>` : '';
}

export function othersCard(nd, open) {
  const l = nd && !nd.error ? nd.accounts.filter(a => !a.uid) : [];
  if (!l.length) return '';
  return section({ id: 'pa-others', ic: 'users', title: 'Other Navidrome accounts', sub: "they can sign in, but Sonomill makes nothing for them", cls: 'full',
    body: l.map(a => { const key = 'nd:' + a.login, on = open(key); return `<details class="lx-more pa-other" data-more="${esc(key)}" data-drawn="${on ? 1 : 0}"${on ? ' open' : ''}><summary><span>${esc(a.name || a.login)}${a.admin ? ' <span class="tag">Admin</span>' : ''}${a.ours ? ' <span class="tag">Used by Sonomill</span>' : ''} <span class="faint">${a.apps.length} ${plural(a.apps.length, 'app', 'apps')}</span></span></summary>
      <div data-pa-login="${esc(a.login)}">${appsHtml(a, nd, open)}${accountHtml(a)}</div></details>`; }).join('') +
      '<p class="sx-foot">To make mixes and playlists for one of them, <a href="#/listeners/add">add them</a> and pick "They already have one".</p>' });
}

// got(data) hears what every change came to. A pick for an app is saved at once; the rest has its button and asks first.
export function wire(root, got) {
  const send = async (el, action, body, label) => {
    if (el.disabled) return false;
    el.disabled = true;
    let ok = false;
    try { const r = await ask(`/api/action/${PANEL}/${action}`, body, 'Please confirm', label); if (r) { ok = true; toast(r.message); got(r.data, el, action); } }
    catch (e) { toast(whyNot(e)); }
    el.disabled = false;
    return ok;
  };
  const of = el => el.closest('[data-pa-login]');
  const click = e => {
    const b = e.target.closest('[data-pa],[data-pa-admin]'); if (!b) return;
    const box = of(b), login = box.dataset.paLogin;
    if (b.dataset.paAdmin !== undefined) {
      const on = b.dataset.paAdmin === '1';
      if (b.getAttribute('aria-pressed') !== 'true') send(b, 'admin', { login, on }, on ? 'Yes, make them an admin' : 'Yes, take it away')
        .then(ok => { if (ok) b.parentElement.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x === b))); });   // a card with something typed in it isn't redrawn
    }
    if (b.dataset.pa === 'person') send(b, 'person', { login, name: box.querySelector('[data-pa-name]').value, email: box.querySelector('[data-pa-email]').value }, 'Yes, save');
    else if (b.dataset.pa === 'forget') send(b, 'forget_app', { login, id: b.closest('[data-app]').dataset.app }, 'Yes, take it off');
  };
  const change = async e => {
    const i = e.target; if (!i.matches('[data-pa-set]')) return;
    const k = i.dataset.paSet, v = k === 'plays' ? i.checked : k === 'bitrate' ? Number(i.value) : i.value;
    const was = k === 'plays' ? i.defaultChecked : (Array.from(i.options).find(o => o.defaultSelected) || i.options[0]).value;
    if (!(await send(i, 'app', { login: of(i).dataset.paLogin, id: i.closest('[data-app]').dataset.app, [k]: v }))) { if (k === 'plays') i.checked = was; else i.value = was; }
    else if (k === 'plays') i.defaultChecked = v;            // a card with something typed in it isn't redrawn, so this is the saved value now
    else Array.from(i.options).forEach(o => { o.defaultSelected = o.value === String(v); });
  };
  root.addEventListener('click', click); root.addEventListener('change', change);
  return () => { root.removeEventListener('click', click); root.removeEventListener('change', change); };
}
