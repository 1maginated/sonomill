// kv.js - two-column key/value list; items are [key, value, path?]
import { esc } from '../util.js';
import { arr, pa, cl } from './shared.js';

export default b => `<div class="kv">${arr(b.items).map(it => {
  const [k, v, p] = Array.isArray(it) ? it : [it && it.key, it && it.value, it && it.path];
  return `<span>${esc(k)}</span><span class="${cl(p).trim()}"${pa(p)}>${esc(v)}</span>`;
}).join('')}</div>`;
