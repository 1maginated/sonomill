// photos.js - Photos (dashboard redesign, 21 Nov 2026): Immich at a glance. Replaces the assembled Immich page.
// Figures: /api/feed (immich panel's metrics) and the immich panel's own queue table and queue-depth chart. Read-only.
import { esc } from '../util.js';
import { store } from '../store.js';
import { icon } from '../ui/icon.js';
import { section, bodyOf, subOf, metaOf, put, text, num, unavailable, pick, block, watchPanel, waiting, tickWaits, freshness } from '../ui/sections.js';

const metric = (f, k) => { const m = f && f.metrics && f.metrics[k]; return m && m.value !== undefined ? m.value : null; };
const cell = c => (c && typeof c === 'object' ? c.v : c);

export function mount(root) {
  root.innerHTML = `<div class="sys-grid">
    ${section({ id: 'lib', ic: 'image', title: 'Immich', sub: '', cls: 'full', body: waiting('Checking Immich') })}
    ${section({ id: 'q', ic: 'activity', title: 'Background jobs', sub: 'thumbnails, faces, search and video', cls: 'wide', body: waiting('Reading the job queues') })}
    ${section({ id: 'disk', ic: 'hard-drive', title: 'Storage', sub: 'the D: drive holds the library', body: waiting('Checking') })}
    ${section({ id: 'qh', ic: 'clock', title: 'Queue depth over time', sub: '', cls: 'full', body: waiting('Loading') })}</div>`;
  const stopW = tickWaits(root);
  function draw() {
    const f = store.get('feed');
    if (!f) return;
    const up = metric(f, 'immich_up'), d = metric(f, 'immich_disk') || {};
    text(subOf(root, 'lib'), up === false ? 'not answering' : up ? 'up' : 'status unknown');
    put(bodyOf(root, 'lib'), up === false ? `<div class="calm bad">${icon('triangle-alert')}<span><b>Immich does not answer on port 2283.</b> Photos are not being backed up from the phone.</span></div>`
      : `<div class="kpis"><div class="kpi"><b>${num(metric(f, 'immich_photos'))}</b><span>photos</span></div><div class="kpi"><b>${num(metric(f, 'immich_videos'))}</b><span>videos</span></div>
        <div class="kpi"><b>${esc(metric(f, 'immich_library') || 'n/a')}</b><span>library size</span></div></div>`);
    put(bodyOf(root, 'disk'), d.used_pct != null ? `<div class="prog"><span class="pl">D:</span><span class="pb"><u style="width:${Math.round(d.used_pct)}%"></u></span><span class="pv">${esc(d.free)} free</span><i>${Math.round(d.used_pct)}% of ${esc(d.total)} used</i></div>` : unavailable('No disk reading.'));
  }
  draw();
  const off = store.on('feed', draw);
  const w = watchPanel(root, 'immich', 60, r => {
    text(metaOf(root, 'q'), freshness(r));
    const t = pick(r, 'table');
    if (!t) { put(bodyOf(root, 'q'), unavailable('Immich sent no queue table.')); }
    else {
      const rows = (t.rows || []).map(x => ({ name: cell(x[0]), a: Number(cell(x[1])) || 0, w: Number(cell(x[2])) || 0, f: Number(cell(x[3])) || 0 }));
      const busy = rows.filter(x => x.a || x.w || x.f);
      text(subOf(root, 'q'), busy.length ? busy.length + ' of ' + rows.length + ' queues have work' : 'all ' + rows.length + ' queues idle');
      put(bodyOf(root, 'q'), (busy.length ? `<div class="jobs">${busy.map(x => `<div class="job"><span class="dot" data-s="${x.f ? 'bad' : 'run'}" aria-hidden="true"></span><b>${esc(x.name)}</b>
          <span class="muted">${x.a} active · ${x.w} waiting</span>${x.f ? `<span class="tag solid">${x.f} failed</span>` : '<span></span>'}</div>`).join('')}</div>`
        : `<p class="calm-line">${icon('circle-check')}Every job queue is idle.</p>`) + `<details class="more-d"><summary>All ${rows.length} queues</summary>${block(t)}</details>`);
    }
    put(bodyOf(root, 'qh'), block(pick(r, 'line')) || unavailable('No queue history yet.'));
  }, () => put(bodyOf(root, 'q'), unavailable('The Immich panel did not answer.')));
  return () => { off(); w.stop(); stopW(); };
}
