// ring.js - ring gauge (plan 4.7): 8 px track, 8 px arc in ink, the figure in the middle, a caption below.
// Block shape: {items:[{label, value, max, text, sub, path}]}. A missing value draws a dashed muted ring with "n/a" so the layout never moves.
import { esc } from '../util.js';
import { arr, pa, cl, pct } from './shared.js';

const CIRC = 2 * Math.PI * 42;

export function ringHtml(i, src) {
  const na = i.value == null || !Number.isFinite(Number(i.value));
  const p = na ? 0 : pct(i.value, i.max == null ? 100 : i.max);
  const text = na ? 'n/a' : (i.text != null ? i.text : Math.round(p) + '%');
  const s = src ? ` data-src="${esc(src)}"` : '';
  return `<div class="ring${na ? ' na' : ''}${cl(i.path)}"${pa(i.path)}${s}><div class="rg">
    <svg viewBox="0 0 100 100" role="img" aria-label="${esc(i.label)} ${esc(text)}"><circle class="trk" cx="50" cy="50" r="42"/><circle class="arc" cx="50" cy="50" r="42" transform="rotate(-90 50 50)" stroke-dasharray="${(CIRC * p / 100).toFixed(1)} ${CIRC.toFixed(1)}"/></svg>
    <div class="mid${s ? ' fig' : ''}"${s}>${esc(text)}</div></div><span class="cap">${esc(i.label)}</span>${i.sub ? `<span class="sub">${esc(i.sub)}</span>` : ''}</div>`;
}

export default b => `<div class="rings">${arr(b.items).map(i => ringHtml(i)).join('')}</div>`;
