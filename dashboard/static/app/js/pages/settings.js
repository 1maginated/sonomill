// settings.js - Settings: the menu of 15 rows (pages/settingsmenu.js, 24 Dec 2026, roadmap 78c) and the screens it opens: Appearance, Covers, Worker, Schedule, Services and keys (pages/keys.js), Updates, About this dashboard, Data sources.
// 21 Dec 2026 (roadmap 66, A5): "Access and devices" became "About this dashboard" (same #/settings/access address).
// Redesign (21 Nov 2026): panels are data sources now. Data sources lists each one, where the app shows it and how fresh it is;
// it never draws panels as live cards; a panel that names no page is only listed here (18 Dec 2026).
import { esc, age } from '../util.js';
import { store, ls, prefs } from '../store.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';
import { shownAt, isUnplaced } from '../pages.js';
import { applyPrefs } from '../prefs.js';
import { refractSupported } from '../refract.js';
import { toast } from '../ui/toast.js';
import { mount as coverSettings } from './coversettings.js';
import { mount as workerSettings } from './workersettings.js';
import { mount as lyricsSettings } from './lyricssettings.js';
import { mount as exposureSettings } from './exposuresettings.js';
import { mount as alertSettings } from './alertsettings.js';
import { mount as updateSettings } from './updatesettings.js';
import { mount as setupGuide } from './setupguide.js';
import { mount as startupSettings } from './startupsettings.js';
import { mount as navidromeSettings } from './navidromesettings.js';
import { mount as librarySettings } from './librarysettings.js';
import { mount as settingsMenu } from './settingsmenu.js';

function modules(root) {
  const panels = store.get('panels') || [];
  const loose = panels.filter(isUnplaced).length;
  root.innerHTML = `<section class="card modtable" aria-labelledby="mt">
      <div class="chead"><span class="ico">${icon('puzzle')}</span><div class="ct"><h3 id="mt">Data sources</h3>
      <div class="sum">${panels.length} Python panels in dashboard\\panels feed the pages${loose ? `; ${loose} ${loose === 1 ? 'names' : 'name'} no page and ${loose === 1 ? 'is' : 'are'} only listed here` : ''}</div></div></div>
      <div class="tw"><table><thead><tr><th>Source</th><th>Shown on</th><th>Kind</th><th>Status</th></tr></thead><tbody id="modrows"></tbody></table></div>
      <p class="sx-foot">A source that fails to load shows its error here and as a dashboard notice on System, Health; it never counts as a problem with the server. Most load errors clear after the Navidrome Dashboard task is restarted.</p></section>`;
  const body = root.querySelector('#modrows');
  const drawRows = () => {
    const feed = store.get('feed'), fp = (feed && feed.panels) || {};
    const html = panels.map(p => {
      const f = fp[p.id], w = shownAt(p);
      const st = f ? (f.error ? statusPill('bad', 'Error') + `<br><span class="faint">${esc(f.error)}</span>` : `fresh, ${esc(age(f.age))} old`) : '<span class="faint">not read yet</span>';
      return `<tr><td data-h="Source"><span><b>${esc(p.title || p.id)}</b><br><code>${esc(p.id)}</code></span></td><td data-h="Shown on"><a href="${esc(w.href)}">${esc(w.label)}</a></td>` +
        `<td data-h="Kind">${p.has_feed ? 'live summary' : 'on request'}${p.has_act ? ', has buttons' : ''}</td><td data-h="Status">${st}</td></tr>`;
    }).join('');
    if (body.__h !== html) { body.innerHTML = html; body.__h = html; }
  };
  drawRows();
  const off = store.on('feed', drawRows);
  return () => off();
}

function access(root) {
  const info = store.get('info') || {};
  const token = ls.has('navdash.agtok');
  root.innerHTML = `<section class="card"><div class="chead"><span class="ico">${icon('shield')}</span><div class="ct"><h3>About this dashboard</h3><div class="sum">Read-only. Nothing secret is shown here.</div></div></div>
    <div class="kvgrid"><span>Viewing from</span><b>${esc(info.viewer || 'unknown')}</b>
    <span>Listening on</span><b class="num">${esc((info.bound || []).join(', ') || 'unknown')}</b>
    <span>Dashboard version</span><b>${esc(info.version || 'unknown')}</b>
    <span>Prompt-box token in this browser</span><b>${token ? 'Saved' : 'Not saved'}</b>
    <span>Who can use this dashboard</span><a class="btn sm" href="#/settings/security">Sign-in and security</a>
    <span>Cover review</span><a class="btn sm" href="#/library/review">Library, Cover review</a></div></section>`;
  return () => {};
}

function config(root) {
  const sig = prefs.signal(), bd = prefs.backdrop(), gl = Math.max(0, Math.min(100, Number(prefs.glass()) || 0)), rf = prefs.refract() !== false;
  const lens = Math.max(0, Math.min(64, Number(prefs.glassLens()) || 0)), reflection = Math.max(0, Math.min(100, Number(prefs.glassReflection()) || 0));
  root.innerHTML = `<section class="card ap"><div class="chead"><span class="ico">${icon('sliders')}</span><div class="ct"><h3>Configuration</h3><div class="sum">Stored in this browser only.</div></div></div>
    <div class="switchrow"><div><b>Status colour</b><div class="muted">Green, amber and red on the status dot and the edge of alert rows only. Shapes and words are always shown.</div></div>
    <div class="toggle" role="group" aria-label="Status colour"><button type="button" data-sig="hue" aria-pressed="${sig === 'hue'}">Colour</button><button type="button" data-sig="mono" aria-pressed="${sig !== 'hue'}">Monochrome</button></div></div>
    <div class="switchrow"><div><b>Liquid glass</b><div class="muted">How clear and glassy the panels are. 0 is the old frosted look; higher lets the backdrop picture show through, with a thinner blur and a bright edge. Lower it if text is hard to read over a busy picture.</div></div>
    <div class="glassctl"><input type="range" id="glass" min="0" max="100" step="1" value="${gl}" aria-label="Liquid glass amount"><output id="glassv" class="num" for="glass">${gl}</output></div></div>
    <div class="switchrow"><div><b>Edge refraction</b><div class="muted">Bends the live wallpaper at each panel edge like a thick glass lens. ${refractSupported() ? 'Turn it off if the page feels slow.' : 'This browser cannot apply the SVG backdrop lens, so the normal glass is shown.'}</div></div>
    <div class="toggle" role="group" aria-label="Edge refraction"><button type="button" data-rf="1" aria-pressed="${rf}">On</button><button type="button" data-rf="0" aria-pressed="${!rf}">Off</button></div></div>
    <div class="switchrow"><div><b>Lens strength</b><div class="muted">Tune how much the wallpaper bends through the glass edge. Set to 0 for smooth glass without distortion.</div></div>
    <div class="glassctl"><input type="range" id="glass-lens" min="0" max="64" step="1" value="${lens}" aria-label="Lens refraction strength" ${refractSupported() ? '' : 'disabled'}><output id="glass-lens-v" class="num" for="glass-lens">${lens}</output></div></div>
    <div class="switchrow"><div><b>Reflection</b><div class="muted">Adjust the soft highlight and rim brightness without changing wallpaper visibility.</div></div>
    <div class="glassctl"><input type="range" id="glass-reflection" min="0" max="100" step="1" value="${reflection}" aria-label="Glass reflection strength"><output id="glass-reflection-v" class="num" for="glass-reflection">${reflection}</output></div></div>
    <div><b>Wallpaper</b><div class="muted">Use an image or a short, muted MP4/WebM video (up to 24 MB). Videos loop silently and pause when reduced motion is enabled. Uploaded files are saved on the dashboard server; paste the /app/ path to use one on another device.</div>
    <div class="switchrow" style="margin-top:8px"><input class="inp plain" id="bd" type="text" inputmode="url" placeholder="/app/wallpaper.jpg" value="${esc(bd)}" aria-label="Wallpaper path" style="flex:1;min-width:200px">
    <button type="button" class="btn pri" id="bdsave">Apply</button><button type="button" class="btn" id="bdclear">Clear</button><button type="button" class="btn" id="bdup">Upload wallpaper</button><input type="file" id="bdfile" accept="image/*,video/mp4,video/webm" hidden></div>
    <label class="wallpaper-palette"><input type="checkbox" id="wallpaper-palette" ${prefs.wallpaperPalette() ? 'checked' : ''}> <span><b>Match wallpaper colours</b><small>Use the wallpaper’s colours for highlights and charts. Text colours stay tuned for contrast.</small></span></label></div></section>`;
  const extra = document.createElement('div');
  extra.className = 'uiprefs';
  extra.innerHTML = '<div class="switchrow"><div><b>Theme</b><div class="muted">Choose light, dark, or follow this device.</div></div><select class="inp plain" id="ui-theme" aria-label="Theme"><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option></select></div>' +
    '<div class="switchrow"><div><b>Density</b><div class="muted">Tighter cards and spacing show more at once.</div></div><select class="inp plain" id="ui-density" aria-label="Dashboard density"><option value="comfortable">Comfortable</option><option value="compact">Compact</option></select></div>' +
    '<div class="switchrow"><div><b>Text size</b><div class="muted">Increase default text size.</div></div><select class="inp plain" id="ui-text-size" aria-label="Text size"><option value="normal">Normal</option><option value="large">Large</option></select></div>' +
    '<div class="switchrow"><div><b>Start page</b><div class="muted">Used when opening the dashboard without a page link.</div></div><select class="inp plain" id="ui-home" aria-label="Start page"><option value="overview">Home, Today</option><option value="listening">Listening</option><option value="library">Library</option><option value="system">System</option></select></div>' +
    '<fieldset class="ovprefs"><legend>Today sections</legend><label><input type="checkbox" data-overview="needs"> Needs you</label><label><input type="checkbox" data-overview="safety"> Safety</label><label><input type="checkbox" data-overview="music"> Music</label><label><input type="checkbox" data-overview="server"> Server</label><label><input type="checkbox" data-overview="running"> Running now</label></fieldset>';
  root.querySelector('.card').appendChild(extra);
  extra.querySelector('#ui-theme').value = prefs.theme();
  extra.querySelector('#ui-density').value = prefs.density();
  extra.querySelector('#ui-text-size').value = prefs.textSize();
  const home = ls.get('navdash.ui.home', 'overview');
  extra.querySelector('#ui-home').value = ['overview', 'listening', 'library', 'system'].includes(home) ? home : 'overview';
  const overviewPrefs = prefs.overview();
  extra.querySelectorAll('[data-overview]').forEach(x => { x.checked = overviewPrefs[x.dataset.overview] !== false; });
  const click = e => {
    if (e.target.id === 'bdup') { root.querySelector('#bdfile').click(); return; }
    const rb = e.target.closest('[data-rf]');
    if (rb) { ls.set('navdash.ui.refract', rb.dataset.rf === '1'); applyPrefs(); root.querySelectorAll('[data-rf]').forEach(b => b.setAttribute('aria-pressed', String(b === rb))); return; }
    const s = e.target.closest('[data-sig]');
    if (s) { ls.set('navdash.ui.signal', s.dataset.sig); applyPrefs(); root.querySelectorAll('[data-sig]').forEach(b => b.setAttribute('aria-pressed', String(b === s))); return; }
    if (e.target.id === 'bdsave') {
      const v = root.querySelector('#bd').value.trim();
      if (v && !/^\/app\/[\w./-]+\.(png|svg|jpg|mp4|webm)(\?v=\d+)?$/i.test(v)) { toast('Use an image, MP4 or WebM path that starts with /app/'); return; }
      ls.set('navdash.ui.backdrop', v); applyPrefs(true); toast(v ? 'Backdrop applied' : 'Backdrop cleared');
    }
    if (e.target.id === 'bdclear') { ls.del('navdash.ui.backdrop'); root.querySelector('#bd').value = ''; applyPrefs(); toast('Backdrop cleared'); }
  };
  // upload from this device: shrunk in the browser to one JPEG, saved on the server as /app/user-backdrop.jpg (POST /api/backdrop), then applied here
  const shrinkJpeg = async file => {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error('could not read that picture')); i.src = url; });
      const k = Math.min(1, 2400 / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement('canvas');
      for (const sc of [1, .75, .55]) {
        c.width = Math.max(1, Math.round(img.naturalWidth * k * sc)); c.height = Math.max(1, Math.round(img.naturalHeight * k * sc));
        const g = c.getContext('2d'); g.fillStyle = 'white'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
        for (const ql of [.85, .72, .6]) { const d = c.toDataURL('image/jpeg', ql); if (d.length <= 2900000) return d; }
      }
      throw new Error('that picture is too big even after shrinking');
    } finally { URL.revokeObjectURL(url); }
  };
  const change = async e => {
    if (e.target.id === 'ui-theme') { ls.set('navdash.ui.theme', e.target.value); applyPrefs(); return; }
    if (e.target.id === 'ui-density') { ls.set('navdash.ui.density', e.target.value); applyPrefs(); return; }
    if (e.target.id === 'ui-text-size') { ls.set('navdash.ui.textSize', e.target.value); applyPrefs(); return; }
    if (e.target.id === 'ui-home') { ls.set('navdash.ui.home', e.target.value); toast('Start page saved'); return; }
    if (e.target.id === 'wallpaper-palette') { ls.set('navdash.ui.wallpaperPalette', e.target.checked); applyPrefs(); return; }
    if (e.target.matches('[data-overview]')) {
      const v = prefs.overview(); v[e.target.dataset.overview] = e.target.checked;
      ls.set('navdash.ui.overview', v); return;
    }
    if (e.target.id !== 'bdfile' || !e.target.files.length) return;
    const f = e.target.files[0]; e.target.value = '';
    const isVideo = /^video\/(mp4|webm)$/.test(f.type);
    if (!f.type.startsWith('image/') && !isVideo) { toast('Choose an image, MP4 or WebM file'); return; }
    if (isVideo && f.size > 24_000_000) { toast('Video wallpapers must be 24 MB or smaller'); return; }
    try {
      toast('Uploading...');
      const d = isVideo ? await new Promise((ok, no) => { const reader = new FileReader(); reader.onload = () => ok(reader.result); reader.onerror = () => no(new Error('could not read that video')); reader.readAsDataURL(f); }) : await shrinkJpeg(f);
      const r = await fetch('/api/backdrop', { method: 'POST', headers: { 'X-Dash': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(isVideo ? { video: d } : { image: d }), cache: 'no-store' });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
      ls.set('navdash.ui.backdrop', j.url); root.querySelector('#bd').value = j.url; applyPrefs(true); toast('Backdrop uploaded and applied');
    } catch (err) { toast('Upload failed: ' + (err.message || err)); }
  };
  const onGlass = e => {
    const config = {
      glass: ['navdash.ui.glass', 100, '#glassv'],
      'glass-lens': ['navdash.ui.glassLens', 64, '#glass-lens-v'],
      'glass-reflection': ['navdash.ui.glassReflection', 100, '#glass-reflection-v'],
    }[e.target.id];
    if (!config) return;
    const v = Math.max(0, Math.min(config[1], Number(e.target.value) || 0));
    ls.set(config[0], v); applyPrefs();
    const o = root.querySelector(config[2]); if (o) o.textContent = String(v);
  };
  root.addEventListener('change', change);
  root.addEventListener('click', click);
  root.addEventListener('input', onGlass);
  return () => { root.removeEventListener('click', click); root.removeEventListener('change', change); root.removeEventListener('input', onGlass); };
}

export function mount(root, ctx) {
  const t = ctx.tab || 'menu';
  if (t === 'menu') return settingsMenu(root);         // 24 Dec 2026: the 15 rows, and a row's settings (pages/settingsmenu.js, roadmap 78c)
  if (t === 'covers') return coverSettings(root);       // 2 Dec 2026: Settings > Covers (pages/coversettings.js)
  if (t === 'worker') return workerSettings(root);      // 7 Dec 2026: Settings > Worker (pages/workersettings.js)
  if (t === 'connect') return exposureSettings(root);  // 10 Dec 2026: Settings > Connections (pages/exposuresettings.js)
  if (t === 'lyrics') return lyricsSettings(root);      // 9 Dec 2026: Settings > Lyrics (pages/lyricssettings.js, roadmap 16)
  if (t === 'alerts') return alertSettings(root);       // 14 Dec 2026: Settings > Alerts (pages/alertsettings.js, roadmap 39)
  if (t === 'setup') return setupGuide(root);          // 15 Dec 2026: Settings > Get started (pages/setupguide.js, roadmap 44c)
  if (t === 'updates') return updateSettings(root);    // 14 Dec 2026: Settings > Updates (pages/updatesettings.js, roadmap 29)
  if (t === 'startup') return startupSettings(root);   // 20 Dec 2026: Settings > Startup (pages/startupsettings.js, roadmap 64)
  if (t === 'library') return librarySettings(root);     // 24 Dec 2026 (roadmap 78h): Navidrome's scan and libraries
  if (t === 'navidrome') return navidromeSettings(root);     // 24 Dec 2026 (roadmap 78g): the plugin, links into Navidrome and its server settings
  if (t === 'server') {
    let dispose = null, gone = false;
    import('./serverconfig.js').then(m => { if (!gone) dispose = m.mount(root, ctx); });
    return () => { gone = true; if (dispose) dispose(); };
  }
  if (t === 'people' || t === 'security') {   // 24 Dec 2026 (roadmap 78d): what Listeners > Requests and Access held for everyone
    let dispose = null, gone = false;
    (t === 'people' ? import('./peoplesettings.js') : import('./securitysettings.js')).then(m => { if (!gone) dispose = m.mount(root, ctx); });
    return () => { gone = true; if (dispose) dispose(); };
  }
  if (t === 'sources' || t === 'mixes') {   // 24 Dec 2026 (roadmap 78e and 78f): what only config.json had
    let dispose = null, gone = false;
    (t === 'sources' ? import('./sourcesettings.js') : import('./mixsettings.js')).then(m => { if (!gone) dispose = m.mount(root, ctx); });
    return () => { gone = true; if (dispose) dispose(); };
  }
  if (t === 'listeningtest') {              // 25 Dec 2026: the blind listening test (pages/listeningtest.js, roadmap 79b)
    let dispose = null, gone = false;
    import('./listeningtest.js').then(m => { if (!gone) dispose = m.mount(root, ctx); });
    return () => { gone = true; if (dispose) dispose(); };
  }
  if (t === 'storage') {                    // 14 Dec 2026: Settings > Storage and backups (pages/storagesettings.js, roadmap 41c)
    let dispose = null, gone = false;
    import('./storagesettings.js').then(m => { if (!gone) dispose = m.mount(root, ctx); });
    return () => { gone = true; if (dispose) dispose(); };
  }
  if (t === 'models') {                     // 14 Dec 2026: Settings > AI models, the light preset (pages/modelsettings.js, roadmap 38)
    let dispose = null, gone = false;
    import('./modelsettings.js').then(m => { if (!gone) dispose = m.mount(root, ctx); });
    return () => { gone = true; if (dispose) dispose(); };
  }
  if (t === 'schedule') {                   // 14 Dec 2026: Settings > Schedule, the job times (pages/schedulesettings.js, roadmap 41a)
    // 22 Dec 2026 (roadmap 41f): Automations, the "when this happens, do that" rules, on a card under them (pages/automations.js)
    const times = document.createElement('div'), rules = document.createElement('div');
    root.replaceChildren(times, rules);
    const off = [];
    let gone = false;
    import('./schedulesettings.js').then(m => { if (!gone) off.push(m.mount(times, ctx)); });
    import('./automations.js').then(m => { if (!gone) off.push(m.mount(rules, ctx)); });
    return () => { gone = true; off.forEach(f => f && f()); };
  }
  if (t === 'keys') {                       // 2 Dec 2026: Services and keys (pages/keys.js, loaded only when opened)
    let dispose = null, gone = false;
    import('./keys.js').then(m => { if (!gone) dispose = m.mount(root, ctx); });
    return () => { gone = true; if (dispose) dispose(); };
  }
  return (t === 'access' ? access : t === 'config' ? config : modules)(root);
}
