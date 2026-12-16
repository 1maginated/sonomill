// newversion.js - 16 Dec 2026: tell an open admin page that Sonomill was updated under it. The page loads its code once and
// keeps it while you move between tabs, so after an update (Install now, or the updater in its window) the open tab still
// ran the old code: the owner saw the old Pair a Worker command on 0.3.1-beta.12 until a reload. The status feed now carries
// the installed version (server.py, /api/feed "sonomill"); app.js keeps the first one it sees and shows a Reload pill in the
// title bar when a later one differs. Pure, so tests/test_admin_reload.py runs it in node.
export function updatedTo(bootVersion, nowVersion) {
  const a = String(bootVersion || '').trim(), b = String(nowVersion || '').trim();
  return a && b && a !== b ? b : '';
}
