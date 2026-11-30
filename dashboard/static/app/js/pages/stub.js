// stub.js - a page whose real content arrives in a later phase. Everything is still reachable: panels are listed in Settings > Modules.
import { esc } from '../util.js';
import { icon } from '../ui/icon.js';

export function mount(root, { def, tab }) {
  const what = def.kind === 'assembled'
    ? 'This page is assembled from each panel\'s placement (page, tab and slot). Placement is added in Phase 3; until then every panel is listed under Settings, Modules.'
    : `The ${def.title} page is built in Phase ${def.phase}. Until then the information is in the classic dashboard and under Settings, Modules.`;
  root.innerHTML = `<section class="card" aria-label="${esc(def.title)}"><div class="empty center">${icon(def.icon, 'xl')}
    <div><b>${esc(def.title)} arrives in Phase ${esc(def.phase)}</b><br>${esc(what)}
    <div class="acts later" style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center;margin-top:12px"><a class="btn pri" href="#/settings/modules">Open Settings, Modules</a><a class="btn" href="/legacy">Open the classic dashboard</a></div></div></div></section>`;
  return () => {};
}
