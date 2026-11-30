// covreview.js - Cover review widget (Phase 8b): approve or skip each new outpaint, big viewer, checker buckets, Apply / Undo (plan C30-C47).
// Mounted once by blocks/hydrate.js into <div data-widget="covreview">; it owns its DOM and polls /api/review/apply-status itself.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { confirmDialog } from '../ui/confirm.js';
import { toast } from '../ui/toast.js';

const BL = { good: 'likely good', ok: 'probably fine', mid: 'mixed', bad: 'likely bad' };
function badge(it) {
  return BL[it.bucket]
    ? `<span class="rk ${esc(it.bucket)}" title="checker risk ${esc(Number(it.risk) || 0)}/100">${esc(BL[it.bucket])} ${esc(Number(it.risk) || 0)}</span>`
    : `<span class="rk none">not scored yet</span>`;
}

export function mountCovReview(el) {
  el.className = 'cvr';
  el.innerHTML = `
<div class="tkbar" style="margin-bottom:var(--s3)">
  <div class="tabs">
    <div class="seg" role="radiogroup" aria-label="Filter covers" data-cvtabs>
      <button type="button" role="radio" data-f="u">Undecided</button>
      <button type="button" role="radio" data-f="approve">Approved</button>
      <button type="button" role="radio" data-f="skip">Skipped</button>
      <button type="button" role="radio" data-f="all">All</button>
    </div>
  </div>
  <div class="tabs">
    <div class="seg" role="radiogroup" aria-label="Filter by checker score" data-cvtabs>
      <button type="button" role="radio" data-f="b:bad" data-l="Likely bad">Likely bad</button>
      <button type="button" role="radio" data-f="b:mid" data-l="Mixed">Mixed</button>
      <button type="button" role="radio" data-f="b:ok" data-l="Probably fine">Probably fine</button>
      <button type="button" role="radio" data-f="b:good" data-l="Likely good">Likely good</button>
    </div>
  </div>
  <span class="meta" data-cvcnt></span>
</div>
<div class="acts acts-blk" style="display:flex;gap:var(--s2);flex-wrap:wrap;margin-bottom:var(--s3)">
  <button type="button" class="btn pri" data-cvapply disabled>Apply approved</button>
  <button type="button" class="btn" data-cvundo hidden>Undo last apply</button>
  <button type="button" class="btn" data-cvbulk>Approve all undecided shown</button>
  <a class="btn" href="/review" target="_blank" rel="noopener">Big page</a>
  <span class="meta" data-cvst style="align-self:center"></span>
</div>
<div class="errstate" data-cvmsg hidden style="margin-bottom:var(--s3)"><div></div></div>
<div class="cvg" data-cvgrid></div>
<div style="margin-top:var(--s3)"><button type="button" class="btn" data-cvmore hidden>Show 24 more</button></div>
  `;

  const q = s => el.querySelector(s);
  const msg = t => { const m = q('[data-cvmsg]'); if (t) { m.hidden = false; m.firstElementChild.textContent = t; } else m.hidden = true; };

  // the large viewer belongs to THIS mount: a previous mount's leftover is removed first, so its late cleanup can never delete ours
  const oldLb = document.getElementById('cv-wrap');
  if (oldLb) oldLb.remove();
  const lb = document.createElement('div');
  lb.id = 'cv-wrap';
  lb.className = 'cv-wrap';
  lb.hidden = true;
  lb.setAttribute('role', 'dialog');
  lb.setAttribute('aria-label', 'Cover viewer');
  lb.innerHTML = `
      <div class="cv-big"><img data-lc alt="current"><img data-ln alt="new"></div>
      <div class="cv-cap" data-lt></div>
      <div class="cvb">
        <button type="button" class="btn s" data-ls>Skip (S)</button>
        <button type="button" class="btn" data-lu>Clear (C)</button>
        <button type="button" class="btn a" data-la>Approve (A)</button>
      </div>
    `;
  document.body.appendChild(lb);

  const CVR = { items: [], f: 'u', lim: 24, ap: null, wasRun: false, lb: -1, init: false };
  let lbItems = [];
  let dead = false;

  const shown = () => {
    if (CVR.f.startsWith('b:')) {
      const b = CVR.f.slice(2);
      return CVR.items.filter(i => !i.d && i.bucket === b).sort((x, y) => y.risk - x.risk);
    }
    return CVR.items.filter(i => CVR.f === 'all' || (CVR.f === 'u' ? !i.d : i.d === CVR.f));
  };

  const cnt = () => {
    let a = 0, s = 0;
    CVR.items.forEach(i => { if (i.d === 'approve') a++; else if (i.d === 'skip') s++; });
    q('[data-cvcnt]').textContent = `approved ${a} | skipped ${s} | undecided ${CVR.items.length - a - s} | shown ${shown().length}`;
    el.querySelectorAll('[data-cvtabs] button[data-l]').forEach(b => {
      const k = b.dataset.f.slice(2);
      b.textContent = b.dataset.l + ' (' + CVR.items.filter(i => !i.d && i.bucket === k).length + ')';
    });
  };

  const imgu = (id, w) => `/api/review/img?id=${encodeURIComponent(id)}&w=${w}`;

  function draw() {
    el.querySelectorAll('[data-cvtabs] button').forEach(b => {
      const on = b.dataset.f === CVR.f;
      b.setAttribute('aria-checked', String(on));
      b.tabIndex = on ? 0 : -1;
    });
    const list = shown(), g = q('[data-cvgrid]');
    cnt();
    g.innerHTML = list.slice(0, CVR.lim).map(it => `
      <div class="cvc ${esc(it.d || '')}" data-id="${esc(it.id)}">
        <div class="cvp">
          <img loading="lazy" alt="" src="${imgu(it.id, 'cur')}">
          <img loading="lazy" alt="" src="${imgu(it.id, 'new')}">
        </div>
        <div class="cvm" title="${esc(it.title || it.id)}">
          ${badge(it)}<b>${esc(it.n)}.</b> ${esc(it.title || it.id)}${it.artist ? ' - ' + esc(it.artist) : ''}${it.applied ? ' (applied)' : ''}
        </div>
        <div class="cvb">
          <button type="button" class="btn s ${it.d === 'skip' ? 'on' : ''}" data-set="skip">Skip</button>
          <button type="button" class="btn a ${it.d === 'approve' ? 'on' : ''}" data-set="approve">Approve</button>
        </div>
      </div>`).join('') || '<div class="empty">Nothing in this view.</div>';

    const more = q('[data-cvmore]');
    more.hidden = list.length <= CVR.lim;
    if (list.length > CVR.lim) more.textContent = 'Show ' + Math.min(24, list.length - CVR.lim) + ' more (' + (list.length - CVR.lim) + ' left)';
  }

  async function load() {
    try {
      const d = await getJSON('/api/review/list');
      CVR.items = d.items;
      msg('');
      if (!CVR.init) {
        CVR.init = true;
        if (!CVR.items.some(i => !i.d)) CVR.f = 'approve';
      }
      draw();
    } catch (e) {
      msg('Could not load the list: ' + e.message);
    }
  }

  async function setD(id, d) {
    const it = CVR.items.find(i => i.id === id);
    if (!it) return;
    const old = it.d;
    it.d = d;
    cnt();
    try {
      await post('/api/review/set', { id, d });
      msg('');
      setTimeout(apStatus, 500);
    } catch (e) {
      it.d = old;
      cnt();
      msg('Not saved: ' + e.message);
    }
    if (lb.hidden) draw(); else lbFill();
  }

  function lbFill() {
    const it = lbItems[CVR.lb];
    if (!it) return;
    lb.querySelector('[data-lc]').src = imgu(it.id, 'cur');
    lb.querySelector('[data-ln]').src = imgu(it.id, 'new');
    lb.querySelector('[data-lt]').innerHTML = `${CVR.lb + 1} / ${lbItems.length} &nbsp; ${BL[it.bucket] ? esc(BL[it.bucket]) + ' ' + esc(Number(it.risk) || 0) + ' &nbsp; ' : ''}${esc(it.title || it.id)}${it.artist ? ' - ' + esc(it.artist) : ''} &nbsp; [${esc(it.d || 'undecided')}]`;
    lb.querySelector('[data-la]').className = `btn a ${it.d === 'approve' ? 'on' : ''}`;
    lb.querySelector('[data-ls]').className = `btn s ${it.d === 'skip' ? 'on' : ''}`;
  }

  function lbStep(k) {
    const n = lbItems.length;
    if (!n) return;
    CVR.lb = (CVR.lb + k + n) % n;
    lbFill();
  }

  function lbClose() {
    lb.hidden = true;
    document.body.style.overflow = '';
    draw();
  }

  lb.querySelector('[data-la]').onclick = () => { const it = lbItems[CVR.lb]; if (it) { setD(it.id, 'approve'); lbStep(1); } };
  lb.querySelector('[data-ls]').onclick = () => { const it = lbItems[CVR.lb]; if (it) { setD(it.id, 'skip'); lbStep(1); } };
  lb.querySelector('[data-lu]').onclick = () => { const it = lbItems[CVR.lb]; if (it) setD(it.id, ''); };
  lb.onclick = e => { if (e.target === lb) lbClose(); };

  let touchStartX = 0;
  lb.addEventListener('touchstart', e => { touchStartX = e.changedTouches[0].screenX; }, { passive: true });
  lb.addEventListener('touchend', e => {
    const touchEndX = e.changedTouches[0].screenX;
    if (touchEndX < touchStartX - 50) lbStep(1);
    if (touchEndX > touchStartX + 50) lbStep(-1);
  }, { passive: true });

  const onKey = e => {
    if (lb.hidden || dead) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key.toLowerCase();
    if (k === 'escape') { e.preventDefault(); lbClose(); }
    else if (k === 'arrowright') { e.preventDefault(); lbStep(1); }
    else if (k === 'arrowleft') { e.preventDefault(); lbStep(-1); }
    else if (k === 'a') lb.querySelector('[data-la]').click();
    else if (k === 's') lb.querySelector('[data-ls]').click();
    else if (k === 'c') lb.querySelector('[data-lu]').click();
  };
  document.addEventListener('keydown', onKey);

  el.addEventListener('click', e => {
    const tab = e.target.closest('[data-cvtabs] button');
    if (tab) { CVR.f = tab.dataset.f; CVR.lim = 24; draw(); return; }

    const sb = e.target.closest('[data-set]');
    if (sb) {
      const c = sb.closest('.cvc'), it = CVR.items.find(i => i.id === c.dataset.id);
      setD(c.dataset.id, it && it.d === sb.dataset.set ? '' : sb.dataset.set);
      return;
    }

    const pr = e.target.closest('.cvp');
    if (pr) {
      const id = pr.closest('.cvc').dataset.id;
      lbItems = shown();
      CVR.lb = lbItems.findIndex(i => i.id === id);
      if (CVR.lb < 0) { lbItems = CVR.items; CVR.lb = CVR.items.findIndex(i => i.id === id); }
      lb.hidden = false;
      document.body.style.overflow = 'hidden';
      lbFill();
      return;
    }

    if (e.target.closest('[data-cvmore]')) { CVR.lim += 24; draw(); return; }
  });

  q('[data-cvbulk]').onclick = async () => {
    const t = shown().filter(i => !i.d);
    if (!t.length) return;
    if (!await confirmDialog({ message: 'Approve ' + t.length + ' undecided covers that are shown?', confirmLabel: 'Approve' })) return;
    for (const i of t) await setD(i.id, 'approve');
    toast('Approved ' + t.length);
  };

  function apPaint() {
    const A = CVR.ap;
    if (!A) return;
    const l = A.last || {}, b = q('[data-cvapply]'), u = q('[data-cvundo]'), s = q('[data-cvst]');
    b.textContent = A.running ? 'Working...' : 'Apply ' + A.pending + ' approved';
    b.disabled = A.running || A.pending < 1;
    u.hidden = !(l.kind === 'apply' && l.run && (l.written || 0) > 0 && !A.running);
    s.textContent = A.running ? (l.kind === 'undo' ? 'Putting old pictures back...' : 'Writing ' + (l.count || '') + ' covers into the mp3 files...') : (l.result || '');

    if (A.running) {
      CVR.wasRun = true;
    } else if (CVR.wasRun) {
      CVR.wasRun = false;
      load();
    }
  }

  async function apStatus() {
    try {
      CVR.ap = await getJSON('/api/review/apply-status');
      apPaint();
    } catch (e) { /* the next poll tries again */ }
  }

  async function apPost(path) {
    try {
      await post(path, {});
      msg('');
    } catch (e) {
      msg(e.message);
    }
    apStatus();
  }

  // Apply and Undo change music files: always confirm with the count first (plan X4)
  q('[data-cvapply]').onclick = async () => {
    const A = CVR.ap;
    if (!A || A.pending < 1) return;
    if (await confirmDialog({ title: 'Apply covers', message: 'Write ' + A.pending + ' approved covers into the MP3 files? A backup of the old art is kept.', confirmLabel: 'Apply' })) {
      apPost('/api/review/apply');
    }
  };

  q('[data-cvundo]').onclick = async () => {
    if (await confirmDialog({ title: 'Undo last apply', message: 'Put the old pictures back for the last apply?', confirmLabel: 'Undo' })) {
      apPost('/api/review/undo');
    }
  };

  function cleanup() {
    dead = true;
    document.removeEventListener('keydown', onKey);
    if (!lb.hidden) document.body.style.overflow = '';
    lb.remove();
  }

  load();
  apStatus();

  // self-polling: faster while a job runs, paused while the tab is hidden, and the widget removes itself when its card or page is gone
  async function tick() {
    if (dead) return;
    if (!el.isConnected) { cleanup(); return; }
    if (!document.hidden) await apStatus();
    if (!dead) setTimeout(tick, (CVR.ap && CVR.ap.running) ? 3000 : 15000);
  }
  setTimeout(tick, 15000);

  return { stop: cleanup };
}
