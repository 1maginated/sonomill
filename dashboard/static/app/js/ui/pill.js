// pill.js - status dot, status pill, count badge (plan 4.3: shape and word first, hue optional)
import { esc, level } from '../util.js';
import { icon } from './icon.js';

const WORDS = { ok: 'OK', warn: 'Attention', bad: 'Problem', run: 'Running', off: 'Off', info: 'Info' };

// a dot with an accessible name; `label` overrides the default word
export function dot(state, label) {
  const s = level(state);
  return `<span class="dot" data-s="${s}" role="img" aria-label="${esc(label || WORDS[s])}"></span>`;
}

// ok is quiet (dot + text), warn is an outlined pill, bad is a solid pill; both carry an icon and a word
export function statusPill(state, text) {
  const s = level(state);
  const t = text == null || text === '' ? WORDS[s] : text;
  if (s === 'warn' || s === 'bad') return `<span class="pill ${s}">${icon('triangle-alert')}${esc(t)}</span>`;
  if (s === 'ok' || s === 'run') return `<span class="pill"><span class="dot" data-s="${s}" aria-hidden="true"></span>${esc(t)}</span>`;
  return `<span class="pill">${esc(t)}</span>`;
}

export const badge = (n, outlined = false) => (Number(n) > 0 ? `<span class="badge${outlined ? ' out' : ''}">${Number(n) > 99 ? '99+' : Number(n)}</span>` : '');
