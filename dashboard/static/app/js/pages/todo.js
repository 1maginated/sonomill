// todo.js - To do (dashboard redesign, 21 Nov 2026; review items 4 and 5). The backlog, grouped by who acts next.
// Data: the next panel's data object (project_state.judged_items, which merges docs/BACKLOG.md and project-todo.json).
// Read-only by the owner's choice: each item can be copied as a prompt for Claude, and the backlog file opens in the viewer.
// Status changes stay in docs/BACKLOG.md (AGENT_CONTEXT.md, "Adding or changing a task").
import { esc, copyText } from '../util.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { ls } from '../store.js';
import { put, text, num, plural, unavailable, watchPanel, waiting, tickWaits, seg, wireSeg } from '../ui/sections.js';

const GROUPS = [
  ['you', 'Your move', 'Waiting for you', i => i.status === 'waiting-you'],
  ['claude', 'Ready for Claude', 'Claude can start these without asking', i => i.status === 'ready'],
  ['time', 'Waiting on time', 'Running, registered or waiting for data', i => i.status === 'waiting-time'],
  ['parked', 'Parked', 'Blocked, ideas and backlog', i => i.status === 'blocked' || i.status === 'backlog'],
];
const K = 'navdash.ui.todo.';

function prompt(i) {
  return `Work on backlog item ${i.code || i.id}: ${i.title}\n` +
    `Read AGENTS.md and AGENT_CONTEXT.md first. Details: docs/BACKLOG.md (search "${i.code || i.id}") and project-todo.json (id ${i.id}).\n` +
    (i.action ? `Current next action: ${i.action}\n` : '') + 'Tell me what you will change before writing anything.';
}

function itemHtml(i, open) {
  const p = i.priority != null ? `<span class="prio" data-p="${i.priority <= 2 ? 'hi' : 'lo'}" title="Priority ${esc(i.priority)} (1 is most urgent)">P${esc(i.priority)}</span>` : '<span class="prio" data-p="lo">-</span>';
  const more = i.action && i.action !== i.short;
  return `<details class="todo" data-id="${esc(i.id)}"${open ? ' open' : ''}><summary>
      ${p}${i.code ? `<span class="code">${esc(i.code)}</span>` : ''}
      <span class="tt"><b>${esc(i.title)}</b>${i.short ? `<span class="nx">${esc(i.short)}</span>` : ''}</span>
      <span class="why">${esc(i.why || '')}</span><span class="chev" aria-hidden="true">${icon('chevron-down')}</span></summary>
    <div class="todo-body">
      ${more ? `<p>${esc(i.action)}</p>` : i.action ? '' : '<p class="muted">No next action written yet.</p>'}
      <dl class="meta-list">${i.ref ? `<dt>Reference</dt><dd>${esc(i.ref)}</dd>` : ''}<dt>Tracker id</dt><dd><code>${esc(i.id)}</code></dd>
        <dt>Comes from</dt><dd>${esc(i.source)}</dd>${i.area ? `<dt>Area</dt><dd>${esc(i.area)}</dd>` : ''}</dl>
      <div class="acts"><button type="button" class="btn sm" data-copy="${esc(i.id)}">${icon('bot')}Copy prompt for Claude</button>
        <button type="button" class="btn sm" data-path="C:\\navidrome\\docs\\BACKLOG.md">${icon('file-text')}Open BACKLOG.md</button></div>
    </div></details>`;
}

export function mount(root) {
  let filter = ls.get(K + 'filter', 'open');
  root.innerHTML = `<div class="todo-head"><div class="kpis" id="td-k"></div><div class="tabs" id="td-f"></div></div>
    <div id="td-list">${waiting('Loading the backlog')}</div><div id="td-extra"></div>`;
  const $ = id => root.querySelector('#' + id);
  let data = null;
  const openIds = new Set();

  function draw() {
    if (!data) return;
    const c = data.counts || {}, items = data.items || [];
    put($('td-k'), `<div class="kpi" data-tone="${c['waiting-you'] ? 'warn' : ''}"><b>${num(c['waiting-you'])}</b><span>waiting for you</span></div>
      <div class="kpi"><b>${num(c.ready)}</b><span>ready for Claude</span></div><div class="kpi"><b>${num(c['waiting-time'])}</b><span>waiting on time</span></div>
      <div class="kpi"><b>${num((c.blocked || 0) + (c.backlog || 0))}</b><span>parked</span></div><div class="kpi"><b>${num(c.done)}</b><span>done</span></div>`);
    const FILTERS = [['open', 'Everything open'], ['you', 'Only mine'], ['p1', 'Priority 1 and 2']];
    if (!$('td-f').__wired) { $('td-f').innerHTML = seg('Show', FILTERS, filter, 'tf'); wireSeg($('td-f').firstChild, 'tf', v => { filter = v; ls.set(K + 'filter', v); draw(); }); $('td-f').__wired = true; }
    const keep = i => filter === 'you' ? i.status === 'waiting-you' : filter === 'p1' ? i.priority != null && i.priority <= 2 : true;
    const html = GROUPS.map(([id, title, sub, test]) => {
      const rows = items.filter(test).filter(keep);
      if (!rows.length) return '';
      rows.sort((a, b) => (a.priority ?? 9) - (b.priority ?? 9));
      const parked = id === 'parked' && filter === 'open';
      return `<section class="tgrp todo-grp" data-g="${id}" aria-labelledby="tg-${id}"><div class="tgrp-h"><b id="tg-${id}">${esc(title)} (${rows.length})</b><span>${esc(sub)}</span></div>
        ${parked ? `<details class="parked"><summary>Show ${rows.length} parked ${plural(rows.length, 'item', 'items')}</summary>${rows.map(i => itemHtml(i, openIds.has(i.id))).join('')}</details>` : rows.map(i => itemHtml(i, openIds.has(i.id))).join('')}</section>`;
    }).join('') || `<div class="calm">${icon('circle-check')}<span>Nothing open matches this view.</span></div>`;
    put($('td-list'), html);
    const closed = (data.closed || []).map(h => `<li><span class="muted">${esc(String(h.at).slice(5, 16).replace('T', ' '))}</span> ${esc(h.title)} <span class="muted">(${esc(h.note)})</span></li>`).join('');
    const sugg = (data.suggested || []).map(s => `<li><b>${esc(s.title)}</b> <span class="muted">${esc(s.detail)}</span></li>`).join('');
    put($('td-extra'), `<div class="todo-foot">
      ${closed ? `<section class="tgrp"><div class="tgrp-h"><b>Closed by themselves</b><span>a live check showed they were done</span></div><ul class="plain">${closed}</ul></section>` : ''}
      ${sugg ? `<section class="tgrp"><div class="tgrp-h"><b>Suggested by the watcher</b><span>not in the backlog until you add them</span></div><ul class="plain">${sugg}</ul></section>` : ''}
      <div class="acts"><button type="button" class="btn" data-copyall="1">${icon('bot')}Copy a "carry on" prompt for a new chat</button>
      <button type="button" class="btn" data-path="${esc((data.files || {}).backlog || '')}">${icon('file-text')}Open docs/BACKLOG.md</button></div>
      <p class="sx-foot">To add, change or close an item, edit its row in the Summary table of docs/BACKLOG.md. This page only reads.</p></div>`);
  }

  root.addEventListener('toggle', e => { const d = e.target.closest && e.target.closest('details.todo'); if (d) { if (d.open) openIds.add(d.dataset.id); else openIds.delete(d.dataset.id); } }, true);
  root.addEventListener('click', e => {
    const b = e.target.closest('[data-copy]'), all = e.target.closest('[data-copyall]');
    if (b && data) { const i = data.items.find(x => x.id === b.dataset.copy); if (i) copyText(prompt(i)).then(ok => toast(ok ? 'Prompt copied' : 'Could not copy')); }
    if (all && data) copyText(data.prompt || '').then(ok => toast(ok ? 'Prompt copied' : 'Could not copy'));
  });
  const w = watchPanel(root, 'next', 60, r => { if (r && r.data) { data = r.data; draw(); } else put($('td-list'), unavailable((r && r.summary) || 'The backlog sent no data.')); },
    () => put($('td-list'), unavailable('The backlog did not answer.')));
  const stop = tickWaits(root);
  return () => { w.stop(); stop(); };
}
