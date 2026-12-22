// exposuresettings.js - Settings > Connections (#/settings/connect), 10 Dec 2026. Data and actions: panels\exposure.py;
// settings: sonomill/settings/exposure.py (config.json listener_web, admin_web, fast_path); guide: docs/EXPOSURE.md.
// How people reach this server: pick a route (this computer, LAN, Tailscale, Funnel, your own domain), read its steps,
// fill in the settings it needs, then edit every connection option: addresses, the Admin tab's reach, sign-in safety and the
// fast song path. Values an environment variable sets (Docker: .env) show as locked. Shared pieces as Settings > Lyrics.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, seg, wireSeg, waiting, tickWaits, unavailable } from '../ui/sections.js';

const URL_ACT = a => '/api/action/exposure/' + a;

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
      'Set who can open the Admin tab to <b>Tailscale only</b>, so the public link never opens it.',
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
const ACCESS = [['any', 'Wherever the page opens'], ['tailnet', 'Tailscale only'], ['local', 'This computer only']];
const ACCESS_SUB = {
  any: 'Navidrome admins can open the Admin tab from any address that reaches the listener page.',
  tailnet: 'Only through Tailscale. Visitors on a public link (Funnel or your domain) are refused, even with the right password.',
  local: 'Only on this computer. Use this when nobody needs to manage the server remotely.',
};
const LISTS = ['listener_web.trusted_proxies', 'listener_web.blocked_logins', 'admin_web.allow_ranges'];

async function act(action, body, title, label) {
  try { return await post(URL_ACT(action), body); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      if (!(await confirmDialog({ title, message: e.data.needs_confirm, confirmLabel: label }))) return null;
      return post(URL_ACT(action), Object.assign({}, body, { confirmed: true }));
    }
    throw e;
  }
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const field = (d, k) => d.fields.find(f => f.key === k);
const fid = k => 'cx-' + k.replace(/[._]/g, '-');

function lockNote(d, k) {
  return d.locked[k] ? `<small class="cx-lock">Set by <code>${esc(d.locked[k])}</code>${d.docker ? ' in .env' : ' in the environment'}. Change it there.</small>` : '';
}

function textRow(d, draft, k, opts = {}) {
  const f = field(d, k), v = draft[k], lock = !!d.locked[k];
  const val = Array.isArray(v) ? v.join(', ') : (v == null ? '' : String(v));
  return `<label class="cx-field" for="${fid(k)}"><span><b>${esc(f.label)}</b>${f.restart ? ' <span class="cx-tag">after a restart</span>' : ''}</span>
    <input class="inp plain" id="${fid(k)}" data-k="${esc(k)}" ${opts.num ? `type="number" inputmode="numeric" min="${f.min}" max="${f.max}" step="1"` : 'type="text"'}
      value="${esc(val)}" ${opts.ph ? `placeholder="${esc(opts.ph)}"` : ''} spellcheck="false" autocapitalize="off" autocomplete="off" ${lock ? 'disabled' : ''}
      ${f.help ? `aria-describedby="${fid(k)}-h"` : ''}>
    ${f.help ? `<small id="${fid(k)}-h">${esc(f.help)}</small>` : ''}${lockNote(d, k)}</label>`;
}

function checkRow(d, draft, k, sub) {
  const f = field(d, k), lock = !!d.locked[k];
  return `<label class="cs-check"><input type="checkbox" id="${fid(k)}" data-k="${esc(k)}" ${draft[k] ? 'checked' : ''} ${lock ? 'disabled' : ''}>
    <span><b>${esc(f.label)}</b><small>${esc(sub || f.help)}</small>${lockNote(d, k)}</span></label>`;
}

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
  const acc = draft['admin_web.access'];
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
    <div class="cs-block"><h4>Admin tab</h4>
      <div class="switchrow"><div><b>${esc(field(d, 'admin_web.access').label)}</b><div class="muted">${esc(ACCESS_SUB[acc] || '')}</div>${lockNote(d, 'admin_web.access')}</div>
        ${d.locked['admin_web.access'] ? '' : seg('Who can open the Admin tab', ACCESS, acc, 'acc')}</div>
      ${textRow(d, draft, 'admin_web.allow_ranges', { ph: 'e.g. 192.168.1.0/24' })}
      <p class="sx-foot">The dashboard itself (port ${Number(d.dash_port) || 4540}) is never published. Admins always reach it through this Admin tab.</p>
    </div>
    <div class="cs-block"><h4>Sign-in safety</h4>
      <div class="cx-grid">
        ${textRow(d, draft, 'listener_web.trusted_proxies', {})}
        ${textRow(d, draft, 'listener_web.session_hours', { num: true })}
        ${textRow(d, draft, 'listener_web.login_fails_per_10min', { num: true })}
      </div>
      <p class="sx-foot">Logins that may never sign in here are on <a href="#/listeners/access">Listeners, Access</a>.</p>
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
        <p class="sx-foot">The outside port the router or carrier gives you, and the live checks, are in <a href="#/listeners/access">Listeners, Access</a>. Not behind CGNAT? Your own domain is simpler: every song already goes direct.</p>
      </div>
    </div>
    <div class="cs-actions"><button type="button" class="btn pri" id="cx-save" ${changed ? '' : 'disabled'}>Save</button>
      <button type="button" class="btn" id="cx-reset" ${changed ? '' : 'disabled'}>Undo changes</button></div>`;
}

export function mount(root) {
  root.innerHTML = `<div class="cs cx sys-grid">
    ${section({ id: 'cx-route', ic: 'network', title: 'How people reach this server', sub: 'pick a route, then follow its steps', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'cx-set', ic: 'sliders', title: 'Connection settings', sub: 'used within a minute unless marked', cls: 'full', body: waiting('Loading') })}
  </div>`;
  tickWaits(root);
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
      const a = b.querySelector('[aria-label="Who can open the Admin tab"]');
      if (a) wireSeg(a, 'acc', v => { draft['admin_web.access'] = v; drawForm(); });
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

  const change = e => {
    if (!draft) return;
    const t = e.target;
    if (t.name === 'cx-route') { draft['listener_web.setup'] = t.value; drawRoute(); drawForm(); return; }
    const k = t.dataset.k; if (!k) return;
    const f = field(d, k);
    if (t.type === 'checkbox') draft[k] = t.checked;
    else if (f.kind === 'int') { const v = parseInt(t.value, 10); draft[k] = Number.isNaN(v) ? t.value : v; }
    else if (LISTS.includes(k)) draft[k] = t.value.split(',').map(s => s.trim()).filter(Boolean);
    else draft[k] = t.value.trim();
    drawForm();
    if (k === 'listener_web.public_url') drawRoute();
  };
  const say = (msg, ok) => { const o = root.querySelector('#cx-out'); if (o) { o.textContent = msg; o.classList.toggle('bad', ok === false); } };
  const click = async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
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
        const changes = {};
        for (const k of Object.keys(draft)) if (!same(draft[k], d.settings[k])) changes[k] = draft[k];
        const r = await act('save', { changes }, 'Save the connection settings?', 'Save');
        if (r) { toast(r.message || 'Saved'); draft = null; await load(); } else b.disabled = false;
      }
    } catch (err) {
      const msg = (err.data && err.data.error) || err.message || 'That did not work';
      if (b.id === 'cx-ip' || b.id === 'cx-url') say(msg, false); else toast(msg);
      b.disabled = false;
    }
  };
  root.addEventListener('change', change);
  root.addEventListener('click', click);
  load();
  return () => { gone = true; root.removeEventListener('change', change); root.removeEventListener('click', click); };
}
