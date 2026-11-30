// assembled.js - builds Navidrome, Immich, Server, Project (and any page a panel invents) from panel placement (plan D3, 12.4).
// A panel names its PAGE, TAB and SLOT; ORDER sorts inside a slot. DOM order is hero, strip, main, side (the phone order, plan 14.2);
// CSS lifts the strip above the grid on desktop. Panels that name a SEGMENT share one segmented control and only the chosen one is
// mounted (the others stop polling). A tab that no panel names shows an honest empty state instead of a blank page.
import { esc } from '../util.js';
import { ls } from '../store.js';
import { icon } from '../ui/icon.js';
import { mountCard } from '../ui/card.js';
import { tabsFor } from '../pages.js';

const SLOTS = ['hero', 'strip', 'main', 'side'];
const byOrder = (a, b) => ((a.order || 0) - (b.order || 0)) || String(a.id).localeCompare(String(b.id));

function emptyTab(root, def, tabDef) {
  const note = tabDef.note || 'No module is placed on this tab yet. Give a panel file PAGE and TAB constants to show it here.';
  root.innerHTML = `<section class="card" aria-label="${esc(tabDef.title || def.title)}"><div class="empty center">${icon(def.icon, 'xl')}
    <div><b>Nothing here yet</b><br>${esc(note)}
    <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center;margin-top:12px"><a class="btn" href="#/settings/modules">Open Settings, Modules</a></div></div></div></section>`;
  return () => {};
}

export function mount(root, ctx) {
  const { def, tab } = ctx, panels = ctx.panels || [];
  const tabs = tabsFor(def.id, panels), first = tabs[0] ? tabs[0].id : '';
  const tabDef = tabs.find(t => t.id === tab) || {};
  const mine = panels.filter(p => p.page === def.id && (p.tab || first) === tab).sort(byOrder);
  if (!mine.length) return emptyTab(root, def, tabDef);

  const grid = document.createElement('div');
  grid.className = 'grid asm';
  root.innerHTML = '';
  root.appendChild(grid);
  const cards = [];
  let seg = null;

  const slotOf = p => (SLOTS.includes(p.slot) ? p.slot : 'main');
  const segPanels = mine.filter(p => p.segment);
  const plain = mine.filter(p => !p.segment);
  // a tab whose cards are all wide (hero, wide or segmented) would leave the third column empty, so those cards fill the row
  const lone = mine.length === 1 || mine.every(p => p.wide || p.segment || slotOf(p) === 'hero' || slotOf(p) === 'strip');
  // UI-01 phase 2 (20 Nov 2026): on the Workbench every card says when its panel file last changed (server.py sends mtime);
  // 14 days or more untouched asks whether to promote it to a permanent page or retire it (DEVELOPMENT.md, Workbench rules)
  const STALE_DAYS = 14;
  const ageMark = (c, p) => {
    if (def.id !== 'workbench' || !p.mtime || !c || !c.el) return;
    const d = Math.floor((Date.now() / 1000 - p.mtime) / 86400), stale = d >= STALE_DAYS;
    const m = document.createElement('div');
    m.className = 'wb-age';
    m.innerHTML = `<span class="ls-tag" title="panels\\${esc(p.id)}.py">${d < 1 ? 'changed today' : 'changed ' + d + ' d ago'}</span>` +
      (stale ? `<span class="ls-tag ink">untouched ${STALE_DAYS}+ days: promote or retire?</span>` : '');
    c.el.querySelector('.chead').after(m);
  };

  function add(p) {
    const slot = slotOf(p);
    const c = mountCard(grid, { ...p, wide: !!p.wide || (slot === 'hero' && !lone) });
    c.el.classList.add('slot-' + slot);
    if (lone) c.el.classList.add('full');
    ageMark(c, p);
    cards.push(c);
  }

  function mountSegments(list) {
    const key = 'navdash.ui.seg.' + def.id + '.' + tab;
    const saved = ls.get(key, '');
    let cur = list.find(p => p.id === saved) || list[0];
    const wrap = document.createElement('div');
    wrap.className = 'segwrap slot-' + slotOf(list[0]) + (lone ? ' full' : '');
    wrap.innerHTML = `<div class="tabs"><div class="seg" role="tablist" aria-label="Views">${list.map(p =>
      `<button type="button" role="tab" id="seg-${esc(p.id)}" data-seg="${esc(p.id)}" aria-selected="${p.id === cur.id}" tabindex="${p.id === cur.id ? 0 : -1}">${esc(p.segment)}</button>`).join('')}</div></div>
      <div class="segpane" role="tabpanel"></div>`;
    grid.appendChild(wrap);
    const pane = wrap.querySelector('.segpane'), bar = wrap.querySelector('.seg');
    let live = null;
    const show = p => {
      if (live) live.stop();
      cur = p;
      bar.querySelectorAll('[role="tab"]').forEach(b => { const on = b.dataset.seg === p.id; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; });
      pane.setAttribute('aria-labelledby', 'seg-' + p.id);
      live = mountCard(pane, { ...p, wide: false });
      ageMark(live, p);
    };
    bar.addEventListener('click', e => {
      const b = e.target.closest('[data-seg]'); if (!b) return;
      const p = list.find(x => x.id === b.dataset.seg);
      if (p && p.id !== cur.id) { ls.set(key, p.id); show(p); }
    });
    bar.addEventListener('keydown', e => {
      const all = Array.from(bar.querySelectorAll('[role="tab"]')); let n = all.indexOf(document.activeElement);
      if (n < 0) return;
      if (e.key === 'ArrowRight') n = (n + 1) % all.length; else if (e.key === 'ArrowLeft') n = (n - 1 + all.length) % all.length;
      else if (e.key === 'Home') n = 0; else if (e.key === 'End') n = all.length - 1; else return;
      e.preventDefault(); all[n].focus(); all[n].click();
    });
    show(cur);
    return { stop() { if (live) live.stop(); wrap.remove(); } };
  }

  // DOM order: slot by slot; the segmented group sits where its first panel's slot and order put it
  SLOTS.forEach(slot => {
    const items = plain.filter(p => slotOf(p) === slot).map(p => ({ order: p.order || 0, id: p.id, p }));
    if (segPanels.length && slotOf(segPanels[0]) === slot) items.push({ order: segPanels[0].order || 0, id: segPanels[0].id, seg: true });
    items.sort(byOrder).forEach(it => { if (it.seg) seg = mountSegments(segPanels); else add(it.p); });
  });

  return () => { cards.forEach(c => c.stop()); if (seg) seg.stop(); };
}
