// timeline.js - dated rows
import { esc } from '../util.js';
import { arr, pa, cl, toneMark } from './shared.js';

export default b => `<ul class="tl">${arr(b.items).map(i =>
  `<li class="${cl(i.path).trim()}"${pa(i.path)}><time>${esc(i.when)}</time><span>${toneMark(i.tone)}${esc(i.text)}</span></li>`).join('')}</ul>`;
