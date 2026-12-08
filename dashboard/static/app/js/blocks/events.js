// events.js - alert rows. Item shape: {key, level, tier, text, source, t, link}.
// Redesign (21 Nov 2026, review items 1 and 8): one line per alert (a dot that carries the level, the text, a short source, the age).
// Shape and word still say the level without colour: a problem gets a solid "Problem" tag, a warning an outlined "Check" tag.
import { esc, age as fmtAge } from '../util.js';
import { store } from '../store.js';
import { arr } from './shared.js';

export const TIER = {
  data: ['Data at risk', 'Could lose music, plays or backups'],
  down: ['Not answering', 'A service or data feed is down'],
  attention: ['Worth a look', 'Nothing is down'],
  tooling: ['Dashboard and Lab', "The dashboard's own wiring and experiments; never counted in the headline"],
};
const SHORT = { serverhealth: 'Server', tasks: 'Scheduled tasks', pipeline: 'Tagging', next: 'Backlog', navidrome: 'Navidrome', immich: 'Immich',
  model_bench: 'Lab: model bench', design_lab: 'Lab: design', covers: 'Covers', review: 'Cover review', listening: 'Listening', git_sync: 'Git' };
const DEST = { pipeline: '#/library', tasks: '#/system/jobs', design_lab: '#/project/lab', model_bench: '#/project/lab', next: '#/overview/todo',
  covers: '#/library/covers', review: '#/library/covers', listening: '#/listening', git_sync: '#/project/git' };

export function sourceTitle(id) {
  if (SHORT[id]) return SHORT[id];
  const p = (store.get('panels') || []).find(x => x.id === id);
  return (p && p.title) || String(id || '');
}

export function eventRow(e) {
  const href = e.tier === 'tooling' && String(e.key || '').startsWith('panel-error:') ? '#/settings/modules' : (e.link || DEST[e.source] || '#/system/health');
  const lv = e.level === 'bad' ? 'bad' : e.level === 'warn' ? 'warn' : 'off';
  const tag = lv === 'bad' ? '<span class="tag solid">Problem</span>' : lv === 'warn' ? '<span class="tag">Check</span>' : '';
  const when = e.t ? `<span class="when">${esc(fmtAge(Date.now() / 1000 - e.t))}</span>` : '';
  return `<a class="arow" href="${esc(href)}" data-l="${lv}" data-tier="${esc(e.tier || '')}" title="${esc(e.text)}">
    <span class="dot" data-s="${lv}" aria-hidden="true"></span>${tag}<span class="tx">${esc(e.text)}</span><span class="src">${esc(sourceTitle(e.source))}</span>${when}</a>`;
}

// alerts grouped by tier, most consequential first; `max` caps the rows and says how many more there are
export function tierList(events, { tiers = ['data', 'down', 'attention'], max = 99, more = '' } = {}) {
  const rows = arr(events).filter(e => tiers.includes(e.tier || 'attention'));
  const shown = rows.slice(0, max);
  const groups = tiers.map(t => {
    const g = shown.filter(e => (e.tier || 'attention') === t);
    return g.length ? `<div class="tgrp" data-tier="${t}"><div class="tgrp-h"><b>${esc(TIER[t][0])}</b><span>${esc(TIER[t][1])}</span></div><div class="arows">${g.map(eventRow).join('')}</div></div>` : '';
  }).join('');
  const extra = rows.length > shown.length ? `<a class="more" href="${esc(more || '#/system/health')}">${rows.length - shown.length} more</a>` : '';
  return groups + extra;
}

export default b => `<div class="arows">${arr(b.items).map(eventRow).join('') || '<div class="empty">Nothing needs attention.</div>'}</div>`;
