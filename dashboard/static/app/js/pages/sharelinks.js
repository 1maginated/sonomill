// sharelinks.js - Share links, the last card of Settings > People (#/settings/people), 25 Dec 2026 (roadmap 78k): what people shared from
// their music app, until when it plays, and an end to it. While sharing is off in Navidrome the card only says so. Data: panels/nd_shares.py.
import { esc, stamp, copyText } from '../util.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, num, plural, waiting, unavailable } from '../ui/sections.js';
import { addressOf } from '../ui/navidromelink.js';
import { ask, whyNot } from './listenershared.js';

const two = n => String(n).padStart(2, '0');
export const dayOf = iso => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? '' : `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`; };
// a link plays until the end of its last day, on this computer's clock
export const endOf = day => { const [y, m, d] = day.split('-').map(Number); return new Date(y, m - 1, d, 23, 59, 59).toISOString(); };

const rowHtml = (l, i) => `<li class="ls-row" data-ref="${esc(l.ref)}"><div class="ls-top"><div class="sm-n"><b>${esc(l.what || l.kind)}</b><span class="muted">${esc([l.what ? l.kind : '', 'from ' + l.by, l.note].filter(Boolean).join(', '))}</span></div>
    ${l.over ? '<span class="tag">Over</span>' : l.id ? `<button type="button" class="btn" data-copy="${esc(l.id)}" aria-label="Copy the link to ${esc(l.what || l.kind)}">Copy link</button>` : ''}</div>
  <p class="muted">${l.until ? `${l.over ? 'Stopped' : 'Plays until'} ${esc(dayOf(l.until))}. ` : ''}${l.visits ? `Opened ${num(l.visits)} ${plural(l.visits, 'time', 'times')}, last ${esc(stamp(l.seen))}.` : 'Nobody has opened it yet.'}${l.download ? ' The songs can be downloaded.' : ''}</p>
  <details class="lx-more"><summary>Change or remove</summary><form class="ls-form rs-form" data-share>
    <label class="lx-num" for="sl-u-${i}"><span><b>Plays until</b></span><input class="inp plain" id="sl-u-${i}" name="until" type="date" value="${esc(dayOf(l.until))}"></label>
    ${l.hidden ? '' : `<label class="lx-num" for="sl-n-${i}"><span><b>Note</b></span><input class="inp plain" id="sl-n-${i}" name="note" type="text" maxlength="200" autocomplete="off" value="${esc(l.note)}"></label>`}
    <label class="lx-feat" for="sl-d-${i}"><input id="sl-d-${i}" name="download" type="checkbox"${l.download ? ' checked' : ''}><span><b>The songs can be downloaded</b></span></label>
    <div class="lx-btns"><button class="btn">Save link</button><button type="button" class="btn" data-remove>Remove</button></div></form></details></li>`;

export function linksHtml(d) {
  if (d.error) return `<p class="calm">${icon('triangle-alert')}<span>${esc(d.error)}</span></p>`;
  if (!d.on) return '<p class="muted">Sharing is off in Navidrome, so nobody can make a link that plays without an account. To switch it on, look for <code>EnableSharing</code> on <a href="#/settings/navidrome">Navidrome</a>: it shows the line to change.</p>';
  const foot = '<p class="sx-foot">People make a link in their music app, with Share. It plays without an account until the end of its last day.</p>';
  return (d.links.length ? `<ul class="kx-list ls-list">${d.links.map(rowHtml).join('')}</ul>` : '<p class="muted">Nobody has shared anything.</p>') + foot;
}

export function mount(root) {
  root.innerHTML = section({ id: 'sl', ic: 'link', title: 'Share links', sub: 'music that plays without an account', cls: 'full', body: waiting('Asking Navidrome') });
  let gone = false, d = null;
  const draw = x => { if (gone) return; d = x; bodyOf(root, 'sl').innerHTML = linksHtml(d); };
  getJSON('/api/panel/nd_shares?fresh=1').then(r => { if (!r.data) throw new Error(r.summary || 'no data'); draw(r.data); })
    .catch(e => { if (!gone) bodyOf(root, 'sl').innerHTML = unavailable('the links (' + (e.message || e) + ')'); });
  const run = async (b, action, body) => {
    if (b.disabled) return;
    b.disabled = true;
    try { const r = await ask('/api/action/nd_shares/' + action, body, 'Please confirm', 'Yes, remove it'); if (r) { toast(r.message); draw(r.data); return; } }
    catch (err) { toast(whyNot(err)); }
    b.disabled = false;
  };
  const refOf = el => el.closest('[data-ref]').dataset.ref;
  const click = async e => {
    const c = e.target.closest('[data-copy]'), r = e.target.closest('[data-remove]');
    if (c) toast(await copyText(`${d.base || addressOf(d.place)}/share/${c.dataset.copy}`) ? 'Link copied' : "The link couldn't be copied");
    else if (r) run(r, 'remove', { ref: refOf(r) });
  };
  const submit = e => {
    const f = e.target; if (!f.matches('[data-share]')) return;
    e.preventDefault();
    const day = f.elements.until.value, l = d.links.find(x => x.ref === refOf(f));
    run(f.querySelector('button'), 'save', { ref: l.ref, note: f.elements.note ? f.elements.note.value : null, download: f.elements.download.checked, until: day && day !== dayOf(l.until) ? endOf(day) : '' });
  };
  root.addEventListener('click', click); root.addEventListener('submit', submit);
  return () => { gone = true; root.removeEventListener('click', click); root.removeEventListener('submit', submit); };
}
