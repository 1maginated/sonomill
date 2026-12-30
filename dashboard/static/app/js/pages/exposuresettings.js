// exposuresettings.js - Settings > Connections (#/settings/connect), 10 Dec 2026. Data and actions: panels\exposure.py;
// settings: sonomill/settings/exposure.py (config.json listener_web, admin_web, fast_path); guide: docs/EXPOSURE.md.
// How people reach this server: pick a route (this computer, LAN, Tailscale, Funnel, your own domain), read its steps,
// fill in the settings it needs, then edit the addresses and the fast song path, whose outside port and live check are here too
// (panels\listeners.py). Who can open the Admin tab and the sign-in rules are in Settings > Sign-in and security
// (pages/securitysettings.js) since 24 Dec 2026 (roadmap 78d). Values an environment variable sets (Docker: .env) show as locked.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { isTyped, settle } from '../ui/typing.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, subOf, waiting, tickWaits, unavailable, checkRow as statusRow } from '../ui/sections.js';
import { URL_ACT, same, field, textRow, checkRow, changesOf, readInto } from './exposureform.js';
import { PID, ask, runIn } from './listenershared.js';

// The routes, in the order a new installer should consider them. cgnat: does it work when the carrier shares one address?
const ROUTES = [
  { id: 'local', name: 'Only this computer', who: 'Nobody else. The starting point of every install.', cgnat: true, https: false },
  { id: 'lan', name: 'Home network', who: 'Phones and computers on your Wi-Fi. Plain HTTP, so keep it at home.', cgnat: true, https: false },
  { id: 'tailscale', name: 'Tailscale', who: 'Your own devices and people you invite to your tailnet, from anywhere.', cgnat: true, https: true },
  { id: 'funnel', name: 'Tailscale Funnel', who: 'Anyone with the link. No router changes.', cgnat: true, https: true },
  { id: 'domain', name: 'Your own domain', who: 'Anyone with the link, straight to this server. Needs ports 80 and 443 forwarded.', cgnat: false, https: true },
];

// What each route needs, as steps in order, and the settings it suggests (applied to the form, saved only with Save).
function steps(r, d) {
  const docker = d.docker;
  const page = Number(d.settings['listener_web.port']) || 4541, dash = Number(d.dash_port) || 4540;   // both can be changed
  const bind = docker ? 'SONO_BIND_IP in .env' : 'Listen on (below)';
  return {
    local: [
      `Keep ${esc(bind)} at <code>127.0.0.1</code>.`,
      `Open <code>http://127.0.0.1:${page}/sonomill/</code> on this computer. Pick another route when you want to share it.`,
    ],
    lan: [
      `Set ${esc(bind)} to <code>0.0.0.0</code>, or to this computer's LAN address.`,
      'Give this computer a fixed address in your router (a DHCP reservation), so the links keep working.',
      'Allow the ports through the firewall for private networks only. Do not forward them on the router.',
      `Set the public address to <code>http://&lt;LAN address&gt;:${page}/sonomill/</code>. Music apps use port 4533.`,
    ],
    tailscale: [
      'Install Tailscale on this computer and on each phone, and sign in to the same tailnet.',
      `On this computer run <code>tailscale serve --bg 4533</code> and <code>tailscale serve --bg --set-path /sonomill ${page}</code>.`,
      'Set the public address to <code>https://&lt;this-pc&gt;.&lt;tailnet&gt;.ts.net/sonomill/</code>. Music apps use the same name without the path.',
    ],
    funnel: [
      'Install Tailscale on this computer and allow Funnel for it in the tailnet policy.',
      `Run <code>tailscale funnel --bg 4533</code> and <code>tailscale funnel --bg --set-path /sonomill ${page}</code>.`,
      'Set the public address to the <code>.ts.net</code> link plus <code>/sonomill/</code>.',
      'Set <a href="#/settings/security">who can open the Admin tab</a> to <b>Tailscale only</b>, so the public link never opens it.',
    ],
    domain: [
      'Press <b>Check my connection</b>. If you are behind CGNAT, port forwarding cannot reach you: use Funnel instead.',
      'Point a domain (or a free dynamic DNS name) at your internet address.',
      `Forward TCP 443 and 80 on the router to this computer. Never forward 4533, ${page}, 8766 or ${dash}.`,
      'Run Caddy or nginx on this computer in front of Sonomill (examples in docs/EXPOSURE.md). Keep the listen address at <code>127.0.0.1</code>.',
      'Set the public address to <code>https://&lt;your domain&gt;/sonomill/</code>, then press <b>Test public address</b>.',
    ],
  }[r] || [];
}
const SUGGEST = {
  local: { 'listener_web.host': '127.0.0.1', 'admin_web.access': 'any' },
  lan: { 'listener_web.host': '0.0.0.0', 'admin_web.access': 'any' },
  tailscale: { 'listener_web.host': '127.0.0.1', 'admin_web.access': 'any' },
  funnel: { 'listener_web.host': '127.0.0.1', 'admin_web.access': 'tailnet' },
  domain: { 'listener_web.host': '127.0.0.1' },
};
function routeHtml(d, draft) {
  const cur = draft['listener_web.setup'];
  const lock = !!d.locked['listener_web.setup'];
  const list = ROUTES.map(r => `<label class="cx-route${r.id === cur ? ' on' : ''}">
      <input type="radio" name="cx-route" value="${r.id}" ${r.id === cur ? 'checked' : ''} ${lock ? 'disabled' : ''}>
      <span class="cx-rt"><b>${esc(r.name)}</b><span class="muted">${esc(r.who)}</span></span>
      <span class="cx-facts"><span>${r.https ? 'HTTPS' : 'No HTTPS'}</span><span>${r.cgnat ? 'Works behind CGNAT' : 'Not behind CGNAT'}</span></span>
    </label>`).join('');
  const st = cur ? steps(cur, d) : [];
  const sugg = SUGGEST[cur] || {};
  const pending = Object.keys(sugg).filter(k => !d.locked[k] && !same(draft[k], sugg[k]));
  return `<fieldset class="cx-routes"><legend class="sr-only">How people reach this server</legend>${list}</fieldset>
    <div class="cx-checks">
      <button type="button" class="btn" id="cx-ip">Check my connection</button>
      <button type="button" class="btn" id="cx-url" ${draft['listener_web.public_url'] ? '' : 'disabled'}>Test public address</button>
      <p class="cx-out muted" id="cx-out" role="status" aria-live="polite"></p>
    </div>
    ${cur ? `<div class="cx-steps"><h4>${esc(ROUTES.find(r => r.id === cur).name)}: what to do</h4>
      <ol>${st.map(s => `<li>${s}</li>`).join('')}</ol>
      ${pending.length ? `<p class="cx-sugg"><button type="button" class="btn" id="cx-apply">Fill in the suggested settings</button>
        <span class="muted">${pending.map(k => `${esc(field(d, k).label)}: ${esc(sugg[k])}`).join('; ')}. Saved only when you press Save.</span></p>` : ''}
      </div>`
    : '<p class="calm"><span>Pick a route to see its steps. Not sure? Press <b>Check my connection</b> first: behind CGNAT, Tailscale is the way.</span></p>'}`;
}

function fastLine(f) {
  if (!f.enabled) return 'Switched off. Songs always go through the listener address.';
  if (!f.windows) return 'Not available here: it needs Windows with the Caddy service. With your own domain, songs already go direct.';
  if (!f.set_up) return f.caddy_found ? 'Not set up: no host name yet.' : 'Not set up on this computer (no Caddyfile in the Caddy folder).';
  return `Set up for ${f.host}, outside port ${f.port}. Songs ${f.redirect_on ? 'go the fast way now' : 'go through the listener address until the next check passes'}.`;
}

function formHtml(d, draft) {
  const changed = !same(draft, d.settings);
  const fastOn = draft['fast_path.enabled'];
  return `
    <div class="cs-block"><h4>Addresses</h4>
      <div class="cx-grid">
        ${textRow(d, draft, 'listener_web.public_url', { ph: 'e.g. https://music.example.com/sonomill/' })}
        ${textRow(d, draft, 'listener_web.base_path', { ph: '/sonomill' })}
        ${d.docker ? '' : textRow(d, draft, 'listener_web.host', { ph: '127.0.0.1' })}
        ${d.docker ? '' : textRow(d, draft, 'listener_web.port', { num: true })}
      </div>
      ${d.docker ? '<p class="sx-foot">Docker install: the listen address and ports are <code>SONO_BIND_IP</code>, <code>SONO_PAGE_PORT</code> and <code>SONO_ND_PORT</code> in <code>.env</code>; run <code>docker compose up -d</code> after changing them.</p>' : ''}
    </div>
    <div class="cs-block"><h4>Player</h4>
      ${checkRow(d, draft, 'listener_web.player')}
    </div>
    <div class="cs-block"><h4>Fast song path</h4>
      <p class="muted cx-fast">${esc(fastLine(d.fast))}</p>
      ${checkRow(d, draft, 'fast_path.enabled', fastOn
        ? 'On: when Funnel is the listener address and a forwarded port reaches this computer, songs skip Funnel and stream direct.'
        : 'Off: songs always go through the listener address. Nothing else changes for listeners.')}
      <div class="ly-sub" ${fastOn ? '' : 'hidden'}>
        <div class="cx-grid">
          ${textRow(d, draft, 'fast_path.host', { ph: 'e.g. myname.duckdns.org' })}
          ${textRow(d, draft, 'fast_path.caddy_dir', { ph: 'C:\\caddy (default)' })}
          ${textRow(d, draft, 'fast_path.local_port', { num: true })}
        </div>
        ${checkRow(d, draft, 'listener_web.direct_page')}
        <p class="sx-foot">The outside port the router or carrier gives you, and the live check, are on the card below. Not behind CGNAT? Your own domain is simpler: every song already goes direct.</p>
      </div>
    </div>
    <div class="cs-actions"><button type="button" class="btn pri" id="cx-save" ${changed ? '' : 'disabled'}>Save</button>
      <button type="button" class="btn" id="cx-reset" ${changed ? '' : 'disabled'}>Undo changes</button></div>
    <p class="sx-foot">Who can open the Admin tab, and how people sign in, is in <a href="#/settings/security">Sign-in and security</a>.</p>`;
}

// the fast song path's live state and its outside port. The ISP moves the port now and then; the owner types the router's new
// External Port here instead of editing C:\caddy\public-port.txt (panels\listeners.py set_port).
export function fastPath(d) {
  const f = d.direct;
  if (!f) return '';
  const now = f.port == null ? { l: 'info', t: `Could not read the fast path state (${f.error || '?'}); the port can still be saved below.` }
    : !f.service ? { l: 'bad', t: 'Caddy service stopped: the Funnel address is down for listeners too. Start it on the server (Start-Service Caddy, admin).' }
    : !f.https_ok ? { l: 'warn', t: `Outside port ${f.port} does not answer from outside (${f.error || '?'}). The ISP has probably moved it: enter the new one below. Songs play through Funnel (slower) meanwhile.` }
    : f.redirect && f.to_port === f.port ? { l: 'ok', t: `Songs go direct on outside port ${f.port}.` }
    : { l: 'info', t: `Port ${f.port} answers; the redirect turns on at the next sync.` };
  const sync = f.sync_age_min == null ? 'no sync reported yet' : `last sync ${f.sync_age_min < 1 ? 'under a minute' : Math.round(f.sync_age_min) + ' min'} ago`;
  const steps = `<ol class="lx-steps lx-gap"><li>Open your router's port mapping page (its name differs per router, for example <b>Forward Rules &gt; PCP Configuration</b>), and read the outside or <b>External Port</b> on the row for this PC's LAN address and internal port ${esc(String(f.local_port || 8443))}.</li>
    <li>Type it below and press <b>Save port</b>. It is checked from outside and songs switch to it at once; nothing to restart.</li>
    <li>Listeners change nothing: they only ever use the Funnel address.</li></ol>`;
  return section({ id: 'fast', ic: 'zap', title: 'Fast song path', sub: `outside port ${f.port}; ${sync}`, cls: 'full',
    body: `<div class="cks">${statusRow({ id: 'fastnow', name: 'Now', level: now.l, text: now.t })}</div>${steps}
      <div class="lx-form lx-gap"><label class="lx-num"><span><b>Outside port</b><small>External Port from the router's PCP row (1024 to 65535).</small></span>
      <input class="inp plain" id="lx-port" type="text" inputmode="numeric" pattern="[0-9]*" maxlength="5" autocomplete="off" value="${esc(String(f.port || ''))}" aria-label="Outside port"></label></div>
      <div class="lx-btns"><button type="button" class="btn pri" data-do="setport">Save port</button></div><div class="lx-res" aria-live="polite"></div>` });
}

export function mount(root) {
  root.innerHTML = `<div class="cs cx lx sys-grid">
    ${section({ id: 'cx-route', ic: 'network', title: 'How people reach this server', sub: 'pick a route, then follow its steps', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'cx-set', ic: 'sliders', title: 'Connection settings', sub: 'used within a minute unless marked', cls: 'full', body: waiting('Loading') })}
  </div>`;
  const stopW = tickWaits(root);
  let d = null, draft = null, gone = false;

  const keepFocus = (b, draw) => {
    const keep = document.activeElement && b.contains(document.activeElement) ? document.activeElement.id : '';
    const out = b.querySelector('#cx-out'); const said = out ? out.textContent : '';
    draw();
    const o2 = b.querySelector('#cx-out'); if (o2 && said) o2.textContent = said;
    if (keep) { const el = b.querySelector('#' + keep); if (el) el.focus(); }
  };
  const drawRoute = () => { const b = bodyOf(root, 'cx-route'); keepFocus(b, () => { b.innerHTML = routeHtml(d, draft); }); };
  const drawForm = () => {
    const b = bodyOf(root, 'cx-set');
    keepFocus(b, () => {
      b.innerHTML = formHtml(d, draft);
    });
  };
  const drawAll = () => {
    const r = ROUTES.find(x => x.id === d.settings['listener_web.setup']);
    subOf(root, 'cx-route').textContent = r ? `${r.name}${d.settings['listener_web.public_url'] ? ', ' + d.settings['listener_web.public_url'] : ''}` : 'not chosen yet';
    drawRoute(); drawForm();
  };
  const load = async () => {
    try {
      const res = await getJSON('/api/panel/exposure?fresh=1');
      if (gone) return;
      d = res.data;
      if (!d) throw new Error(res.summary || 'no data');
      if (!draft || same(draft, d.settings)) draft = JSON.parse(JSON.stringify(d.settings));
      drawAll();
    } catch (e) {
      bodyOf(root, 'cx-route').innerHTML = unavailable('the connection settings (' + (e.message || e) + ')');
      bodyOf(root, 'cx-set').innerHTML = '';
    }
  };

  // the card is only drawn where a fast song path exists; the page works without it
  const loadFast = () => getJSON('/api/panel/' + PID).then(r => {
    if (gone || !r || !r.data) return;
    const old = root.querySelector('#sx-fast'), said = old && old.querySelector('.lx-res');
    if (old) old.remove();
    root.firstElementChild.insertAdjacentHTML('beforeend', fastPath(r.data));
    const now = root.querySelector('#sx-fast .lx-res');
    if (said && now) now.replaceWith(said);     // what saving the port just said
  }).catch(() => {});

  const change = e => {
    if (!draft) return;
    const t = e.target;
    if (t.name === 'cx-route') { if (e.type === 'input') return; draft['listener_web.setup'] = t.value; drawRoute(); drawForm(); return; }
    const k = t.dataset.k; if (!k) return;
    if (!isTyped(t) && e.type === 'input') return;
    readInto(d, draft, t);
    if (!isTyped(t)) { drawForm(); return; }
    settle(bodyOf(root, 'cx-set'), t, formHtml(d, draft), e.type === 'change');
    const test = root.querySelector('#cx-url');
    if (test) test.disabled = !draft['listener_web.public_url'];
  };
  const say = (msg, ok) => { const o = root.querySelector('#cx-out'); if (o) { o.textContent = msg; o.classList.toggle('bad', ok === false); } };
  const click = async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    if (b.dataset.do === 'setport') {
      const inp = root.querySelector('#lx-port');
      if (await runIn(b, 'set_port', { port: (inp && inp.value || '').trim() })) { await loadFast(); const again = root.querySelector('[data-do="setport"]'); if (again) again.focus(); }
      return;
    }
    try {
      if (b.id === 'cx-reset') { draft = JSON.parse(JSON.stringify(d.settings)); drawRoute(); drawForm(); }
      else if (b.id === 'cx-apply') {
        const s = SUGGEST[draft['listener_web.setup']] || {};
        for (const k of Object.keys(s)) if (!d.locked[k]) draft[k] = s[k];
        drawRoute(); drawForm();
        toast('Suggested settings filled in. Press Save to keep them.');
      } else if (b.id === 'cx-ip' || b.id === 'cx-url') {
        b.disabled = true; say(b.id === 'cx-ip' ? 'Asking for this server’s internet address…' : 'Opening the public address from this server…');
        const r = await post(URL_ACT(b.id === 'cx-ip' ? 'check_ip' : 'test_url'), {});
        say(r.message || '', r.ok); b.disabled = false;
      } else if (b.id === 'cx-save') {
        b.disabled = true;
        const r = await ask(URL_ACT('save'), { changes: changesOf(d, draft) }, 'Save the connection settings?', 'Save');
        if (r) { toast(r.message || 'Saved'); draft = null; await load(); } else b.disabled = false;
      }
    } catch (err) {
      const msg = (err.data && err.data.error) || err.message || 'That did not work';
      if (b.id === 'cx-ip' || b.id === 'cx-url') say(msg, false); else toast(msg);
      b.disabled = false;
    }
  };
  root.addEventListener('input', change);
  root.addEventListener('change', change);
  root.addEventListener('click', click);
  load(); loadFast();
  return () => { gone = true; stopW(); root.removeEventListener('input', change); root.removeEventListener('change', change); root.removeEventListener('click', click); };
}
