// list.js - pill rows; items are strings or {text, path}
import { esc } from '../util.js';
import { arr, pa, cl } from './shared.js';

export default b => `<ul class="lst">${arr(b.items).map(i => {
  const o = i && typeof i === 'object' ? i : { text: i };
  return `<li class="${cl(o.path).trim()}"${pa(o.path)}>${esc(o.text)}</li>`;
}).join('')}</ul>`;
