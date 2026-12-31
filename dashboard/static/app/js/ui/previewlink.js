// previewlink.js (22 Dec 2026, roadmap 65b): the link to a look-only walk through a new listener's first sign-in, on the
// listener page (sonoweb/static/preview.js). Used by Settings > Get started and Listeners > People.
import { esc } from '../util.js';
import { icon } from './icon.js';

const LOOP = /^(localhost|127(\.\d+){3}|\[?::1\]?)$/;
const ANY = /^(0\.0\.0\.0|\[?::\]?|)$/;

// page: sonomill/settings/exposure.py page_address(). loc: where this dashboard is open. admin: SONO_ADMIN when it is opened
// through the listener page. '' when this device can't reach the listener page.
export function previewUrl(page, loc = globalThis.location, admin = globalThis.SONO_ADMIN) {
  return listenerUrl(page, loc, admin, '?preview=welcome' + (page && page.player ? '&player' : ''));      // with the player on, one question more
}

// the listener page itself (23 Dec 2026, fresh-install test: Get started never said it exists)
export function listenerUrl(page, loc = globalThis.location, admin = globalThis.SONO_ADMIN, q = '') {
  if (admin && admin.home) return admin.home + q;
  if (!page || !page.enabled) return '';
  const host = String(page.host || ''), here = String(loc.hostname || '');
  if (ANY.test(host) || (LOOP.test(host) && LOOP.test(here))) return `http://${here}:${page.port}/${q}`;
  if (page.public_url) return String(page.public_url).replace(/\/*$/, '/') + q;
  return LOOP.test(host) ? '' : `http://${host}:${page.port}/${q}`;
}

export function previewLink(page, label = "Preview a listener's first sign-in") {
  const u = previewUrl(page);
  if (u) return `<a class="btn sm" href="${esc(u)}" target="_blank" rel="noreferrer">${icon('external-link')}${esc(label)}</a>`;
  return `<span class="sx-foot">${page && !page.enabled ? 'The listener page is switched off, so its first sign-in can\'t be previewed.'
    : 'To preview a listener\'s first sign-in, open this dashboard on the server\'s own computer.'}</span>`;
}
