// agentpreview.js - the preview window for one proposed change (Phase 8d-2). Nothing is run here: the page preview sits in a sandboxed frame.
// The sandbox is exactly the classic page's: empty (no scripts, no same-origin, no forms) unless the user ticks "run the page's scripts", which adds
// ONLY allow-scripts. Never add allow-same-origin: with scripts it would let the proposed page reach the dashboard.
import { esc } from '../util.js';
import { confirmDialog } from '../ui/confirm.js';
import { toast } from '../ui/toast.js';

// diff text is escaped first; only the line classes are added afterwards
export function agDiff(t) {
  return esc(t).split('\n').map(l =>
    l.startsWith('+') && !l.startsWith('+++') ? `<span class="ad">${l}</span>` :
    l.startsWith('-') && !l.startsWith('---') ? `<span class="rm">${l}</span>` :
    l.startsWith('@@') ? `<span class="hk">${l}</span>` : l
  ).join('\n');
}

const SAY = { approve: 'Applied', deny: 'Rejected', revert: 'Reverted' };
const NAME = { approve: 'Approve', deny: 'Reject', revert: 'Revert' };

export function confirmText(a, file, n) {
  if (a === 'approve') return n > 1 ? `Write ${n} proposed changes into their files? Each old file is backed up.` : `Write the proposed change into ${file}? The old file is backed up.`;
  if (a === 'deny') return n > 1 ? `Reject ${n} proposed changes? Nothing is written.` : `Reject the proposed change to ${file}? Nothing is written.`;
  return n > 1 ? `Restore the backups for ${n} changes?` : `Restore the backup of ${file}? The change is undone.`;
}

export async function openPreview(agApi, jid, pid, done) {
  let d;
  try { d = await agApi('/api/agent/preview?job=' + encodeURIComponent(jid) + '&id=' + encodeURIComponent(pid)); }
  catch (e) { toast(e.message); return; }

  const old = document.getElementById('agpv');
  if (old) old.remove();
  const o = document.createElement('div');
  o.id = 'agpv';
  o.className = 'agpv';
  o.setAttribute('role', 'dialog');
  o.setAttribute('aria-label', 'Preview of a proposed change');

  const tabs = (d.render ? [['page', 'Rendered page']] : []).concat([['diff', 'Changes'], ['after', 'Whole new file'], ['before', 'Current file']]);
  o.innerHTML = `<div class="agpv-box">
    <div class="agpv-head"><b>${esc(d.path)}</b><span class="ag-dim">+${esc(d.added)} -${esc(d.removed)} \u00b7 ${esc(d.status)}${d.check ? ' \u00b7 ' + esc(d.check) : ''}</span><button type="button" class="btn" data-x>Close</button></div>
    <div class="agpv-tabs">${tabs.map(t => `<button type="button" class="btn" data-t="${t[0]}">${t[1]}</button>`).join('')}</div>
    <div class="agpv-opts" hidden><button type="button" class="btn" data-w="390">Phone width</button><button type="button" class="btn" data-w="100%">Full width</button><label><input type="checkbox" data-js> run the page's scripts</label><span class="ag-dim">Layout preview only: the page cannot reach the dashboard, so anything it fetches will not load. Scripts are off unless ticked.</span></div>
    <div class="agpv-body"></div><div class="agpv-foot"></div></div>`;
  document.body.appendChild(o);

  const body = o.querySelector('.agpv-body'), opts = o.querySelector('.agpv-opts'), foot = o.querySelector('.agpv-foot');
  let tab = d.render ? 'page' : 'diff', w = '100%', js = false;

  const show = () => {
    opts.hidden = tab !== 'page';
    if (tab === 'page') {
      body.innerHTML = '<iframe class="agpv-frame" title="Rendered preview"></iframe>';
      const f = body.firstChild;
      f.setAttribute('sandbox', js ? 'allow-scripts' : '');
      f.style.width = w === '100%' ? '100%' : w + 'px';
      f.srcdoc = d.after;
    } else if (tab === 'diff') body.innerHTML = '<pre>' + agDiff(d.diff) + '</pre>';
    else body.innerHTML = '<pre>' + esc(tab === 'after' ? d.after : (d.before || '(there is no current file: this would create it)')) + '</pre>';
    o.querySelectorAll('[data-t]').forEach(b => b.classList.toggle('on', b.dataset.t === tab));
  };

  const close = () => { o.remove(); document.removeEventListener('keydown', onKey); };

  // Approve, Reject and Revert write or restore files on the server, so each asks first (naming the file)
  const act = async a => {
    if (!await confirmDialog({ title: NAME[a] + ' change', message: confirmText(a, d.path, 1), confirmLabel: NAME[a], danger: a !== 'approve' })) return;
    try { await agApi('/api/agent/' + a, { job: jid, id: pid }); toast(SAY[a]); }
    catch (e) { toast(e.message); return; }
    close();
    if (done) done();
  };

  foot.innerHTML = d.status === 'pending'
    ? '<button type="button" class="btn" data-a="approve">Approve and write (old file is backed up)</button><button type="button" class="btn" data-a="deny">Reject</button>'
    : d.can_revert ? '<button type="button" class="btn" data-a="revert">Revert (restore the backup)</button>'
    : '<span class="ag-dim">' + esc(d.note || d.status) + '</span>';

  o.addEventListener('click', ev => {
    const t = ev.target;
    if (t === o || t.closest('[data-x]')) { close(); return; }
    const tb = t.closest('[data-t]'); if (tb) { tab = tb.dataset.t; show(); return; }
    const wb = t.closest('[data-w]'); if (wb) { w = wb.dataset.w; show(); return; }
    const ab = t.closest('[data-a]'); if (ab) act(ab.dataset.a);
  });
  o.querySelector('[data-js]').onchange = ev => { js = ev.target.checked; show(); };

  // Escape closes this window, but not while a confirmation is open on top of it (that one handles its own Escape)
  function onKey(ev) {
    if (!o.isConnected) { document.removeEventListener('keydown', onKey); return; }
    if (ev.key === 'Escape' && !document.querySelector('.modal-wrap')) close();
  }
  document.addEventListener('keydown', onKey);
  show();
}
