// spark.js - column chart (the smooth "line" style arrives with the line block in Phase 4)
import { esc } from '../util.js';
import { arr } from './shared.js';

export default b => {
  const v = arr(b.values).map(Number).map(x => (Number.isFinite(x) ? x : 0)), labels = arr(b.labels), n = v.length;
  if (!n) return '<div class="empty">No data yet.</div>';
  const m = Math.max(1, ...v), top = Math.max(0, ...v), w = 300, h = 56, g = 2, bw = Math.max(1, (w - g * (n - 1)) / n);
  const rects = v.map((x, i) => {
    const bh = Math.max(x > 0 ? 1.5 : 0, (x / m) * (h - 4));
    return `<rect x="${(i * (bw + g)).toFixed(1)}" y="${(h - bh).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" rx="1" fill="currentColor"><title>${esc(labels[i])}: ${x}</title></rect>`;
  }).join('');
  return `<svg class="sp" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Column chart, maximum ${top}">${rects}</svg><div class="axis"><span>${esc(labels[0])}</span><span>${top ? 'max ' + top : 'none yet'}</span><span>${esc(labels[n - 1])}</span></div>`;
};
