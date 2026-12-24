// navidromelink.js (24 Dec 2026, roadmap 78g): where Navidrome opens in this browser. `p` is place() in sonomill/settings/ndserver.py.
// Navidrome's address for this browser. Without one that is known, it is the computer this page is open from, with Navidrome's port.
export function addressOf(p, loc = globalThis.location, admin = globalThis.SONO_ADMIN) {
  if (p.own || p.guess) return p.own || p.guess;
  if (admin && loc.protocol === 'https:') return loc.origin + p.path;       // opened through the listener page, on a host name both share
  const host = loc.hostname.includes(':') && !loc.hostname.startsWith('[') ? `[${loc.hostname}]` : loc.hostname;
  return `http://${host}:${p.port}${p.path}`;
}
