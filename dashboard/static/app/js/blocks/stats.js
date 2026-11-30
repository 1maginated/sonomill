// stats.js - tile row; {hero:true} makes the first figure large (plan 11.3)
import { esc } from '../util.js';
import { arr, pa, cl, toneMark } from './shared.js';

export default b => `<div class="stats">${arr(b.items).map((i, n) =>
  `<div class="stat${b.hero && n === 0 ? ' hero' : ''}${cl(i.path)}"${pa(i.path)}><b>${esc(i.value)}</b><span>${toneMark(i.tone)}${esc(i.label)}</span>${i.sub ? `<i>${esc(i.sub)}</i>` : ''}</div>`).join('')}</div>`;
