// navidrome.js - System > Navidrome (#/system/navidrome): is the music server up, how fast it answers, who plays on it.
// 24 Dec 2026 (roadmap 86d): moved here from Library, because people open it when playback breaks, not to look after songs.
// #/navidrome and #/library/navidrome still open it (ALIASES in pages.js).
import { store } from '../store.js';
import { icon } from '../ui/icon.js';
import { pick, block, section, bodyOf, subOf, put, text, unavailable, watchPanel, waiting, tickWaits } from '../ui/sections.js';

export function navidrome(root) {
  root.innerHTML = `<div class="sys-grid">
    ${section({ id: 'nd', ic: 'music', title: 'Navidrome', sub: '', cls: 'full', body: waiting('Checking Navidrome') })}
    ${section({ id: 'starts', ic: 'activity', title: 'Track starts, last 24 hours', sub: '', cls: 'wide', body: waiting('Loading') })}
    ${section({ id: 'players', ic: 'headphones', title: 'Players', sub: 'last 7 days', body: waiting('Loading') })}
    ${section({ id: 'resp', ic: 'gauge', title: 'Response time', sub: '', cls: 'full', body: waiting('Loading') })}</div>`;
  const metric = (f, k) => { const m = f && f.metrics && f.metrics[k]; return m && m.value !== undefined ? m.value : null; };
  const num = n => (n == null ? 'n/a' : Number(n).toLocaleString());
  const draw = () => {
    const f = store.get('feed');
    if (!f) return;
    const up = metric(f, 'nav_up'), age = metric(f, 'backup_age_s');
    text(subOf(root, 'nd'), up === false ? 'not answering' : up ? ['up', metric(f, 'nav_container')].filter(Boolean).join(' · ') : 'status unknown');
    put(bodyOf(root, 'nd'), up === false ? `<div class="calm bad">${icon('triangle-alert')}<span><b>Navidrome does not answer.</b> No phone or browser can play music.</span></div>`
      : `<div class="kpis"><div class="kpi"><b>${metric(f, 'nav_ms') == null ? 'n/a' : metric(f, 'nav_ms') + ' ms'}</b><span>answer time</span></div>
        <div class="kpi"><b>${num(metric(f, 'song_count'))}</b><span>songs</span></div>
        <div class="kpi"><b>${num(metric(f, 'starts_24h'))}</b><span>track starts today</span><i>${num(metric(f, 'starts_7d'))} in 7 days</i></div>
        <div class="kpi"><b>${metric(f, 'nav_db_mb') == null ? 'n/a' : metric(f, 'nav_db_mb') + ' MB'}</b><span>database</span><i>${age == null ? '' : 'newest backup ' + Math.round(age / 3600) + ' h old'}</i></div></div>`);
  };
  draw();
  const off = store.on('feed', draw);
  const stopW = tickWaits(root);
  const w = watchPanel(root, 'navidrome', 60, r => {
    put(bodyOf(root, 'starts'), block(pick(r, 'spark')) || unavailable('No starts recorded.'));
    put(bodyOf(root, 'players'), block(pick(r, 'table')) || unavailable('No players seen.'));
    put(bodyOf(root, 'resp'), block(pick(r, 'line')) || unavailable('No response-time history yet.'));
  }, () => put(bodyOf(root, 'starts'), unavailable('The Navidrome panel did not answer.')));
  return () => { off(); w.stop(); stopW(); };
}
