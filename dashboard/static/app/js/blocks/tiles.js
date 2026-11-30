// tiles.js - small tiles with an optional progress bar
import { esc } from '../util.js';
import { arr, pa, cl, pct, toneMark } from './shared.js';

export default b => `<div class="tiles">${arr(b.items).map(i =>
  `<div class="tile${cl(i.path)}"${pa(i.path)}><b>${toneMark(i.tone)}${esc(i.label)}</b><span title="${esc(i.value)}">${esc(i.value)}</span>${i.sub ? `<i>${esc(i.sub)}</i>` : ''}${i.pct != null ? `<div class="pb"><u style="width:${pct(i.pct, 100).toFixed(1)}%"></u></div>` : ''}</div>`).join('')}</div>`;
