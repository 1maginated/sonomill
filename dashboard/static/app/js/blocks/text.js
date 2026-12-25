// text.js - one muted paragraph; a warning or failure tone becomes a pill with a word and an icon (plan 4.3)
import { codeText, level } from '../util.js';
import { pa, cl } from './shared.js';
import { statusPill } from '../ui/pill.js';

export default b => {
  const s = level(b.tone);
  const mark = b.tone && (s === 'warn' || s === 'bad') ? statusPill(s) : '';
  return `<div class="txt${cl(b.path)}"${pa(b.path)}>${mark}<span>${codeText(b.text)}</span></div>`;
};
