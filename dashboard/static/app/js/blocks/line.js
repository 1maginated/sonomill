// line.js - smooth line chart (plan 4.7, 13.3): hairline lines, up to 3 series, 3 faint guide lines, a black tooltip chip on hover, tap or arrow keys,
// and a range control. Two ways to get data: values in the block ({labels, series:[{name, values}]}) or a history source
// ({source:{history:["cpu","ram_pct"], ranges:["24h","7d","14d"]}}) that asks /api/history for the chosen range.
// The block renderer only writes the frame; mountLine() fills it (card.js and the pages call hydrate()).
import { esc } from '../util.js';
import { getJSON } from '../api.js';

const RANGE_TXT = { '24h': '24 h', '7d': '7 d', '14d': '14 d' };
const RANGE_LONG = { '24h': 'last 24 hours', '7d': 'last 7 days', '14d': 'last 14 days' };

export function lineHtml(spec) {
  const ranges = (spec.source && spec.source.ranges) || spec.ranges || [];
  const cur = spec.range || ranges[0] || '';
  return `<div class="linebox" data-line="${esc(JSON.stringify(spec))}">
    <div class="lhead">${ranges.length > 1 ? `<div class="lr" role="radiogroup" aria-label="Time range">${ranges.map(r =>
      `<button type="button" role="radio" data-r="${esc(r)}" aria-checked="${r === cur}" tabindex="${r === cur ? 0 : -1}">${esc(RANGE_TXT[r] || r)}</button>`).join('')}</div>` : '<span></span>'}
      <div class="lleg" aria-hidden="true"></div></div>
    <div class="lplot" tabindex="0" role="img" aria-label="Line chart, loading"><div class="yl" style="top:0">100</div><div class="yl" style="top:50%">50</div><div class="yl" style="top:100%">0</div><div class="pa"></div></div>
    <div class="lx"><span></span><span></span><span></span></div></div>`;
}

// Catmull-Rom to cubic Bezier through the points of one unbroken run
function path(pts) {
  if (pts.length < 2) return '';
  let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    d += ` C${(p1[0] + (p2[0] - p0[0]) / 6).toFixed(1)},${(p1[1] + (p2[1] - p0[1]) / 6).toFixed(1)} ${(p2[0] - (p3[0] - p1[0]) / 6).toFixed(1)},${(p2[1] - (p3[1] - p1[1]) / 6).toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
  }
  return d;
}

const fmtT = (t, r) => {
  const d = new Date(t * 1000);
  return r === '24h' ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString([], { weekday: 'short', day: 'numeric' }) + ' ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
};

export function mountLine(box) {
  let spec;
  try { spec = JSON.parse(box.dataset.line); } catch (e) { return null; }
  const ranges = (spec.source && spec.source.ranges) || spec.ranges || [];
  const names = spec.names || {}, unit = spec.unit || '';
  let range = spec.range || ranges[0] || '', data = null, cursor = -1, dead = false;
  const q = s => box.querySelector(s), plot = q('.lplot'), pa = q('.pa'), leg = q('.lleg'), lx = q('.lx');
  const series = () => {
    if (data && data.series && !Array.isArray(data.series)) return Object.keys(data.series).map(k => ({ key: k, name: names[k] || k, values: data.series[k] }));
    return ((data && data.series) || []).map((s, n) => ({ key: s.name || String(n), name: s.name || String(n), values: s.values }));
  };
  const got = ss => ss.flatMap(s => s.values.filter(v => v != null));
  const yMax = ss => unit === '%' ? 100 : Math.max(1, ...got(ss));
  const axis = v => String(v < 3 ? Math.round(v * 10) / 10 : Math.round(v));   // half of 1 is 0.5, not another 1
  const none = () => { pa.innerHTML = '<div class="lnone">No data yet.</div>'; leg.innerHTML = lx.innerHTML = ''; plot.querySelectorAll('.yl').forEach(el => { el.textContent = ''; }); plot.setAttribute('aria-label', 'Line chart, no data yet'); };

  function draw() {
    const ss = series(), labels = (data && data.labels) || [];
    if (!labels.length || !got(ss).length) return none();
    const W = 600, H = 150, n = labels.length, m = yMax(ss);
    const X = i => (n < 2 ? W / 2 : (i / (n - 1)) * W), Y = v => H - (Math.max(0, Math.min(m, v)) / m) * H;
    const lines = ss.map((s, si) => {
      const runs = []; let cur = [];
      s.values.forEach((v, i) => { if (v == null) { if (cur.length) runs.push(cur); cur = []; } else cur.push([X(i), Y(v)]); });
      if (cur.length) runs.push(cur);
      return runs.map(r => (r.length > 1 ? `<path class="ln s${si}" d="${path(r)}"/>` : '')).join('');
    }).join('');
    pa.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><line class="gl" x1="0" x2="${W}" y1="0.5" y2="0.5"/><line class="gl" x1="0" x2="${W}" y1="${H / 2}" y2="${H / 2}"/><line class="gl" x1="0" x2="${W}" y1="${H - 0.5}" y2="${H - 0.5}"/>${lines}</svg><div class="lcur" hidden></div>${ss.map((s, si) => `<div class="ldot s${si}" hidden></div>`).join('')}<div class="ltip" hidden></div>`;
    plot.querySelectorAll('.yl').forEach((el, k) => { el.textContent = k === 0 ? axis(m) : k === 1 ? axis(m / 2) : '0'; });
    const last = s => { for (let i = s.values.length - 1; i >= 0; i--) if (s.values[i] != null) return s.values[i]; return null; };
    leg.innerHTML = ss.map((s, si) => `<span><i></i>${esc(s.name)} <b>${last(s) == null ? 'n/a' : esc(Math.round(last(s) * 10) / 10 + unit)}</b></span>`).join('');
    lx.innerHTML = [0, Math.floor((n - 1) / 2), n - 1].map(i => `<span>${esc(fmtT(labels[i], data.range || range))}</span>`).join('');
    plot.setAttribute('aria-label', `Line chart, ${RANGE_LONG[data.range || range] || ''}: ` + ss.map(s => `${s.name} now ${last(s) == null ? 'n/a' : Math.round(last(s)) + unit}`).join(', ') + '. Use the arrow keys to read values.');
  }

  function show(i) {
    const ss = series(), labels = (data && data.labels) || [], n = labels.length;
    const tip = pa.querySelector('.ltip'), cur = pa.querySelector('.lcur'), dots = pa.querySelectorAll('.ldot');
    if (!tip || i < 0 || i >= n) { if (tip) { tip.hidden = true; cur.hidden = true; dots.forEach(d => { d.hidden = true; }); } return; }
    cursor = i;
    const left = n < 2 ? 50 : (i / (n - 1)) * 100, m = yMax(ss);
    cur.hidden = false; cur.style.left = left + '%';
    ss.forEach((s, si) => { const d = dots[si], v = s.values[i]; if (!d) return; d.hidden = v == null; if (v != null) { d.style.left = left + '%'; d.style.top = (100 - (Math.max(0, Math.min(m, v)) / m) * 100) + '%'; } });
    tip.hidden = false;
    tip.innerHTML = `${esc(fmtT(labels[i], data.range || range))} · ` + ss.map(s => `${esc(s.name)} ${s.values[i] == null ? 'n/a' : esc(Math.round(s.values[i] * 10) / 10 + unit)}`).join(' · ');
    tip.style.left = Math.min(78, Math.max(22, left)) + '%';
  }
  const idxAt = e => { const r = pa.getBoundingClientRect(), n = ((data && data.labels) || []).length; return n < 2 ? 0 : Math.round(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * (n - 1)); };
  plot.addEventListener('pointermove', e => show(idxAt(e)));
  plot.addEventListener('pointerdown', e => show(idxAt(e)));
  plot.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') show(-1); });
  plot.addEventListener('keydown', e => {
    const n = ((data && data.labels) || []).length;
    if (!n) return;
    if (e.key === 'ArrowLeft') { e.preventDefault(); show(Math.max(0, (cursor < 0 ? n : cursor) - 1)); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); show(Math.min(n - 1, cursor + 1)); }
    else if (e.key === 'Escape') show(-1);
  });
  plot.addEventListener('blur', () => show(-1));

  async function load() {
    if (dead) return;
    if (spec.source && spec.source.history) {
      try {
        data = await getJSON(`/api/history?series=${encodeURIComponent(spec.source.history.join(','))}&range=${encodeURIComponent(range)}`);
        box.classList.remove('lerr');
      } catch (e) { box.classList.add('lerr'); if (!data) { pa.innerHTML = '<div class="lnone">History is unavailable.</div>'; return; } }
    } else data = { labels: spec.labels || [], series: spec.series || [], range };
    draw();
  }
  q('.lr') && q('.lr').addEventListener('click', e => {
    const b = e.target.closest('[data-r]'); if (!b || b.dataset.r === range) return;
    range = b.dataset.r;
    box.querySelectorAll('.lr [data-r]').forEach(x => { const on = x.dataset.r === range; x.setAttribute('aria-checked', String(on)); x.tabIndex = on ? 0 : -1; });
    cursor = -1; load();
  });
  q('.lr') && q('.lr').addEventListener('keydown', e => {
    const all = Array.from(box.querySelectorAll('.lr [data-r]')); let n = all.indexOf(document.activeElement);
    if (n < 0) return;
    if (e.key === 'ArrowRight') n = (n + 1) % all.length; else if (e.key === 'ArrowLeft') n = (n - 1 + all.length) % all.length; else return;
    e.preventDefault(); all[n].focus(); all[n].click();
  });
  load();
  // the chart refreshes itself once a minute while it is on a visible page; it stops when it leaves the page
  const timer = setInterval(() => { if (!box.isConnected) { dead = true; clearInterval(timer); } else if (!document.hidden) load(); }, 60000);
  return { refresh: load, stop() { dead = true; clearInterval(timer); } };
}

export default b => lineHtml(b);
