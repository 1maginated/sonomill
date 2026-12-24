// exposureform.js - the form pieces Settings > Connections and Settings > Sign-in and security share: rows for the settings of
// panels\exposure.py (sonomill/settings/exposure.py), and what changed. 24 Dec 2026 (roadmap 78d), from exposuresettings.js.
import { esc } from '../util.js';

export const URL_ACT = a => '/api/action/exposure/' + a;
const LISTS = ['listener_web.trusted_proxies', 'listener_web.blocked_logins', 'admin_web.allow_ranges'];


export const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
export const field = (d, k) => d.fields.find(f => f.key === k);
const fid = k => 'cx-' + k.replace(/[._]/g, '-');

export function lockNote(d, k) {
  return d.locked[k] ? `<small class="cx-lock">Set by <code>${esc(d.locked[k])}</code>${d.docker ? ' in .env' : ' in the environment'}. Change it there.</small>` : '';
}

export function textRow(d, draft, k, opts = {}) {
  const f = field(d, k), v = draft[k], lock = !!d.locked[k];
  const val = Array.isArray(v) ? v.join(', ') : (v == null ? '' : String(v));
  return `<label class="cx-field" for="${fid(k)}"><span><b>${esc(f.label)}</b>${f.restart ? ' <span class="cx-tag">after a restart</span>' : ''}</span>
    <input class="inp plain" id="${fid(k)}" data-k="${esc(k)}" ${opts.num ? `type="number" inputmode="numeric" min="${f.min}" max="${f.max}" step="1"` : 'type="text"'}
      value="${esc(val)}" ${opts.ph ? `placeholder="${esc(opts.ph)}"` : ''} spellcheck="false" autocapitalize="off" autocomplete="off" ${lock ? 'disabled' : ''}
      ${f.help ? `aria-describedby="${fid(k)}-h"` : ''}>
    ${f.help ? `<small id="${fid(k)}-h">${esc(f.help)}</small>` : ''}${lockNote(d, k)}</label>`;
}

export function checkRow(d, draft, k, sub) {
  const f = field(d, k), lock = !!d.locked[k];
  return `<label class="cs-check"><input type="checkbox" id="${fid(k)}" data-k="${esc(k)}" ${draft[k] ? 'checked' : ''} ${lock ? 'disabled' : ''}>
    <span><b>${esc(f.label)}</b><small>${esc(sub || f.help)}</small>${lockNote(d, k)}</span></label>`;
}

export const changesOf = (d, draft) => Object.fromEntries(Object.keys(draft).filter(k => !same(draft[k], d.settings[k])).map(k => [k, draft[k]]));

// what somebody typed or ticked, into the draft
export function readInto(d, draft, t) {
  const k = t.dataset.k, f = field(d, k);
  if (t.type === 'checkbox') draft[k] = t.checked;
  else if (f.kind === 'int') { const v = parseInt(t.value, 10); draft[k] = Number.isNaN(v) ? t.value : v; }
  else if (LISTS.includes(k)) draft[k] = t.value.split(',').map(s => s.trim()).filter(Boolean);
  else draft[k] = t.value.trim();
}
