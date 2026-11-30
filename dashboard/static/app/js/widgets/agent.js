// agent.js - the prompt box (Phase 8d). 8d-1: token, models and presets, chat picker, send / stop, the live thread.
// 8d-2: pictures to attach, and the proposals (Preview / Approve / Reject / Revert, single and bulk). Approve, Reject and Revert always ask first.
// Mounted once by blocks/hydrate.js into <div data-widget="agent">. The #agtok= phone-link token is captured at boot in app.js (the router would
// otherwise treat it as a page name). The token is NEVER shown, logged or put in a URL: the widget only says "saved" or "missing".
import { esc } from '../util.js';
import { store, ls } from '../store.js';
import { confirmDialog } from '../ui/confirm.js';
import { toast } from '../ui/toast.js';
import { openModal } from '../ui/modal.js';
import { agDiff, openPreview, confirmText } from './agentpreview.js';

export function mountAgent(el) {
  const AG = {
    tok: ls.get('navdash.agtok', ''),
    sel: null,
    models: null,
    busy: false,
    bad: false,                                   // the saved token was refused: stop polling until a new one is saved
    conv: ls.get('navdash.conv', '') || null,
    fresh: false,
    dead: false,
    imgs: [],                                     // pictures waiting to be sent (data URLs from our own canvas)
    imgc: {},                                     // picture name -> object URL of the copy fetched back from the server
    imgbad: {},
    convs: [],                                    // the chat list from the last poll (the phone sheet reads it)
  };

  // every prompt-box call needs BOTH headers (this PC or tailnet + X-Dash, and the agent token); api.js sends neither, so this stays local
  const hdr = () => ({ 'X-Dash': '1', 'X-Agent-Token': AG.tok });
  async function agApi(path, body) {
    const h = hdr();
    const o = { headers: h, cache: 'no-store' };
    if (body !== undefined) { h['Content-Type'] = 'application/json'; o.method = 'POST'; o.body = JSON.stringify(body); }
    const r = await fetch(path, o);
    let d = {};
    try { d = await r.json(); } catch (e) { /* not JSON */ }
    if (!r.ok) { const e = new Error(d.error || ('HTTP ' + r.status)); e.code = r.status; throw e; }
    return d;
  }
  // pictures come back as bytes: an object URL the widget revokes when it ends
  async function agBlob(path) {
    const r = await fetch(path, { headers: hdr(), cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return URL.createObjectURL(await r.blob());
  }

  el.className = 'ag-wrap';
  el.innerHTML = `
    <div class="ag-row" data-tokrow hidden>
      <input type="password" class="inp" placeholder="Prompt box token (dashboard\\agent.token on the server PC)" data-tok autocomplete="off" style="flex:1;min-width:200px">
      <button type="button" class="btn pri" data-savetok>Save token</button>
    </div>
    <div class="ag-row"><select class="inp" data-task style="width:100%" aria-label="Task"></select></div>
    <div class="ag-dim" data-why></div>
    <div class="ag-row">
      <select class="inp" data-backend aria-label="Backend">
        <option value="freellm">FreeLLMAPI</option>
        <option value="lmstudio">LM Studio</option>
        <option value="laptop">Laptop (only when free)</option>
      </select>
      <select class="inp" data-model style="flex:1" aria-label="Model"></select>
      <span class="ag-dim" data-msg role="status"></span>
    </div>
    <div class="ag-row" data-lap hidden><span class="ag-dim" data-lapmsg></span><button type="button" class="btn sm" data-lapchk>Check laptop now</button></div>
    <div class="ag-row chatbar">
      <button type="button" class="btn ag-chatbtn" data-chatbtn aria-haspopup="dialog" title="Your chats">Chats</button>
      <select class="inp" data-chats aria-label="Your chats" title="Your chats. They are saved on the server, so you can continue one from any device." style="flex:1"></select>
      <button type="button" class="btn sm" data-newchat>New chat</button>
      <button type="button" class="btn sm" data-delchat>Delete chat</button>
      <button type="button" class="btn sm" data-pair hidden title="Shows a link that saves the token on your phone with one tap">Phone link</button>
    </div>
    <div class="ag-row" data-pairrow hidden><input class="inp" data-pairout readonly aria-label="Phone link" style="flex:1 1 100%"></div>
    <div class="ag-thread" data-thread></div>
    <div class="ag-dim" data-live></div>
    <div class="ag-composer">
    <textarea class="inp ag-prompt" data-prompt aria-label="Message" placeholder="Message the assistant (Enter sends, Shift+Enter adds a line). It remembers this chat. It can read files under C:\\navidrome and D:\\Music; any change it wants to make is shown to you as a diff and only happens when you press Approve (here, also from your phone). It cannot run programs. Paste or drop a screenshot, or use Attach picture, to show it something."></textarea>
    <div class="ag-row" data-thumbs></div>
    <div class="ag-row">
      <button type="button" class="btn pri" data-run>Send</button>
      <button type="button" class="btn" data-stop hidden>Stop</button>
      <button type="button" class="btn" data-attach title="Attach up to 3 pictures (screenshots). You can also paste or drop them into the box.">Attach picture</button>
      <input type="file" accept="image/*" multiple hidden data-file>
      <span class="ag-dim" data-attmsg></span>
    </div>
    </div>
    <div data-avoid></div>
  `;

  const q = s => el.querySelector(s);
  const msg = t => { q('[data-msg]').textContent = t || ''; };

  const nt = (b, m) => ((AG.models && AG.models.notes) || {})[b + '|' + m];
  const optTxt = (b, m) => { const n = nt(b, m); return n ? m + ' - ' + n.short : m + ' - not benchmarked'; };
  const benchTxt = (b, m) => { const n = nt(b, m); return n ? 'Bench: ' + n.text + '.' : 'Not benchmarked: judge it by your own use.'; };
  const score = x => (Number(x.score) || 0).toFixed(2);
  // raw text (callers escape it where they build HTML)
  const stat = m => {
    const s = ((AG.models && AG.models.stats) || {})[m];
    return s ? ` Your use of ${m}: ${s.jobs} job(s), ${s.errors} error(s), ${s.applied} applied, ${s.rejected} rejected.` : ` No use of ${m} recorded yet.`;
  };
  const whyModel = () => {
    const b = q('[data-backend]').value, m = q('[data-model]').value;
    q('[data-why]').textContent = m ? (stat(m).trim() + ' ' + benchTxt(b, m)) : '';
  };

  const RN = { overall: 'Best overall', coding: 'Coding', tagging: 'Tagging and strict JSON', reasoning: 'Reasoning', vision: 'Reads pictures', fast: 'Fast and still good' };
  const showRecs = () => {
    const b = q('[data-backend]').value, r = ((AG.models && AG.models.recs) || {})[b] || {}, av = (AG.models && AG.models.avoid) || [];
    const rows = Object.keys(RN).filter(k => (r[k] || []).length).map(k => `<div><b>${esc(RN[k])}</b>: ${r[k].map(x => esc(x.model) + ' (' + score(x) + ', ' + esc(x.secs) + ' s)').join(', ')}</div>`).join('');
    q('[data-avoid]').innerHTML =
      (rows ? `<details><summary>Bench picks for ${b === 'lmstudio' ? 'this PC' : esc(b)}</summary><div class="ag-dim">${rows}<div>From the 29 Oct model bench (adjusted scores; unproven models are left out). Judge by your own use too.</div></div></details>` : '') +
      (av.length ? `<details><summary>Models I would skip</summary><div class="ag-dim">${av.map(a => `<div><b>${esc(a.model)}</b>: ${esc(a.why)}</div>`).join('')}</div></details>` : '');
  };

  const fillModels = () => {
    const b = q('[data-backend]').value;
    let l = (AG.models && AG.models[b]) || [];
    if (b === 'laptop' && !l.length) { const lp = ((AG.models && AG.models.presets) || []).find(x => x.backend === 'laptop'); l = (lp && lp.models) || []; }
    q('[data-model]').innerHTML = l.length ? l.map(m => `<option value="${esc(m)}">${esc(optTxt(b, m))}</option>`).join('') : '<option value="">(no models found)</option>';
    showRecs();
  };

  const showLap = () => {
    const on = q('[data-backend]').value === 'laptop';
    q('[data-lap]').hidden = !on;
    if (!on) return;
    const s = AG.models && AG.models.laptop_state;
    let m;
    if (!s) m = 'Laptop gate not available.';
    else if (!s.switch) m = 'The laptop switch is OFF (Server panel). The prompt box will not touch the laptop.';
    else if (s.free === null) m = 'Not checked yet. A job checks it first and will not start unless the laptop is free.';
    else if (s.free) m = 'Laptop was free ' + s.age + ' s ago. A job starts LM Studio there and stops it when done.';
    else m = 'Not free: ' + (s.reasons || []).join('; ');
    q('[data-lapmsg]').textContent = m;
  };

  const applyTask = () => {
    const p = ((AG.models && AG.models.presets) || []).find(x => x.id === q('[data-task]').value);
    if (p && p.use) {
      q('[data-backend]').value = p.backend;
      fillModels();
      q('[data-model]').value = p.use;
      if (q('[data-model]').value !== p.use) {
        q('[data-model]').insertAdjacentHTML('afterbegin', '<option>' + esc(p.use) + '</option>');
        q('[data-model]').value = p.use;
      }
      q('[data-why]').innerHTML = `<b>${esc(p.use)}</b> (${esc(p.evidence)}): ${esc(p.why)}${p.models.length > 1 ? ` Falls back to: ${esc(p.models.filter(m => m !== p.use).join(', '))}.` : ''}${esc(stat(p.use))}<br>${esc(benchTxt(p.backend, p.use))}${p.bench && p.bench.length ? '<br>' + esc('Bench picks for this kind of task: ' + p.bench.map(x => x.model + ' (' + score(x) + ', ' + x.secs + ' s)').join(', ')) : ''}`;
    } else whyModel();
    showLap();
  };

  const fillTasks = () => {
    const ps = (AG.models && AG.models.presets) || [];
    q('[data-task]').innerHTML = '<option value="">Custom: pick a model below</option>' + ps.map(p => `<option value="${esc(p.id)}"${p.use ? '' : ' disabled'}>${esc(p.label)}${p.evidence === 'untested' ? ' (untested)' : ''}${p.use ? '' : ' - ' + esc(p.note || 'no model up')}</option>`).join('');
    const first = ps.find(p => p.use && p.id === 'quick') || ps.find(p => p.use);
    if (first) { q('[data-task]').value = first.id; applyTask(); }
    showRecs();
  };

  // ---- pictures: shrunk in the browser (longest side 1600 px, JPEG, under about 1 MB each), kept on the server as files, up to 3 per message
  const attMsg = t => { q('[data-attmsg]').textContent = t || ''; };
  const visBase = () => ((AG.models && AG.models.vision_models) || []).map(x => String(x).toLowerCase().split('/').pop());
  const drawThumbs = () => {
    q('[data-thumbs]').innerHTML = AG.imgs.map((s, i) => `<span class="thumb"><img src="${s}" alt="attached picture ${i + 1}"><button type="button" class="btn sm" data-rmimg="${i}" aria-label="Remove picture ${i + 1}" title="Remove this picture">x</button></span>`).join('');
    if (!AG.imgs.length) { attMsg(''); return; }
    const canSee = visBase().includes((q('[data-model]').value || '').toLowerCase().split('/').pop());
    attMsg(AG.imgs.length + ' picture' + (AG.imgs.length > 1 ? 's' : '') + ' attached. ' + (canSee ? '' : 'The chosen model cannot read pictures, so the Vision task will be used. ') + 'Pictures go to the model: on FreeLLMAPI that is a free cloud provider, so do not attach anything private.');
  };

  async function shrink(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error('could not read that picture')); i.src = url; });
      const k = Math.min(1, 1600 / Math.max(img.naturalWidth, img.naturalHeight)),
        w = Math.max(1, Math.round(img.naturalWidth * k)), h = Math.max(1, Math.round(img.naturalHeight * k)), c = document.createElement('canvas');
      for (const sc of [1, .75, .55, .4]) {
        c.width = Math.max(1, Math.round(w * sc)); c.height = Math.max(1, Math.round(h * sc));
        const g = c.getContext('2d'); g.fillStyle = 'white'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
        for (const ql of [.88, .75, .6]) { const d = c.toDataURL('image/jpeg', ql); if (d.length <= 1400000) return d; }
      }
      throw new Error('that picture is too big even after shrinking');
    } finally { URL.revokeObjectURL(url); }
  }

  async function addFiles(files) {
    for (const f of [...files].filter(f => f.type.startsWith('image/'))) {
      if (AG.imgs.length >= 3) { attMsg('At most 3 pictures per message.'); return; }
      try { AG.imgs.push(await shrink(f)); } catch (e) { attMsg(e.message); return; }
    }
    drawThumbs();
  }

  q('[data-attach]').onclick = () => q('[data-file]').click();
  q('[data-file]').onchange = async ev => { await addFiles(ev.target.files); ev.target.value = ''; };
  q('[data-prompt]').addEventListener('paste', ev => {
    const fs = [...((ev.clipboardData && ev.clipboardData.files) || [])].filter(f => f.type.startsWith('image/'));
    if (fs.length) { ev.preventDefault(); addFiles(fs); }
  });
  q('[data-prompt]').addEventListener('dragover', ev => { if (ev.dataTransfer && [...ev.dataTransfer.types].includes('Files')) ev.preventDefault(); });
  q('[data-prompt]').addEventListener('drop', ev => { if (ev.dataTransfer && ev.dataTransfer.files.length) { ev.preventDefault(); addFiles(ev.dataTransfer.files); } });
  q('[data-thumbs]').onclick = ev => { const b = ev.target.closest('[data-rmimg]'); if (b) { AG.imgs.splice(+b.dataset.rmimg, 1); drawThumbs(); } };
  el.addEventListener('change', ev => { if (ev.target.matches('[data-task],[data-backend],[data-model]')) drawThumbs(); });

  // pictures already sent are fetched back with both headers and shown from object URLs
  function fillImgs(root) {
    root.querySelectorAll('img[data-imgname]:not([src])').forEach(async im => {
      const n = im.dataset.imgname;
      if (AG.imgbad[n]) return;
      try {
        if (!AG.imgc[n]) AG.imgc[n] = await agBlob('/api/agent/image?name=' + encodeURIComponent(n));
        if (!AG.dead) im.src = AG.imgc[n];
      } catch (e) { AG.imgbad[n] = 1; }
    });
  }

  function refuseToken(e) {
    if (e.code === 401) { AG.bad = true; q('[data-tokrow]').hidden = false; }
  }

  async function loadModels() {
    try {
      AG.models = await agApi('/api/agent/models');
      AG.bad = false;
      fillModels(); fillTasks(); msg('');
    } catch (e) { msg(e.message); refuseToken(e); }
  }

  q('[data-prompt]').value = ls.get('navdash.draft', '');     // a page reload (switching apps on a phone) must not lose a half-typed prompt
  q('[data-prompt]').oninput = ev => ls.set('navdash.draft', ev.target.value);
  q('[data-prompt]').onkeydown = ev => {
    if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing && matchMedia('(pointer:fine)').matches) { ev.preventDefault(); q('[data-run]').click(); }
  };

  const resetThread = () => { const t = q('[data-thread]'); t.__h = ''; t.__first = false; };
  q('[data-chats]').onchange = ev => { AG.conv = ev.target.value || null; AG.fresh = !AG.conv; resetThread(); refresh(); };
  q('[data-newchat]').onclick = () => { AG.conv = null; AG.fresh = true; resetThread(); q('[data-prompt]').focus(); refresh(); };
  q('[data-delchat]').onclick = async () => {
    if (!AG.conv) return;
    if (!await confirmDialog({ title: 'Delete chat', message: 'Delete this whole chat from the history? Edits it proposed but you did not approve are dropped; nothing is written.', confirmLabel: 'Delete', danger: true })) return;
    try { await agApi('/api/agent/delete', { conv: AG.conv }); AG.conv = null; AG.fresh = true; toast('Chat deleted'); } catch (e) { toast(e.message); }
    refresh();
  };

  q('[data-tokrow]').hidden = !!AG.tok;
  // ---- phones (plan 14.2): the chat list is a bottom sheet instead of a squeezed drop-down
  const convLabel = c => (c.status === 'running' ? '\u25cf ' : c.pending ? '! ' : '') + c.title + (c.count > 1 ? ' (' + c.count + ')' : '');
  q('[data-chatbtn]').onclick = () => {
    const items = AG.convs || [];
    const m = openModal({
      title: 'Your chats',
      body: `<div class="ag-sheet">${items.map(c => `<button type="button" class="btn ag-sheetrow${c.id === AG.conv ? ' on' : ''}" data-cid="${esc(c.id)}">${esc(convLabel(c))}</button>`).join('') || '<div class="ag-dim">No chats yet.</div>'}</div>`,
      actions: [{ label: 'Close', value: false }, { label: 'New chat', primary: true, value: 'new' }],
      onClose: v => { if (v === 'new') q('[data-newchat]').click(); },
    });
    m.el.addEventListener('click', ev => {
      const b = ev.target.closest('[data-cid]');
      if (!b) return;
      AG.conv = b.dataset.cid; AG.fresh = false; resetThread(); m.close(false); refresh();
    });
  };

  // ---- Phone link: only on the server PC itself (the server refuses everyone else). The link carries the token, so it is shown only after the
  // button is pressed, is copied, and clears itself after a minute. It points at the app you are using now, so it keeps working after the cut-over.
  if ((store.get('info') || {}).viewer === 'this PC') q('[data-pair]').hidden = false;
  let pairTimer = 0;
  q('[data-pair]').onclick = async () => {
    try {
      const r = await fetch('/api/pair', { headers: { 'X-Dash': '1' }, cache: 'no-store' });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
      const u = new URL(j.url); u.pathname = location.pathname;
      const out = q('[data-pairout]'), row = q('[data-pairrow]');
      row.hidden = false; out.value = u.href; out.select();
      let copied = false;
      try { await navigator.clipboard.writeText(u.href); copied = true; } catch (e) { /* the field is selected for a manual copy */ }
      toast(copied ? 'Link copied. Open it once on your phone (Tailscale on) and the token is saved there.' : 'Select the link, copy it, open it once on your phone.');
      clearTimeout(pairTimer);
      pairTimer = setTimeout(() => { out.value = ''; row.hidden = true; }, 60000);
    } catch (e) { toast('Phone link failed: ' + (e.message || e)); }
  };

  q('[data-savetok]').onclick = () => {
    AG.tok = q('[data-tok]').value.trim();
    AG.bad = false;
    ls.set('navdash.agtok', AG.tok);
    q('[data-tok]').value = '';
    q('[data-tokrow]').hidden = !!AG.tok;
    toast(AG.tok ? 'Token saved' : 'Token missing');
    loadModels(); refresh();
  };

  q('[data-task]').onchange = applyTask;
  q('[data-backend]').onchange = () => { fillModels(); q('[data-task]').value = ''; applyTask(); };
  q('[data-model]').onchange = () => { q('[data-task]').value = ''; applyTask(); };
  q('[data-lapchk]').onclick = async () => {
    const b = q('[data-lapchk]');
    b.disabled = true; q('[data-lapmsg]').textContent = 'Checking the laptop...';
    try { AG.models.laptop_state = await agApi('/api/agent/laptop?refresh=1'); }
    catch (e) { q('[data-lapmsg]').textContent = e.message; b.disabled = false; return; }
    b.disabled = false; showLap();
  };

  q('[data-run]').onclick = async () => {
    if (AG.busy) return;
    const prompt = q('[data-prompt]').value.trim(), model = q('[data-model]').value;
    if ((!prompt && !AG.imgs.length) || !model) { msg('Write a prompt and pick a model'); return; }
    const tk = q('[data-task]').value;
    AG.busy = true; q('[data-run]').disabled = true;
    try {
      const body = tk ? { prompt, task: tk } : { prompt, backend: q('[data-backend]').value, model };
      if (AG.conv) body.conv = AG.conv;
      if (AG.imgs.length) body.images = AG.imgs.slice();
      const j = await agApi('/api/agent/job', body);
      q('[data-prompt]').value = ''; ls.set('navdash.draft', '');
      AG.imgs = []; drawThumbs();
      AG.conv = j.conv; AG.fresh = false; AG.sel = j.id;
      q('[data-thread]').__first = false; msg(''); refresh();
    } catch (e) { msg(e.message); refuseToken(e); }
    finally { AG.busy = false; q('[data-run]').disabled = false; }
  };
  q('[data-stop]').onclick = async () => { if (AG.sel) { await agApi('/api/agent/cancel', { job: AG.sel }).catch(() => {}); refresh(); } };

  // Preview opens the preview window; Approve / Reject / Revert (one change or all pending ones) ask first, naming the file or the count.
  // The buttons use data-pact (not data-act, which the app shell uses) and data-file (not data-path, which would open the folder browser).
  const SAY = { approve: 'Applied', deny: 'Rejected', revert: 'Reverted' };
  const NAME = { approve: 'Approve', deny: 'Reject', revert: 'Revert' };
  el.addEventListener('click', async ev => {
    const pv = ev.target.closest('[data-prev]');
    if (pv) { openPreview(agApi, pv.dataset.jid, pv.dataset.id, refresh); return; }
    const b = ev.target.closest('[data-pact]');
    if (!b) return;
    const a = b.dataset.pact, ids = b.dataset.ids ? b.dataset.ids.split(',') : [b.dataset.id];
    if (!SAY[a]) return;
    b.disabled = true;
    if (!await confirmDialog({ title: NAME[a] + (ids.length > 1 ? ' changes' : ' change'), message: confirmText(a, b.dataset.file || 'this file', ids.length), confirmLabel: NAME[a], danger: a !== 'approve' })) { b.disabled = false; return; }
    let ok = 0, bad = '';
    for (const id of ids) {
      try { await agApi('/api/agent/' + a, { job: b.dataset.jid, id }); ok++; }
      catch (e) { bad = e.message; break; }
    }
    toast(bad ? (ok ? ok + ' done, then stopped: ' : '') + bad : SAY[a] + (ids.length > 1 ? ' (' + ids.length + ')' : ''));
    refresh();
  });

  // replace the thread only when its markup changed, keeping open details, scroll positions and the reading position
  const setHtml = (t, h) => {
    if (t.__h === h) return;
    const first = !t.__first, near = t.scrollHeight - t.scrollTop - t.clientHeight < 60, top = t.scrollTop;
    const dets = [...t.querySelectorAll('details')].map(x => x.open), sc = [...t.querySelectorAll('pre')].map(x => [x.scrollTop, x.scrollLeft]);
    t.innerHTML = h; t.__h = h;
    t.querySelectorAll('details').forEach((x, i) => { if (dets[i]) x.open = true; });
    t.querySelectorAll('pre').forEach((x, i) => { if (sc[i]) { x.scrollTop = sc[i][0]; x.scrollLeft = sc[i][1]; } });
    t.scrollTop = (first || near) ? t.scrollHeight : top; t.__first = true;
  };

  const fmtN = n => (n || 0).toLocaleString();
  const liveTxt = j => {
    const l = j.live || {}, s = j.stats || {}, p = [];
    if (j.status === 'running') {
      const age = l.since ? Math.max(0, Math.round(Date.now() / 1000 - l.since)) : 0;
      p.push((l.phase === 'loading model' ? 'loading model' : l.phase === 'generating' ? 'generating' : l.phase === 'thinking' ? 'running tools' : 'waiting for the model') + ' ' + age + 's');
    }
    if (l.state) p.push('model ' + l.state);
    if (l.tok_s) p.push(l.tok_s + ' tok/s' + (l.tok_s_approx ? ' (approx)' : ''));
    if (l.ttft_s != null) p.push('first token ' + l.ttft_s + 's');
    if (l.load_s) p.push('loaded in ' + l.load_s + 's');
    if (s.calls) p.push(s.calls + ' call' + (s.calls > 1 ? 's' : '') + (s.completion_tokens ? ', ' + fmtN(s.completion_tokens) + ' tokens out / ' + fmtN(s.prompt_tokens) + ' in' : ''));
    if (s.avg_tok_s) p.push('avg ' + s.avg_tok_s + ' tok/s');
    return p.join(' \u00b7 ');
  };

  // every piece of job and proposal text comes from the server or from a model: it is escaped, never put in innerHTML raw
  const jobHtml = j => {
    const steps = (j.steps || []).filter(s => s.kind === 'tool' || s.kind === 'result' || s.kind === 'note').map(s => (s.kind === 'tool' ? '> ' : s.kind === 'note' ? '! ' : '  ') + String(s.text || '').split('\n')[0].slice(0, 160)).join('\n');
    const lt = j.status === 'running' ? '' : liveTxt(j);
    const props = j.proposals || [], pend = props.filter(p => p.status === 'pending');
    const btn = (a, label, p) => `<button type="button" class="btn sm" data-pact="${a}" data-jid="${esc(j.id)}" data-id="${esc(p.id)}" data-file="${esc(p.path)}">${label}</button>`;
    return `<div class="ag-msg user"><pre>${esc(j.prompt)}</pre>${(j.images || []).map(n => `<img data-imgname="${esc(n)}" alt="attached picture"${AG.imgc[n] ? ` src="${AG.imgc[n]}"` : ''}>`).join('')}</div>` +
      `<div class="ag-msg ai"><div class="ag-dim">${esc(j.backend)} \u00b7 ${esc(j.model)}${j.status === 'running' ? ' \u00b7 working...' : ''}</div>` +
      `${j.error ? `<div class="ag-bad">${esc(j.error)}</div>` : ''}${j.answer ? `<pre>${esc(j.answer)}</pre>` : (j.status === 'running' ? '<div class="ag-dim">working...</div>' : '')}` +
      props.map(p => `<div class="prop ${esc(p.status)}"><div class="ag-row"><b>${esc(p.path)}</b><span class="ag-dim">+${esc(p.added)} -${esc(p.removed)}${p.existed ? '' : ' (new file)'}</span>${p.code ? '<span class="code">CODE: it will run if the dashboard or a task uses it</span>' : ''}<span class="ag-dim">${esc(p.status)} ${esc(p.note || '')}</span>${p.check ? `<span class="ag-dim">${esc(p.check)}</span>` : ''}</div>` +
        `<pre>${agDiff(p.diff)}</pre><div class="ag-row">${p.status === 'pending' ? btn('approve', 'Approve and write (old file is backed up)', p) + btn('deny', 'Reject', p) : ''}${p.can_revert ? btn('revert', 'Revert (restore the backup)', p) : ''}<button type="button" class="btn sm" data-prev data-jid="${esc(j.id)}" data-id="${esc(p.id)}">Preview</button></div></div>`).join('') +
      (pend.length > 1 ? `<div class="ag-row"><button type="button" class="btn sm" data-pact="approve" data-jid="${esc(j.id)}" data-ids="${pend.map(p => esc(p.id)).join(',')}">Approve all ${pend.length}</button><button type="button" class="btn sm" data-pact="deny" data-jid="${esc(j.id)}" data-ids="${pend.map(p => esc(p.id)).join(',')}">Reject all</button></div>` : '') +
      (steps ? `<details><summary>What it looked at (${(j.steps || []).filter(s => s.kind === 'tool').length} tool calls)</summary><pre>${esc(steps)}</pre></details>` : '') +
      (lt ? `<div class="ag-dim">${esc(lt)}</div>` : '') + `</div>`;
  };

  async function refresh() {
    if (AG.dead) return;
    if (!AG.tok) { setHtml(q('[data-thread]'), ''); return; }
    if (AG.bad) return;
    try {
      const convs = await agApi('/api/agent/convs');
      AG.convs = convs;
      const cs = q('[data-chats]'), opts = '<option value="">New chat</option>' + convs.map(c => `<option value="${esc(c.id)}">${esc((c.status === 'running' ? '\u25cf ' : c.pending ? '! ' : '') + c.title + (c.count > 1 ? ' (' + c.count + ')' : ''))}</option>`).join('');
      if (cs.__h !== opts) { cs.innerHTML = opts; cs.__h = opts; }
      if (!AG.conv && !AG.fresh && convs[0]) AG.conv = convs[0].id;          // on a new device or after a reload: continue the latest chat
      if (AG.conv && !convs.some(c => c.id === AG.conv)) AG.conv = null;
      cs.value = AG.conv || ''; ls.set('navdash.conv', AG.conv || '');
      const curConv = convs.find(c => c.id === AG.conv);
      q('[data-chatbtn]').textContent = curConv ? convLabel(curConv) : 'New chat';
      const jobs = AG.conv ? await agApi('/api/agent/conv?id=' + encodeURIComponent(AG.conv)) : [];
      const last = jobs[jobs.length - 1]; AG.sel = last ? last.id : null;
      q('[data-stop]').hidden = !(last && last.status === 'running');
      setHtml(q('[data-thread]'), jobs.length ? jobs.map(jobHtml).join('') : '<div class="ag-dim">No messages yet. Type below to start a chat. It is saved on the server, so you can pick it up after a reload or from another device.</div>');
      fillImgs(q('[data-thread]'));
      q('[data-live]').textContent = last && last.status === 'running' ? liveTxt(last) : '';
    } catch (e) { if (e.code === 401) { refuseToken(e); msg(e.message); } }
  }

  function cleanup() {
    AG.dead = true;
    clearInterval(timer);
    clearTimeout(pairTimer);
    Object.keys(AG.imgc).forEach(k => { try { URL.revokeObjectURL(AG.imgc[k]); } catch (e) { /* already gone */ } });
    AG.imgc = {};
    const pv = document.getElementById('agpv');
    if (pv) pv.remove();
  }
  loadModels();
  refresh();
  // poll every 3 s while the tab is visible and the widget is on screen (a collapsed card is hidden); end when the card or page is gone
  const timer = setInterval(() => {
    if (!el.isConnected) { cleanup(); return; }
    if (!document.hidden && el.offsetParent !== null) refresh();
  }, 3000);

  return { stop: cleanup };
}
