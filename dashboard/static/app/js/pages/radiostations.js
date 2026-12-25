// radiostations.js - Radio stations, the last card of Settings > Music sources (#/settings/sources), 25 Dec 2026 (roadmap 78k): find one
// on radio-browser.info, add one by its address, change and remove. Data and actions: panels/nd_radio.py.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, subOf, waiting, unavailable, plural } from '../ui/sections.js';
import { ask, whyNot } from './listenershared.js';

const web = u => (/^https?:\/\//i.test(u || '') ? u : '');         // only a web address becomes a link
const site = u => { try { return new URL(u).host.replace(/^www\./, ''); } catch { return ''; } };
const home = s => (web(s.home) ? ` <a href="${esc(s.home)}" target="_blank" rel="noopener noreferrer">${esc(site(s.home))} ${icon('external-link')}</a>` : '');

const fields = (id, s = {}) => `<label class="lx-num" for="${id}-n"><span><b>Name</b></span><input class="inp plain" id="${id}-n" name="name" type="text" maxlength="100" autocomplete="off" value="${esc(s.name || '')}"></label>
  <label class="lx-num" for="${id}-s"><span><b>Stream address</b><small>The address that plays, not the station's web page.</small></span><input class="inp plain" id="${id}-s" name="stream" type="text" inputmode="url" maxlength="500" autocomplete="off" spellcheck="false" value="${esc(s.stream || '')}"></label>
  <label class="lx-num" for="${id}-h"><span><b>Home page</b><small>Optional.</small></span><input class="inp plain" id="${id}-h" name="home" type="text" inputmode="url" maxlength="500" autocomplete="off" spellcheck="false" value="${esc(s.home || '')}"></label>`;

export function listHtml(d) {
  if (d.error) return `<p class="calm">${icon('triangle-alert')}<span>${esc(d.error)}</span></p>`;
  if (!d.stations.length) return '<p class="muted">No stations yet. Find one below.</p>';
  return `<ul class="kx-list ls-list">${d.stations.map((s, i) => `<li class="ls-row" data-station="${esc(s.id)}"><div class="ls-top"><div class="sm-n"><b>${esc(s.name)}</b><span class="muted rs-at">${home(s) || esc(site(s.stream))}</span></div></div>
    <details class="lx-more"><summary>Change or remove</summary><form class="ls-form rs-form" data-change>${fields('rs-' + i, s)}
      <div class="lx-btns"><button class="btn">Save station</button><button type="button" class="btn" data-remove aria-label="Remove ${esc(s.name)}">Remove</button></div></form></details></li>`).join('')}</ul>`;
}

// a station that is on the list already: the same stream, or the same name and home page (a list file is saved as the stream inside it)
const bare = u => String(u || '').toLowerCase().replace(/^https?:\/\//, '').replace(/\/$/, '');
const there = (s, list) => list.some(x => bare(x.stream) === bare(s.stream) || (x.name === s.name && bare(x.home) === bare(s.home)));

export function foundHtml(found, list) {
  if (!found.length) return '<p class="muted">No station found. Try fewer words, or add it by its address.</p>';
  return `<ul class="kx-list ls-list rs-found">${found.map((s, i) => `<li class="ls-row"><div class="ls-top"><div class="sm-n"><b>${esc(s.name)}</b><span class="muted rs-at">${esc(s.about)}${home(s)}</span></div>
    ${there(s, list) ? '<span class="tag">Added</span>' : `<button type="button" class="btn" data-add="${i}" aria-label="Add ${esc(s.name)}">Add</button>`}</div></li>`).join('')}</ul>`;
}

const frame = `<div data-list>${waiting('Asking Navidrome')}</div>
  <form class="ls-form rs-find" data-find role="search"><label class="lx-num" for="rs-q"><span><b>Find a station</b><small>By name, kind of music or country. Asks radio-browser.info, a free public list.</small></span><input class="inp plain" id="rs-q" name="words" type="search" maxlength="80" autocomplete="off"></label><button class="btn pri">Find</button></form>
  <div data-found aria-live="polite"></div>
  <details class="lx-more ls-add"><summary>Add one by its address</summary><form class="ls-form rs-form" data-new>${fields('rs-new')}<div class="lx-btns"><button class="btn pri">Add station</button></div></form></details>
  <p class="sx-foot">Stations show up for everyone on this server, in music apps that have a radio list.</p>`;

export function mount(root) {
  root.innerHTML = section({ id: 'rs', ic: 'radio', title: 'Radio stations', sub: 'internet radio in your music app', cls: 'full', body: frame });
  const box = bodyOf(root, 'rs'), list = box.querySelector('[data-list]'), out = box.querySelector('[data-found]');
  let gone = false, found = null, have = [], asked = 0;
  const draw = d => { if (gone) return; have = d.stations; list.innerHTML = listHtml(d); if (found) out.innerHTML = foundHtml(found, have); subOf(root, 'rs').textContent = d.stations.length ? `${d.stations.length} ${plural(d.stations.length, 'station', 'stations')} in your music app` : 'internet radio in your music app'; };
  getJSON('/api/panel/nd_radio?fresh=1').then(r => { if (!r.data) throw new Error(r.summary || 'no data'); draw(r.data); })
    .catch(e => { if (!gone) list.innerHTML = unavailable('the stations (' + (e.message || e) + ')'); });
  const run = async (b, action, body, label) => {
    if (b.disabled) return false;
    b.disabled = true;
    const was = b.textContent;
    if (action !== 'remove') b.textContent = 'Trying it';            // the server listens to the stream first
    let r = null;
    try { r = await ask('/api/action/nd_radio/' + action, body, 'Please confirm', label); if (r) { toast(r.message); draw(r.data); } }
    catch (err) { toast(whyNot(err)); }
    b.disabled = false; b.textContent = was;
    return !!r;
  };
  const three = f => ({ name: f.elements.name.value, stream: f.elements.stream.value, home: f.elements.home.value });
  const click = e => {
    const a = e.target.closest('[data-add]'), r = e.target.closest('[data-remove]');
    if (a) {
      const s = found[Number(a.dataset.add)];
      run(a, 'add', { name: s.name, stream: s.stream, home: s.home }, 'Yes, save it');
    } else if (r) run(r, 'remove', { id: r.closest('[data-station]').dataset.station }, 'Yes, remove it');
  };
  const submit = async e => {
    const f = e.target, b = f.querySelector('button');
    e.preventDefault();
    if (f.matches('[data-find]')) {
      const mine = ++asked;
      found = null;
      out.innerHTML = waiting('Looking');
      try { const r = await post('/api/action/nd_radio/find', { words: f.elements.words.value }); if (gone || mine !== asked) return; found = r.found; out.innerHTML = foundHtml(found, have); }
      catch (err) { if (!gone && mine === asked) out.innerHTML = `<p class="calm">${icon('info')}<span>${esc(whyNot(err))}</span></p>`; }
    } else if (f.matches('[data-new]')) { if (await run(b, 'add', three(f), 'Yes, save it')) f.reset(); }
    else if (f.matches('[data-change]')) run(b, 'change', { id: f.closest('[data-station]').dataset.station, ...three(f) }, 'Yes, save it');
  };
  root.addEventListener('click', click); root.addEventListener('submit', submit);
  return () => { gone = true; root.removeEventListener('click', click); root.removeEventListener('submit', submit); };
}
