// camera.js - Security camera widget (Phase 8c, plan C50-C58). Same behaviour as the classic page's mountCamera.
// Mounted once by blocks/hydrate.js into <div data-widget="camera">. It owns its DOM and timers and removes itself when its element is gone.
// The camera API needs no token: the gate is "this PC or Tailscale" plus the X-Dash header (owner's choice, 26 Oct). The camera stays OFF unless it is armed
// or the live preview is switched on: nothing here requests a picture otherwise.
import { esc } from '../util.js';
import { confirmDialog } from '../ui/confirm.js';
import { toast } from '../ui/toast.js';

const HDR = { 'X-Dash': '1' };

async function camJSON(path, body) {
  const o = { headers: Object.assign({}, HDR), cache: 'no-store' };
  if (body !== undefined) { o.method = 'POST'; o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(body); }
  const r = await fetch(path, o);
  let d = null;
  try { d = await r.json(); } catch (e) { /* non-JSON body */ }
  if (!r.ok) { const e = new Error((d && d.error) || ('HTTP ' + r.status)); e.status = r.status; throw e; }
  return d;
}

// pictures and clips come back as bytes: returns an object URL the caller must revoke
async function camBlob(path) {
  const r = await fetch(path, { headers: HDR, cache: 'no-store' });
  if (!r.ok) {
    let m = '';
    try { m = (await r.json()).error; } catch (e) { /* no message */ }
    const e = new Error(m || ('HTTP ' + r.status)); e.status = r.status; throw e;
  }
  return URL.createObjectURL(await r.blob());
}

const PHASE = {
  off: () => 'Camera is OFF (light off). Nothing is watching.',
  preview: () => 'Live preview only. Not watching for movement.',
  grace: s => `Armed. Leave the room: watching starts in ${s.grace_left} s.`,
  watching: s => `Armed and watching (motion in picture now ${s.motion_pct}%, ${s.fps} pictures/s).`,
  recording: () => 'MOVEMENT: recording a clip.',
  error: s => 'ARMED BUT NO PICTURE: ' + (s.error || 'unknown'),
};

export function mountCamera(el) {
  el.className = 'camw';
  el.innerHTML = `
<div class="cam-row"><button type="button" class="btn cam-arm" data-camarm disabled aria-pressed="false">Camera</button><span class="cam-dim" data-camstat>Loading...</span></div>
<div class="cam-row"><button type="button" class="btn" data-campv aria-pressed="false">Show live preview</button><button type="button" class="btn" data-camtest>Send test alert to phone</button><span class="cam-dim" data-cammsg role="status"></span></div>
<div data-camwrap hidden><img class="cam-live" data-camimg alt="Live camera picture"></div>
<div class="cam-dim" data-camnote></div>
<div data-camvid></div>
<div data-camev></div>`;

  const q = s => el.querySelector(s);
  const msg = t => { q('[data-cammsg]').textContent = t || ''; };
  const C = { pv: false, armed: false, timer: 0, poll: 0, n: 0, thumbs: {}, clip: '', dead: false };

  function draw(s) {
    C.armed = !!s.armed;
    const b = q('[data-camarm]');
    b.disabled = false;
    b.classList.toggle('pri', C.armed);
    b.setAttribute('aria-pressed', String(C.armed));
    b.textContent = C.armed ? 'ARMED (not present). Click when you are back to switch it off' : 'I am here. Click to ARM: I am NOT present';
    const ph = (PHASE[s.phase] || (() => String(s.phase || '')))(s);
    q('[data-camstat]').textContent = ph + (s.changed ? '  (switched ' + String(s.changed).replace('T', ' ') + (s.by ? ' from ' + s.by : '') + ')' : '');
    q('[data-camnote]').textContent = `Phone alerts: install the ntfy app and subscribe to topic ${s.ntfy_topic} on ${s.ntfy_server}. Text only, no picture leaves this PC. Clips are kept ${s.retention_days} days, next alert at least ${s.cooldown_sec} s after the last.`;
  }

  async function status() {
    if (document.hidden) return;
    try { draw(await camJSON('/api/camera/status')); if (!C.pv) msg(''); }
    catch (e) { msg(e.message); }
  }

  async function events() {
    if (document.hidden) return;
    try {
      const ev = await camJSON('/api/camera/events');
      const box = q('[data-camev]');
      box.innerHTML = ev.length
        ? ev.map(e => `<div class="cam-ev"><img data-th="${esc(e.id)}" alt=""><div><b>${esc(String(e.time || '').replace('T', ' '))}</b> <span class="cam-dim">${esc(e.peak_pct)}% changed, ${esc(e.seconds)} s${e.codec === 'mp4v' ? ', plain codec' : ''}</span><br>${e.clip ? `<button type="button" class="btn sm" data-play="${esc(e.id)}">Play clip</button>` : '<span class="cam-dim">no clip</span>'}</div></div>`).join('')
        : '<div class="cam-dim">No movement events yet.</div>';
      const keep = new Set(ev.map(e => e.id));
      Object.keys(C.thumbs).forEach(k => { if (!keep.has(k)) { URL.revokeObjectURL(C.thumbs[k]); delete C.thumbs[k]; } });
      for (const e of ev.slice(0, 8)) {
        if (C.dead) return;
        const img = Array.from(box.querySelectorAll('[data-th]')).find(x => x.dataset.th === e.id);
        if (!img) continue;
        if (C.thumbs[e.id]) { img.src = C.thumbs[e.id]; continue; }
        try { C.thumbs[e.id] = await camBlob('/api/camera/thumb?id=' + encodeURIComponent(e.id)); img.src = C.thumbs[e.id]; } catch (x) { /* a missing thumbnail is fine */ }
      }
    } catch (e) { /* the status line already shows connection problems */ }
  }

  function freePreview() {
    const img = q('[data-camimg]');
    if (img.src && img.src.startsWith('blob:')) URL.revokeObjectURL(img.src);
    img.removeAttribute('src');
  }

  function setPv(on) {
    C.pv = on;
    q('[data-camwrap]').hidden = !on;
    const b = q('[data-campv]');
    b.textContent = on ? 'Hide live preview' : 'Show live preview';
    b.setAttribute('aria-pressed', String(on));
    clearTimeout(C.timer);
    if (!on) { freePreview(); return; }
    pvLoop();
  }

  // the preview asks for one still per second, only while it is switched on, the tab is visible and this widget is on the page
  async function pvLoop() {
    if (!C.pv || C.dead) return;
    if (!el.isConnected) { cleanup(); return; }
    if (!document.hidden) {
      try {
        const u = await camBlob('/api/camera/snapshot');
        const img = q('[data-camimg]'), old = img.src;
        if (!C.pv || C.dead) { URL.revokeObjectURL(u); return; }
        img.src = u;
        if (old && old.startsWith('blob:')) URL.revokeObjectURL(old);
        msg('');
      } catch (e) { msg(e.message); }
    }
    if (C.pv && !C.dead) C.timer = setTimeout(pvLoop, 1000);
  }

  // arm / disarm: explicit intent (the server also takes {armed:true|false}); switching OFF asks one question first (plan Q9)
  q('[data-camarm]').onclick = async () => {
    const b = q('[data-camarm]');
    const target = !C.armed;
    if (!target && !await confirmDialog({ title: 'Switch the camera off?', message: 'Disarm the camera? It will stop watching the room.', confirmLabel: 'Disarm', danger: true })) return;
    b.disabled = true;
    try {
      const s = await camJSON('/api/camera/arm', { armed: target });
      draw(s);
      toast(s.armed ? 'Camera ARMED: leave the room' : 'Camera switched off');
    } catch (e) { msg(e.message); toast(e.message || 'Could not change the camera'); }
    b.disabled = false;
  };

  q('[data-campv]').onclick = () => setPv(!C.pv);

  q('[data-camtest]').onclick = async () => {
    msg('Sending...');
    try {
      const r = await camJSON('/api/camera/test', {});
      msg(r.sent ? 'Test alert sent. Check your phone.' : 'Could not send: ' + (r.error || 'unknown'));
    } catch (e) { msg(e.message); }
  };

  el.addEventListener('click', async ev => {
    const b = ev.target.closest('[data-play]');
    if (!b) return;
    b.disabled = true;
    try {
      const u = await camBlob('/api/camera/clip?id=' + encodeURIComponent(b.dataset.play));
      if (C.clip) URL.revokeObjectURL(C.clip);
      C.clip = u;
      const box = q('[data-camvid]');
      box.textContent = '';
      const v = document.createElement('video');
      v.controls = true; v.autoplay = true; v.playsInline = true; v.src = u;
      const note = document.createElement('div');
      note.className = 'cam-dim';
      note.append('If the picture stays black the clip uses a plain codec: ');
      const a = document.createElement('a');
      a.href = u; a.download = b.dataset.play + '.mp4'; a.textContent = 'download it';
      note.append(a, ' and open it in VLC.');
      box.append(v, note);
    } catch (e) { msg(e.message); }
    b.disabled = false;
  });

  function cleanup() {
    if (C.dead) return;
    C.dead = true;
    clearTimeout(C.timer);
    clearTimeout(C.poll);
    freePreview();
    Object.values(C.thumbs).forEach(u => URL.revokeObjectURL(u));
    C.thumbs = {};
    if (C.clip) URL.revokeObjectURL(C.clip);
  }

  // status every 3 s, events every third round; paused while the tab is hidden; the widget ends itself when its card or page is gone
  async function tick() {
    if (C.dead) return;
    if (!el.isConnected) { cleanup(); return; }
    await status();
    if (C.n % 3 === 0) await events();
    C.n++;
    if (!C.dead) C.poll = setTimeout(tick, 3000);
  }
  tick();

  return { stop: cleanup };
}
