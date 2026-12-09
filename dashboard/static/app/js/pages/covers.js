// covers.js - the Covers page (UI-01 phase 2, 20 Nov 2026; docs/UI-01_DESIGN_BRIEF.md). A hand-built permanent page.
// Top: one status flow from library to MP3 (to outpaint -> outpainted -> to review -> approved, not applied -> applied). Every figure
// comes from the owning panel's "data" (covers: library and outpainting; review: decisions and apply), nothing is computed here.
// Below: the real Cover review card (approve / skip / apply / undo, unchanged) and the Outpaint run card, mounted as they are.
// Pilots and experiments live on the Workbench (#/workbench/covers).
import { esc } from '../util.js';
import { getJSON, watch } from '../api.js';
import { icon } from '../ui/icon.js';
import { hydrate } from '../blocks/hydrate.js';
import { section, bodyOf, subOf, metaOf, put, text, pick, block, unavailable, watchPanel, freshness } from '../ui/sections.js';
import { skeleton } from '../ui/skeleton.js';

const num = n => (n == null || !Number.isFinite(Number(n)) ? 'n/a' : Number(n).toLocaleString());

function step(n, label, value, sub, src, opts = {}) {
  const inner = `<span class="cv-n">${n}</span><b class="fig" data-src="${esc(src)}" title="Source: ${esc(src)}">${num(value)}</b><span class="cv-l">${esc(label)}</span>${sub ? `<i>${esc(sub)}</i>` : ''}`;
  const cls = 'cv-step' + (opts.attn && value > 0 ? ' attn' : '');
  return opts.href ? `<a class="${cls}" href="${opts.href}">${inner}</a>` : `<div class="${cls}">${inner}</div>`;
}

function flowHtml(cv, rv) {
  if (!cv && !rv) return `<div class="errstate"><div><b>Unavailable</b><br>Neither the covers panel nor the review panel answered.</div></div>`;
  const c = cv || {}, r = rv || {};
  const arrow = `<span class="cv-arrow" aria-hidden="true">${icon('chevron-right')}</span>`;
  return `<div class="cv-flow" role="list">
    <div role="listitem">${step(1, 'To outpaint', c.to_outpaint, `${num(c.square)} already square · ${num(c.leave_as_is)} left as they are`, 'covers panel (data.to_outpaint)', { href: '#sx-run' })}</div>${arrow}
    <div role="listitem">${step(2, 'Outpainted', c.made, 'finished pictures, not in the MP3s yet', 'covers panel (data.made)', { href: '#sx-run' })}</div>${arrow}
    <div role="listitem">${step(3, 'To review', r.undecided, `${num(r.total)} in review · ${num(r.skipped)} skipped`, 'review panel (data.undecided)', { href: '#sx-review', attn: true })}</div>${arrow}
    <div role="listitem">${step(4, 'Approved, not applied', r.pending_apply, r.applying ? 'being written now' : 'press Apply in Review and apply', 'review panel (data.pending_apply)', { href: '#sx-review', attn: true })}</div>${arrow}
    <div role="listitem">${step(5, 'Applied to MP3s', r.applied, `${num(r.approved)} approved in all`, 'review panel (data.applied)')}</div>
  </div>`;
}

export function mount(root, ctx) {
  const panels = ctx.panels || [];
  root.innerHTML = `<section class="card full" aria-labelledby="cv-flow-t"><div class="chead"><span class="ico">${icon('image')}</span>
      <div class="ct"><h3 id="cv-flow-t">From thumbnail to MP3</h3><div class="sum" id="cv-flow-sum">every square cover goes through these steps</div></div>
      <a class="btn sm" href="#/settings/covers">${icon('settings')}<span>Cover settings</span></a></div>
      <div id="cv-flow">${skeleton(2)}</div></section>
    <div class="sys-grid cv-cards">
      ${section({ id: 'review', ic: 'circle-check', title: 'Review and apply', sub: 'approve or skip each new cover; Apply writes approved covers into the MP3s', cls: 'full', panel: 'review', body: '<div data-widget="covreview"></div>' })}
      ${section({ id: 'run', ic: 'sparkles', title: 'Outpaint run', sub: '', cls: 'full', panel: 'covers' })}
    </div>
    <p class="ls-src ls-foot">Pilots and experiments (rect outpaints, v7, redo, inset pass) are in <a href="#/project/lab">Project, Lab</a>. Nothing on this page writes to music files except Apply in Review and apply, which asks first.</p>`;
  const flow = root.querySelector('#cv-flow');
  hydrate(root);
  // in-page jumps to the two cards (the router owns the hash, so these links scroll instead of navigating)
  root.addEventListener('click', e => {
    const a = e.target.closest('a[href^="#card-"]');
    if (!a) return;
    e.preventDefault();
    const c = root.querySelector(a.getAttribute('href'));
    if (c) { c.scrollIntoView({ block: 'start', behavior: 'smooth' }); const h = c.querySelector('h3'); if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); } }
  });
  const run = watchPanel(bodyOf(root, 'run'), 'covers', 30, r => {
    text(subOf(root, 'run'), (r && r.summary) || '');
    text(metaOf(root, 'run'), freshness(r));
    const notes = (r.blocks || []).filter(b => b.type === 'text' && !b.legacy).map(b => `<p class="sx-foot">${esc(b.text)}</p>`).join('');
    const ev = pick(r, 'table', 'Recent runner events');
    put(bodyOf(root, 'run'), block(pick(r, 'stats')) + block(pick(r, 'kv')) + notes + (ev ? `<details class="more-d"><summary>Recent runner events</summary>${block(ev)}</details>` : ''));
  }, () => put(bodyOf(root, 'run'), unavailable('The covers panel did not answer.')));
  const rv = watchPanel(subOf(root, 'review'), 'review', 60, r => text(subOf(root, 'review'), (r && r.summary) || ''));

  let html = '';
  const w = watch(flow, async () => {
    const [cv, rv] = await Promise.all([getJSON('/api/panel/covers').catch(() => null), getJSON('/api/panel/review').catch(() => null)]);
    const h = flowHtml(cv && cv.data, rv && rv.data);
    if (h !== html) { flow.innerHTML = h; html = h; }
  }, 30);
  return () => { w.stop(); run.stop(); rv.stop(); };
}
