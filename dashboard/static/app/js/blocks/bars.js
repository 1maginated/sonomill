// bars.js - progress rows (the "ring" style hint arrives with the ring block in Phase 4)
import { esc } from '../util.js';
import { arr, pa, cl, pct } from './shared.js';

export default b => arr(b.items).map(i =>
  `<div class="bar${cl(i.path)}"${pa(i.path)}><span class="l" title="${esc(i.label)}">${esc(i.label)}</span><span class="t"><span class="f" style="width:${pct(i.value, i.max).toFixed(1)}%"></span></span><span class="v">${esc(i.text != null ? i.text : i.value)}</span></div>`).join('');
