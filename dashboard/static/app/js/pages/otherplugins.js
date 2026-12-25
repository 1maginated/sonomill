// otherplugins.js - Navidrome's other plugins on Settings > Navidrome (navidromesettings.js), 25 Dec 2026 (roadmap 78l): on or off, who
// and which libraries each one is for, what it may do, and its error. Data and actions: panels/nd_plugins.py.
import { esc } from '../util.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, subOf, waiting, unavailable } from '../ui/sections.js';
import { addressOf } from '../ui/navidromelink.js';
import { ask, whyNot, toggle } from './listenershared.js';

const picks = (id, kind, title, allWords, now, list) => `<fieldset class="op-pick" data-kind="${kind}"><legend><b>${title}</b></legend>
  <label class="lx-feat" for="${id}-all"><input type="checkbox" id="${id}-all" data-all${now.all ? ' checked' : ''}><span><b>${allWords}</b></span></label>
  <div class="lx-feats" data-some${now.all ? ' hidden' : ''}>${list.map((x, i) => `<label class="lx-feat" for="${id}-${i}"><input type="checkbox" id="${id}-${i}" data-one="${esc(x.id)}"${now.ids.includes(x.id) ? ' checked' : ''}><span><b>${esc(x.name)}</b>${x.login && x.login !== x.name ? `<small>${esc(x.login)}</small>` : ''}</span></label>`).join('')}</div></fieldset>`;

function rowHtml(p, i, d, base, open) {
  const id = 'op-' + i, by = [p.version && 'version ' + p.version, p.author && 'by ' + p.author].filter(Boolean).join(', ');
  const more = (key, title, body) => `<details class="lx-more" data-more="${esc(p.id + ':' + key)}"${open(p.id + ':' + key) ? ' open' : ''}><summary>${title}</summary>${body}</details>`;
  return `<li class="ls-row" data-plugin="${esc(p.id)}"><div class="ls-top"><div class="sm-n"><b>${esc(p.name)}</b><span class="muted">${esc(by)}</span></div>${toggle(p.name, 'data-on', p.on)}</div>
    ${p.error ? `<p class="calm">${icon('triangle-alert')}<span>Navidrome says: ${esc(p.error)}</span></p>` : ''}
    ${p.about ? `<p class="muted">${esc(p.about)}</p>` : ''}
    ${p.people || p.libs ? more('for', 'Who and what it is for', `<form data-scope>${p.people ? picks(id + '-p', 'people', 'People', 'Everyone', p.people, d.people) : ''}${p.libs ? picks(id + '-l', 'libs', 'Libraries', 'All libraries', p.libs, d.libs) : ''}
      ${p.libs && p.libs.write !== null ? `<label class="lx-feat" for="${id}-w"><input type="checkbox" id="${id}-w" data-write${p.libs.write ? ' checked' : ''}><span><b>May change files</b><small>Off: it can only read them.</small></span></label>` : ''}
      <div class="lx-btns"><button class="btn">Save</button></div></form>`) : ''}
    ${p.may.length ? more('may', 'What it may do', `<ul class="op-may">${p.may.map(m => `<li><b>${esc(m.what)}</b>${m.why ? `<span class="muted">${esc(m.why)}</span>` : ''}</li>`).join('')}</ul><p class="sx-foot">The reasons are the plugin's own words.</p>`) : ''}
    ${p.form || p.site ? `<p class="sx-foot op-links">${p.form ? `<a href="${esc(`${base}/app/#/plugin/${encodeURIComponent(p.id)}/show`)}" target="_blank" rel="noreferrer">Its own settings, in Navidrome ${icon('external-link')}</a>` : ''}${p.site ? `<a href="${esc(p.site)}" target="_blank" rel="noopener noreferrer">Its web page ${icon('external-link')}</a>` : ''}</p>` : ''}</li>`;
}

export function listHtml(d, base = '', open = () => false) {
  if (d.error) return `<p class="calm">${icon('triangle-alert')}<span>${esc(d.error)}</span></p>`;
  if (!d.on) return '<p class="muted">Plugins are off in Navidrome, or it is older than 0.64.</p>';
  return `${d.plugins.length ? `<ul class="kx-list ls-list">${d.plugins.map((p, i) => rowHtml(p, i, d, base, open)).join('')}</ul>` : '<p class="muted">No other plugins.</p>'}
    <div class="lx-btns"><button type="button" class="btn" data-look>Look for new ones</button></div>
    <p class="sx-foot">To add one, put its <code>.ndp</code> file into ${d.folder ? `<code>${esc(d.folder)}</code>` : "Navidrome's plugins folder"}. A new one starts switched off, and so does one whose file was replaced.</p>`;
}

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx">${section({ id: 'op', ic: 'puzzle', title: 'Other plugins', sub: 'made by others, running inside Navidrome', cls: 'full', body: waiting('Asking Navidrome') })}</div>`;
  const box = bodyOf(root, 'op'), opened = new Set();
  let gone = false;
  const draw = d => {
    if (gone) return;
    const on = d.plugins.filter(p => p.on).length;
    box.innerHTML = listHtml(d, d.place ? addressOf(d.place) : '', k => opened.has(k));
    subOf(root, 'op').textContent = d.plugins.length ? `${on} of ${d.plugins.length} on` : 'made by others, running inside Navidrome';
  };
  const load = () => getJSON('/api/panel/nd_plugins?fresh=1').then(r => { if (!r.data) throw new Error(r.summary || 'no data'); draw(r.data); });
  load().catch(e => { if (!gone) box.innerHTML = unavailable('the other plugins (' + (e.message || e) + ')'); });
  const run = async (b, action, body, label) => {
    if (b.disabled) return;
    b.disabled = true;
    try { const r = await ask('/api/action/nd_plugins/' + action, body, 'Please confirm', label); if (r) { toast(r.message); draw(r.data); return; } }
    catch (err) { toast(whyNot(err)); if (!gone) await load().catch(() => {}); }       // a plugin that didn't start now has its error
    b.disabled = false;
  };
  const idOf = el => el.closest('[data-plugin]').dataset.plugin;
  const click = e => {
    const t = e.target.closest('[data-on]'), l = e.target.closest('[data-look]');
    if (l) run(l, 'look', {});
    else if (t && t.getAttribute('aria-pressed') !== 'true') run(t, 'switch', { id: idOf(t), on: t.dataset.on === '1' }, 'Yes, switch it on');
  };
  const change = e => { if (e.target.matches('[data-all]')) e.target.closest('fieldset').querySelector('[data-some]').hidden = e.target.checked; };
  const submit = e => {
    const f = e.target; if (!f.matches('[data-scope]')) return;
    e.preventDefault();
    const w = f.querySelector('[data-write]'), body = { id: idOf(f), write: w ? w.checked : null };
    f.querySelectorAll('fieldset').forEach(s => { body[s.dataset.kind] = s.querySelector('[data-all]').checked ? 'all' : [...s.querySelectorAll('[data-one]:checked')].map(i => i.dataset.one); });
    run(f.querySelector('button'), 'scope', body, 'Yes, save');
  };
  const fold = e => { const k = e.target.dataset && e.target.dataset.more; if (k) opened[e.target.open ? 'add' : 'delete'](k); };       // drawn again as it was left
  root.addEventListener('click', click); root.addEventListener('change', change); root.addEventListener('submit', submit); root.addEventListener('toggle', fold, true);
  return () => { gone = true; root.removeEventListener('click', click); root.removeEventListener('change', change); root.removeEventListener('submit', submit); root.removeEventListener('toggle', fold, true); };
}
