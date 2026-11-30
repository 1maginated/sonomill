// tasks.js - task cards (Overview) and task rows (Tasks page, the default block rendering) (plan 6.2 A, 9.2, 11.3).
// Item shape: {id, title, source, state, done, total, pct, eta, detail, link, stale, age}. state: running, waiting, stale, done.
import { esc, age as fmtAge } from '../util.js';
import { arr } from './shared.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';

const ICONS = { navidrome: 'music', immich: 'image', server: 'server', project: 'layers' };
export const SOURCES = { navidrome: 'Navidrome', immich: 'Immich', server: 'Server', project: 'Project' };
const STATE = { running: ['run', 'Running'], waiting: ['info', 'Waiting'], stale: ['warn', 'Stale'], done: ['ok', 'Finished'] };

export const srcLabel = s => SOURCES[s] || String(s || '');
const where = t => { const m = /^#\/[^/]+\/([^/]+)/.exec(t.link || ''); return srcLabel(t.source) + (m ? ' · ' + m[1].replace(/\b\w/g, c => c.toUpperCase()) : ''); };
const stalePart = t => (t.state === 'stale' ? `status not updated for ${esc(fmtAge(t.age))}` : '');

function progress(t) {
  if (t.pct == null) return '';
  return `<div class="pbar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${t.pct}" aria-label="${esc(t.title)} progress"><u style="width:${t.pct}%"></u></div>`;
}
const count = t => (t.total ? `${esc(t.done == null ? '?' : t.done)} of ${esc(t.total)}` : '');
const pill = t => { const [s, w] = STATE[t.state] || ['info', t.state]; return statusPill(s, w); };

// one card: icon, title, source chip, progress, ETA or state
export function taskCard(t) {
  const meta = [count(t), t.eta ? 'ETA ' + esc(t.eta) : '', stalePart(t)].filter(Boolean).join(' · ');
  return `<a class="tcard" href="${esc(t.link || '#/tasks')}" data-state="${esc(t.state)}" data-src="tasks" title="Source: feed.tasks (${esc(t.id)})">
    <span class="top"><span class="ico">${icon(ICONS[t.source] || 'activity')}</span><span class="chip">${esc(where(t))}</span></span>
    <b>${esc(t.title)}</b>${progress(t)}<span class="tm fig" data-src="tasks">${meta || esc(t.detail || '')}</span>
    <span class="tf">${pill(t)}</span></a>`;
}

// one row: icon, title and source, progress, ETA, state, chevron
export function taskRow(t) {
  const note = t.detail && t.state !== 'stale' ? esc(t.detail) : stalePart(t);
  return `<a class="trow" href="${esc(t.link || '#/tasks')}" data-state="${esc(t.state)}" data-src="tasks" title="Source: feed.tasks (${esc(t.id)})">
    <span class="ico">${icon(ICONS[t.source] || 'activity')}</span>
    <span class="tt"><b>${esc(t.title)}</b><span class="muted">${esc(where(t))}${note ? ' · ' + note : ''}</span></span>
    <span class="tp">${progress(t)}<span class="muted">${count(t)}</span></span>
    <span class="te muted">${t.eta ? 'ETA ' + esc(t.eta) : ''}</span>
    <span class="ts">${pill(t)}</span><span class="go" aria-hidden="true">${icon('chevron-right')}</span></a>`;
}

export default b => `<div class="trows">${arr(b.items).map(taskRow).join('') || '<div class="empty">Nothing running.</div>'}</div>`;
