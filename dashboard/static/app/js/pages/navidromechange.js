// navidromechange.js - Change Navidrome's settings, a card of Settings > Navidrome (navidromesettings.js), 25 Dec 2026 (roadmap 78m). The 15
// settings of Navidrome worth changing, saved together, because each save restarts Navidrome. Data: panels/nd_change.py; the change and its
// way back: sonomill/settings/ndchange.py. Where Sonomill can't do it, the same form gives the lines to paste.
import { esc, stamp } from '../util.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, waiting, unavailable, plural } from '../ui/sections.js';
import { ask, whyNot } from './listenershared.js';
import { fieldsHtml, fieldId, readFields } from './settingfields.js';

const PRE = 'nc-';
const OUT = ['Agents', 'LastFM.Enabled', 'ListenBrainz.Enabled', 'EnableInsightsCollector'];
// setting: [name, help]
const TEXT = {
  EnableDownloads: ['Downloads in apps', 'People can save songs on their phone.'],
  EnableSharing: ['Share links', 'People can make a link to a song that plays without an account.'],
  DefaultDownloadableShare: ['Share links allow downloads', 'For new links. Each link can be changed later.'],
  DefaultShareExpiration: ['How long a share link works', 'For new links.'],
  'Jellyfin.Enabled': ['Let Jellyfin apps connect', 'More apps for phones and TVs can play this library, with the same accounts.'],
  'Jellyfin.QuickConnect': ['Jellyfin apps sign in with a code', 'The app shows a code, and people type it on their listener page.'],
  'Scanner.ScanOnStartup': ['Look for new songs when Navidrome starts', ''],
  'Scanner.Schedule': ['Look through the whole folder', 'Navidrome also notices new files by itself. This finds the ones it missed.'],
  'Scanner.PurgeMissing': ['Songs whose file is gone', 'Remembered songs keep their plays and likes in case the file comes back.'],
  Agents: ["Instant Mix uses Sonomill's picks", 'Navidrome asks Sonomill first, then its other sources.'],
  'LastFM.Enabled': ['Last.fm', 'Needs the key and the secret below.'],
  'LastFM.ApiKey': ['Last.fm key', 'Your own, from last.fm/api. With it people can send their plays to Last.fm.'],
  'LastFM.Secret': ['Last.fm secret', 'Stands beside the key.'],
  'ListenBrainz.Enabled': ['ListenBrainz', 'People can send their plays there.'],
  EnableInsightsCollector: ["Send anonymous usage numbers to Navidrome's makers", ''],
};
const GROUPS = [
  ['What people can do', ['EnableDownloads', 'EnableSharing', 'DefaultDownloadableShare', 'DefaultShareExpiration', 'Jellyfin.Enabled', 'Jellyfin.QuickConnect']],
  ['Finding songs', ['Scanner.ScanOnStartup', 'Scanner.Schedule', 'Scanner.PurgeMissing']],
  ['Outside services', ['Agents', 'ListenBrainz.Enabled', 'LastFM.Enabled', 'LastFM.ApiKey', 'LastFM.Secret', 'EnableInsightsCollector']],
];
const STEPS = { write: 'Saving the settings', restart: 'Restarting Navidrome', wait: 'Waiting for Navidrome to answer', undo: "That didn't work. Putting the old settings back" };

const secretHtml = (k, d) => `<label class="lx-num" for="${fieldId(PRE, k)}"><span><b>${TEXT[k][0]}</b><small>${TEXT[k][1]}</small></span>
  <input class="inp plain" id="${fieldId(PRE, k)}" data-k="${k}" type="password" autocomplete="new-password" spellcheck="false" maxlength="32" placeholder="${d.values[k] ? 'Set. Type a new one to change it' : 'Not set'}"></label>`;

export function lastHtml(l) {
  if (!l || l.state === 'running') return '';
  const bad = l.state !== 'done';
  return `<p class="calm${l.state === 'down' ? ' bad' : ''} nc-last">${icon(bad ? 'triangle-alert' : 'circle-check')}<span><b>${bad ? l.state === 'down' ? "Navidrome doesn't answer." : 'The last change was put back.' : 'Changed.'}</b> ${esc(l.words)}${l.words ? '. ' : ''}${bad ? esc(l.message) : ''} <span class="muted">${esc(stamp(l.ended))}</span></span></p>`;
}

export const handHtml = steps => (steps && steps.length ? `<div class="nc-hand"><h4>Change ${steps.reduce((n, s) => n + s.lines.length, 0) === 1 ? 'this one' : 'these'} by hand</h4>${steps.map(s => `<p class="sx-foot">${esc(s.where)}:</p>
  ${s.lines.map(l => `<p class="nv-line"><code>${esc(l)}</code><button type="button" class="btn sm" data-copy="${esc(l)}">Copy</button></p>`).join('')}
  <p class="sx-foot">${esc(s.then)}${s.code ? ':' : '.'}</p>${s.code ? `<p class="nv-line"><code>${esc(s.code)}</code><button type="button" class="btn sm" data-copy="${esc(s.code)}">Copy</button></p>` : ''}`).join('')}</div>` : '');

export function formHtml(d) {
  if (d.state === 'running') return `<div role="status">${waiting(STEPS[d.last.step] || 'Changing the settings')}</div><p class="muted">${esc(d.last.words)}. The music is stopped until Navidrome answers again. You can leave this page.</p>`;
  if (d.state !== 'ok') return `${lastHtml(d.last)}<p>Navidrome's settings can't be read now, so they can't be changed either.</p>`;
  const how = { prefix: PRE, text: Object.fromEntries(Object.entries(TEXT).map(([k, [name, help]]) => [k, [name, d.hand.includes(k) ? `${help} <code>docker-compose.yml</code> decides this one, so you get a line to paste.`
    : !d.outside && OUT.includes(k) ? 'Navidrome is set to use no outside services (<code>EnableExternalServices</code>).' : help]])) };
  const groups = GROUPS.map(([title, keys]) => [title, keys.filter(k => k in d.values)]).filter(g => g[1].length);
  return `${lastHtml(d.last)}<p class="muted">${d.can ? 'Saving restarts Navidrome, so the music stops for everyone, usually for less than a minute. If it doesn\'t come back, Sonomill puts the old settings back by itself.'
    : `${esc(d.why)} Pick what you want, and this page gives you the lines to paste.`}</p>
    ${groups.map(([title, keys]) => { const secret = keys.filter(k => d.secrets.includes(k)); return `<div class="cs-block"><h4>${title}</h4>${fieldsHtml(keys.filter(k => !secret.includes(k)), Object.assign({ locked: {} }, d), how)}
      ${secret.length ? `<div class="lx-nums lx-gap">${secret.map(k => secretHtml(k, d)).join('')}</div>` : ''}</div>`; }).join('')}
    <div class="lx-btns"><button type="button" class="btn pri" data-nc-save>${d.can ? 'Save and restart Navidrome' : 'Show the lines'}</button></div><div data-nc-hand></div>`;
}

// what differs from the page's data; an empty key box means "leave it"
export function changed(values, d) {
  return Object.fromEntries(Object.entries(values).filter(([k, v]) => (d.secrets.includes(k) ? v.trim() !== '' : v !== d.values[k])));
}

// done(): called after a change went through, so the rest of the page can ask Navidrome again
export function mount(root, done = () => {}) {
  root.innerHTML = section({ id: 'nc', ic: 'settings', title: "Change Navidrome's settings", sub: 'downloads, share links, finding songs, Last.fm', cls: 'full pp', body: waiting('Asking Navidrome') });
  let gone = false, d = null, timer = 0, was = false;
  const box = bodyOf(root, 'nc');
  const show = (x, hand) => {
    if (gone) return;
    const over = was && x.state !== 'running';
    d = x; was = x.state === 'running';
    box.innerHTML = formHtml(d);
    if (hand && hand.length) box.insertAdjacentHTML('beforeend', handHtml(hand));
    clearTimeout(timer);
    if (was) timer = setTimeout(() => load(hand), 2000);
    else if (over) { toast(d.last.state === 'done' ? 'Navidrome runs with the new settings' : 'The change was put back'); done(); }
  };
  // while Navidrome restarts, a failed look is no news: the next one follows
  const load = hand => getJSON('/api/panel/nd_change?fresh=1').then(r => { if (!r.data) throw new Error(r.summary || 'no data'); show(r.data, hand); })
    .catch(e => { if (gone) return; if (was) timer = setTimeout(() => load(hand), 3000); else box.innerHTML = unavailable('Navidrome\'s settings (' + (e.message || e) + ')'); });
  const click = async e => {
    const b = e.target.closest('[data-nc-save]'); if (!b || b.disabled) return;
    const changes = changed(readFields(box), d), n = Object.keys(changes).length;
    if (!n) { toast('Nothing changed'); return; }
    b.disabled = true;
    try {
      const r = await ask('/api/action/nd_change/save', { changes }, `Change ${n} ${plural(n, 'setting', 'settings')} of Navidrome`, 'Yes, restart it');
      if (r) { toast(r.message); if (r.data) show(r.data, r.hand); else if (!gone) box.querySelector('[data-nc-hand]').innerHTML = handHtml(r.hand); }
    } catch (err) { toast(whyNot(err)); }
    b.disabled = false;
  };
  root.addEventListener('click', click);
  load();
  return () => { gone = true; clearTimeout(timer); root.removeEventListener('click', click); };
}
