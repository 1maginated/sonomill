// services.js - service pill rows (plan 11.3). Block shape: {items:[{name, port, state, tone, ms, path}]}.
// tone: ok, warn, bad, muted (normally stopped, never an alert). Shape and word carry the state, never colour alone (plan 4.3).
import { esc } from '../util.js';
import { arr, pa, cl } from './shared.js';
import { dot, statusPill } from '../ui/pill.js';

const WORD = { up: 'Up', down: 'Down', stopped: 'Stopped' };

export function svcRow(s) {
  const tone = s.tone === 'muted' ? 'off' : (s.tone || (s.state === 'up' ? 'ok' : s.state === 'down' ? 'bad' : 'off'));
  const word = WORD[s.state] || String(s.state || '');
  const right = s.state === 'down' ? statusPill(tone === 'ok' ? 'bad' : tone, 'Down') : `<span>${esc(word)}${s.ms != null && s.state === 'up' ? ' · ' + esc(s.ms) + ' ms' : ''}</span>`;
  return `<li class="${cl(s.path).trim()}"${pa(s.path)}>${dot(s.state === 'down' ? tone : tone, s.name + ' ' + word)}<span class="nm">${esc(s.name)}</span>${s.port ? `<span class="pt">port ${esc(s.port)}</span>` : ''}<span class="r">${right}</span></li>`;
}

export default b => `<ul class="svcs">${arr(b.items).map(svcRow).join('') || '<li class="muted">No services reported.</li>'}</ul>`;
