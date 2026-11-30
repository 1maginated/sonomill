// card.js - mounts one panel as a card and keeps it fresh (plan 11.4).
// First load: skeleton. Refresh: the old DOM stays and is only replaced when the generated markup changes (no flicker, no lost focus).
// Fetch failed: the frame stays, the last data is dimmed and an "Unavailable" pill shows its age. Collapsed cards stop polling.
import { esc, age, clock, level } from '../util.js';
import { renderBlocks } from '../blocks/index.js';
import { hydrate } from '../blocks/hydrate.js';
import { getJSON, watch } from '../api.js';
import { collapsed } from '../store.js';
import { icon } from './icon.js';
import { skeleton } from './skeleton.js';
import { openMenu } from './menu.js';
import { toast } from './toast.js';
import { statusPill } from './pill.js';

const WORD = { ok: 'OK', warn: 'Attention', bad: 'Problem', run: 'Running', off: 'Off', info: 'Info' };

export function mountCard(parent, meta, opts = {}) {
  const id = meta.id;
  const el = document.createElement('section');
  el.className = 'card' + (meta.wide ? ' wide' : '');
  el.id = 'card-' + id;
  el.dataset.panel = id;
  el.setAttribute('aria-labelledby', 'ct-' + id);
  el.innerHTML = `<div class="chead"><span class="ico">${icon(meta.icon || 'layers')}</span>
    <div class="ct"><h3 id="ct-${esc(id)}">${esc(meta.title || id)}</h3><div class="sum"></div></div>
    <span class="calerts"></span><span class="dot" data-s="off" role="img" aria-label="Status unknown"></span>
    <button type="button" class="ib flat cmore" aria-label="Card menu" aria-haspopup="menu" aria-expanded="false">${icon('ellipsis')}</button>
    <button type="button" class="ib flat ctog" aria-label="Collapse" aria-expanded="true">${icon('chevron-down')}</button></div>
    <div class="chips"></div><div class="cbody" aria-busy="true">${skeleton(3)}</div><div class="cfoot"></div>`;
  parent.appendChild(el);
  const q = s => el.querySelector(s);
  const dotEl = q('.chead .dot'), sumEl = q('.sum'), alertsEl = q('.calerts'), chipsEl = q('.chips'), bodyEl = q('.cbody'), footEl = q('.cfoot');
  let last = null, lastOk = 0, w = null;

  function render(d) {
    last = d; lastOk = Date.now() / 1000;
    el.classList.remove('stale');
    el.classList.toggle('wide', !!(d.wide || meta.wide));
    const s = level(d.status);
    dotEl.dataset.s = s;
    dotEl.setAttribute('aria-label', WORD[s]);
    sumEl.textContent = d.summary || '';
    const al = Array.isArray(d.alerts) ? d.alerts : [];
    alertsEl.innerHTML = al.length ? statusPill(al.some(a => a && a.level === 'bad') ? 'bad' : 'warn', al.length + (al.length === 1 ? ' alert' : ' alerts')) : '';
    chipsEl.innerHTML = (Array.isArray(d.folders) ? d.folders : []).map(f => `<button type="button" class="chip${f.exists === false ? ' dim' : ''}" data-path="${esc(f.path)}">${icon('folder')}${esc(f.label)}</button>`).join('');
    const html = renderBlocks(d.blocks);
    if (bodyEl.__h !== html) { bodyEl.innerHTML = html; bodyEl.__h = html; hydrate(bodyEl); }
    bodyEl.removeAttribute('aria-busy');
    footEl.textContent = `Updated ${clock(d.updated)}${d.ms != null ? ' · ' + d.ms + ' ms' : ''}`;
  }

  function fail(e) {
    if (last) {
      el.classList.add('stale');
      footEl.innerHTML = `${statusPill('warn', 'Unavailable')}<span>last data ${esc(age(Date.now() / 1000 - lastOk))} ago</span>`;
    } else {
      bodyEl.__h = null;
      bodyEl.innerHTML = `<div class="errstate"><div><b>Unavailable</b><br>This panel did not answer (${esc(e && e.message ? e.message : 'no response')}).</div><button type="button" class="btn sm" data-retry>Retry</button></div>`;
      bodyEl.removeAttribute('aria-busy');
    }
  }

  async function load() {
    try { render(await getJSON('/api/panel/' + encodeURIComponent(id))); } catch (e) { fail(e); }
  }

  function setCollapsed(on) {
    el.classList.toggle('collapsed', on);
    tog.setAttribute('aria-expanded', String(!on));
    tog.setAttribute('aria-label', on ? 'Expand' : 'Collapse');
    collapsed.set(id, on);
    if (!on && w) w.refresh();
  }

  const tog = q('.ctog'), more = q('.cmore');
  tog.addEventListener('click', () => setCollapsed(!el.classList.contains('collapsed')));
  more.addEventListener('click', () => {
    const items = [{ header: last ? `Updated ${clock(last.updated)}${last.ms != null ? ' · ' + last.ms + ' ms' : ''}` : 'Not loaded yet' },
      { label: 'Refresh now', icon: 'refresh-cw', onClick: () => w && w.refresh() }];
    ((last && last.folders) || []).forEach(f => items.push({ label: 'Open folder: ' + f.label, icon: 'folder', onClick: () => { import('../widgets/folderbrowser.js').then(m => m.openBrowser(f.path)); } }));
    openMenu(more, items);
  });
  el.addEventListener('click', e => {
    if (e.target.closest('[data-retry]') && w) w.refresh();
  });

  if (collapsed.is(id)) { el.classList.add('collapsed'); tog.setAttribute('aria-expanded', 'false'); tog.setAttribute('aria-label', 'Expand'); }
  // a collapsed card still loads once (so its title row shows status and summary), then stops polling
  el.addEventListener('refresh-card', () => w && w.refresh());   // actions ask their card to redraw at once (Phase 7)
  w = watch(el, load, meta.ttl || 30, { skip: () => collapsed.is(id) && !!last });
  return { el, refresh: () => w.refresh(), stop() { w.stop(); el.remove(); } };
}
