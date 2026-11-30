// shared.js - helpers every block renderer uses. Panel data is always escaped (plan X12); `html` flags are not supported.
import { esc, level } from '../util.js';

// click-through paths: a path gets a data attribute and a click class; the card copies it (the folder browser arrives in Phase 8)
export const pa = p => (p ? ` data-path="${esc(p)}" title="Click to open ${esc(p)}" tabindex="0" role="button"` : '');
export const cl = p => (p ? ' click' : '');
export const arr = x => (Array.isArray(x) ? x : []);
export const pct = (v, max) => {
  const m = Number(max) || 1, n = (Number(v) / m) * 100;
  return Number.isFinite(n) ? Math.max(0, Math.min(100, n)) : 0;
};

// words that go with a tone so a warning or failure never depends on colour (plan 4.3)
const TONE_WORD = { warn: 'Attention', bad: 'Problem', run: 'Running' };
export function toneMark(tone) {
  const s = level(tone);
  if (!TONE_WORD[s] || !tone) return '';
  return `<span class="dot" data-s="${s}" aria-hidden="true"></span><span class="sr-only">${TONE_WORD[s]}: </span>`;
}
export const toneWord = tone => TONE_WORD[level(tone)] || '';
