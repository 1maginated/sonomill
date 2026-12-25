// navidromesettings.js - Settings > Navidrome (#/settings/navidrome), 24 Dec 2026 (roadmap 78g). First the settings of Navidrome that
// stop something in Sonomill, if there are any, then the Sonomill plugin (bridgesettings.js), the other plugins (otherplugins.js), links to the pages that are still only in
// Navidrome, and its server settings as a list to search. Data: panels/navidrome_settings.py. Only its address is saved here; the card that changes
// Navidrome's settings is navidromechange.js (roadmap 78m).
import { esc } from '../util.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { addressOf } from '../ui/navidromelink.js';
import { section, bodyOf, subOf, waiting, unavailable } from '../ui/sections.js';
import { ask, whyNot } from './listenershared.js';
import { mount as bridge } from './bridgesettings.js';
import { mount as others } from './otherplugins.js';
import { mount as change } from './navidromechange.js';

const how = (where, code, then) => `<p class="sx-foot">In ${where}, then ${then}:</p>
  <p class="nv-line"><code>${esc(code)}</code><button type="button" class="btn sm" data-copy="${esc(code)}">Copy</button></p>`;
// docker: true, false, or null when it isn't known, which shows both
const line = (l, docker) => (!l ? '' : (docker === false ? '' : how('<code>docker-compose.yml</code>, under <b>environment</b> of navidrome', l.env, 'make the container again'))
  + (docker ? '' : how('<code>navidrome.toml</code>', l.file, 'restart Navidrome')));

export function linksHtml(d, base) {
  const p = d.place;
  return `<p class="nv-open"><a class="btn pri" href="${esc(base)}/app/" target="_blank" rel="noreferrer">${icon('external-link')}Open Navidrome</a><span class="muted">${esc(base)}</span></p>
    <ul class="sx-list nv-links">${d.links.map(l => {
    const words = `<span class="sm-n"><b>${esc(l.name)}</b><span class="muted">${esc(l.off ? `Switched off in Navidrome (${l.off}).` : l.what)}</span></span>`;
    return `<li>${l.off ? `<span class="sm-set nv-off">${words}</span>` : `<a class="sm-set" href="${esc(base + l.to)}" target="_blank" rel="noreferrer">${words}${icon('external-link')}</a>`}</li>`;
  }).join('')}</ul>
    <p class="sx-foot">These open in a new tab. Navidrome asks for its own sign-in the first time.</p>
    <form class="nv-address"><label class="lx-num" for="nv-address"><span><b>Wrong address?</b><small>${p.locked ? `Set by the environment variable <code>${esc(p.locked)}</code>.` : 'Type the one that opens Navidrome in your browser. Leave it empty and Sonomill works it out.'}</small></span>
      <input class="inp plain" id="nv-address" type="text" inputmode="url" autocomplete="off" spellcheck="false" placeholder="${esc(base)}" value="${esc(p.own)}"${p.locked ? ' disabled' : ''}></label>
      ${p.locked ? '' : '<button class="btn">Save address</button>'}</form>`;
}

export const warnHtml = s => s.warnings.map(w => `<div class="nv-warn"><p class="calm-line">${icon('triangle-alert')}<b>${esc(w.title)}.</b> ${esc(w.text)}</p>${line(w.lines, s.docker)}</div>`).join('');

const rowHtml = (r, s) => `<details class="nv-set" data-t="${esc((r.what + ' ' + r.key + ' ' + r.key.replace(/([a-z])([A-Z])/g, '$1 $2')).toLowerCase())}"><summary><span class="sm-n"><b>${esc(r.what || r.key)}</b>${r.what ? `<span class="muted">${esc(r.key)}</span>` : ''}</span><span class="sm-v">${esc(r.value)}</span></summary>
  <div>${line(r.lines, s.docker) || '<p class="sx-foot">A table in <code>navidrome.toml</code>. Navidrome\'s own guide says how to write it.</p>'}</div></details>`;

export function serverHtml(s) {
  if (s.state !== 'ok') return `<p>${esc(s.sentence)}</p>${s.lines ? line(s.lines, s.docker) : ''}`;
  return `<p class="muted">How Navidrome is set up now. The ones most people need are in the card above. Open another one to see the line that changes it.${s.docker ? '' : s.file ? ` Its file is <code>${esc(s.file)}</code>.` : ' It has no file yet: make <code>navidrome.toml</code> in the folder Navidrome starts from.'}</p>
    <input class="inp plain" id="nv-q" type="search" autocomplete="off" placeholder="Find a setting" aria-label="Find a setting of Navidrome">
    <p class="muted" id="nv-none" role="status" hidden>No setting with that name.</p>
    ${s.groups.map(g => `<details class="nv-group"><summary><b>${esc(g.title)}</b><span class="sm-v">${g.rows.length}</span></summary><div>${g.rows.map(r => rowHtml(r, s)).join('')}</div></details>`).join('')}`;
}

// what is typed hides the rest and opens the groups that are left; an empty box folds them again
export function filter(box, q) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  let any = false;
  box.querySelectorAll('.nv-group').forEach(g => {
    let left = 0;
    g.querySelectorAll('.nv-set').forEach(r => { const hit = words.every(w => r.dataset.t.includes(w)); r.hidden = !hit; if (hit) left++; });
    g.hidden = !left; g.open = words.length > 0 && left > 0; any = any || left > 0;
  });
  box.querySelector('#nv-none').hidden = any;
}

export function mount(root) {
  root.innerHTML = `<div class="kx"><div id="nv-warn" hidden></div><div id="nv-plugin"></div><div id="nv-others"></div><div class="sys-grid lx">
    <div class="full" id="nv-change"></div>
    ${section({ id: 'nv-links', ic: 'external-link', title: 'Open in Navidrome', sub: 'for what is only there', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'nv-server', ic: 'server', title: 'Server settings', sub: '', cls: 'full', body: waiting('Asking Navidrome') })}</div></div>`;
  const stop = bridge(root.querySelector('#nv-plugin')), noOthers = others(root.querySelector('#nv-others'));
  const noChange = change(root.querySelector('#nv-change'), () => load());
  let gone = false;
  const drawLinks = d => { bodyOf(root, 'nv-links').innerHTML = linksHtml(d, addressOf(d.place)); };
  const load = () => getJSON('/api/panel/navidrome_settings?fresh=1').then(r => {
    if (gone) return;
    if (!r.data) throw new Error(r.summary || 'no data');
    const s = r.data.server, n = s.warnings.length, w = root.querySelector('#nv-warn');
    drawLinks(r.data);
    bodyOf(root, 'nv-server').innerHTML = serverHtml(s);
    subOf(root, 'nv-server').textContent = s.state === 'ok' ? 'how Navidrome itself is set up' : 'not readable now';
    w.hidden = !n;
    if (n) w.innerHTML = section({ id: 'nv-fix', ic: 'triangle-alert', title: 'Needs a change in Navidrome', sub: n === 1 ? 'one setting stops something in Sonomill' : `${n} settings stop something in Sonomill`, cls: 'full lx', body: warnHtml(s) });
  }).catch(e => { if (!gone) for (const id of ['nv-links', 'nv-server']) bodyOf(root, id).innerHTML = unavailable('Navidrome\'s settings (' + (e.message || e) + ')'); });
  load();
  const input = e => { if (e.target.id === 'nv-q') filter(bodyOf(root, 'nv-server'), e.target.value); };
  const click = async e => {
    const b = e.target.closest('[data-copy]'); if (!b) return;
    try { await navigator.clipboard.writeText(b.dataset.copy); toast('Copied'); } catch (_) { toast('Select the line and copy it'); }
  };
  const submit = async e => {
    if (!e.target.matches('.nv-address')) return;
    e.preventDefault();
    const b = e.target.querySelector('button'); if (!b || b.disabled) return;
    b.disabled = true;
    try { const r = await ask('/api/action/navidrome_settings/address', { address: e.target.querySelector('input').value }, 'Please confirm', 'Yes, save'); if (r) { toast(r.message); if (!gone) drawLinks(r.data); } }
    catch (err) { toast(whyNot(err)); }
    b.disabled = false;
  };
  root.addEventListener('input', input); root.addEventListener('click', click); root.addEventListener('submit', submit);
  return () => { gone = true; stop(); noOthers(); noChange(); root.removeEventListener('input', input); root.removeEventListener('click', click); root.removeEventListener('submit', submit); };
}
