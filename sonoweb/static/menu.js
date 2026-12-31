// menu.js - the menu behind the three dots, a right click or a long press (30 Dec 2026, roadmap 79). One menu for the whole page:
// on a computer it opens where it was asked for, on a phone it is a sheet from the bottom with the song's name on top.
//   SonoMenu.open(opener, {title, sub, cover, at: {x, y}, items: [{icon, label, on, run}, null, ...]})     null = a line between groups
// It is a <dialog>, so Escape, the focus staying inside and a press beside it (sheets.js) come from the page. No inline styles (CSP).
"use strict";
(() => {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const PATHS = {
    dots: '<circle class="fill" cx="5" cy="12" r="1.7"/><circle class="fill" cx="12" cy="12" r="1.7"/><circle class="fill" cx="19" cy="12" r="1.7"/>',
    add: '<path d="M4 6h16M4 12h9M4 18h9M18 11v8M14 15h8"/>',
    heart: '<path d="M12 20s-7-4.5-9-9a4.8 4.8 0 0 1 9-3 4.8 4.8 0 0 1 9 3c-2 4.5-9 9-9 9z"/>',
    person: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
    out: '<path d="M5 12h14"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="3"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    again: '<path d="M4 12a8 8 0 0 1 14-5.3L20 9M20 4v5h-5M20 12a8 8 0 0 1-14 5.3L4 15M4 20v-5h5"/>',
    link: '<path d="M14 4h6v6M20 4l-9 9M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
    more: '<path d="m6 14 6-6 6 6"/>', less: '<path d="m6 10 6 6 6-6"/>',
    back: '<path d="m15 5-7 7 7 7"/>', next: '<path d="m9 5 7 7-7 7"/>',
    disc: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    down: '<path d="M12 4v11m0 0 4.5-4.5M12 15l-4.5-4.5M5 20h14"/>',
    spark: '<path d="M12 4q1.4 6.6 8 8-6.6 1.4-8 8-1.4-6.6-8-8 6.6-1.4 8-8z"/>',
    file: '<path d="M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M14 3v5h5"/>',
    words: '<path d="M4 6h16M4 11h10M4 16h7"/><path d="M18 13q.7 3.3 4 4-3.3.7-4 4-.7-3.3-4-4 3.3-.7 4-4z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    bin: '<path d="M5 7h14M10 7V4.5h4V7M7 7l1 13h8l1-13"/>',
    play: '<path class="fill" d="M7.5 4.8v14.4L19 12z"/>', pause: '<path d="M8.5 5.5v13M15.5 5.5v13"/>',
    after: '<path d="M4 6h16M4 12h10M4 18h7"/><path class="fill" d="M17 13.5v7l5-3.5z"/>',
    orbit: '<circle cx="12" cy="12" r="4"/><path d="M15.7 9.6c3.3-.6 5.5-.3 5.800.7.4 1.400-3.500 3.600-8.700 5S3 16.500 2.600 15.100c-.3-1 1.700-2.500 4.900-3.800"/>',
    shuffle: '<path d="M4 7h3.200c1.300 0 2.500.700 3.200 1.800l3.200 6.400A3.600 3.600 0 0 0 16.800 17H20M4 17h3.200c1.300 0 2.500-.700 3.200-1.800M13.600 8.800A3.600 3.600 0 0 1 16.800 7H20M17.500 4.500 20 7l-2.500 2.500M17.500 14.500 20 17l-2.500 2.500"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  };
  const icon = (n) => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">${PATHS[n] || ""}</svg>`;
  const dlg = () => document.getElementById("menuDlg");
  const phone = () => matchMedia("(max-width: 767px)").matches;

  function open(opener, m) {
    const d = dlg(); if (!d) return;
    const groups = [[]];
    m.items.forEach((it, i) => { if (it) groups[groups.length - 1].push([it, i]); else groups.push([]); });
    d.setAttribute("aria-label", m.title || "Menu");
    d.innerHTML = `<div class="menuhead" aria-hidden="true">${m.cover ? `<img class="cover" alt="" src="${h(m.cover)}">` : ""}<div class="what"><b>${h(m.title)}</b><span>${h(m.sub)}</span></div></div>
      <div role="menu" aria-label="${h(m.title || "Menu")}">${groups.filter((g) => g.length).map((g) => `<div role="group">${g.map(([it, i]) =>
        `<button type="button" tabindex="-1" data-i="${i}" ${it.on == null ? 'role="menuitem"' : `role="menuitemcheckbox" aria-checked="${!!it.on}"`}>${icon(it.icon)}<span>${h(it.label)}</span>${it.on ? icon("check") : ""}</button>`).join("")}</div>`).join("")}</div>`;
    const bs = [...d.querySelectorAll("button")];
    bs.forEach((b) => { b.onclick = () => { d.close(); m.items[+b.dataset.i].run(); }; });
    d.onkeydown = (e) => {
      const i = bs.indexOf(document.activeElement), to = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: -1 }[e.key];
      if (e.key === "Tab") { e.preventDefault(); d.close(); return; }
      if (to == null) return;
      e.preventDefault(); bs[(to + bs.length) % bs.length].focus();
    };
    if (opener && !m.at) opener.setAttribute("aria-expanded", "true");       // a right click opens it at the pointer: the dots weren't pressed
    // focus goes back to the dots unless what was chosen moved it somewhere else
    d.onclose = () => { if (opener) opener.setAttribute("aria-expanded", "false"); if (opener && document.contains(opener) && (document.activeElement === document.body || d.contains(document.activeElement))) opener.focus({ preventScroll: true }); };
    if (d.open) d.close();
    d.showModal();
    if (!phone()) {
      const r = opener ? opener.getBoundingClientRect() : { right: 0, bottom: 0, top: 0 }, w = d.offsetWidth, t = d.offsetHeight, pad = 8;
      let x = m.at ? m.at.x : r.right - w, y = m.at ? m.at.y : r.bottom + 4;
      if (y + t > innerHeight - pad) y = Math.max(pad, (m.at ? m.at.y : r.top - 4) - t);
      x = Math.max(pad, Math.min(x, innerWidth - w - pad));
      d.style.setProperty("--x", x + "px"); d.style.setProperty("--y", y + "px");
    }
    if (bs[0]) bs[0].focus();
  }

  // Rows that have a menu: <li data-menu> with a .dots button inside. Their list says what is in it: SonoMenu.rows(root, (li) => m).
  // A phone that doesn't send contextmenu on a long press (iPhone) gets it from a timer; moving the finger is scrolling, not pressing.
  function rows(root, of) {
    const show = (li, at) => { const m = of(li); if (m) open(li.querySelector(".dots"), Object.assign({ at }, m)); };
    root.addEventListener("click", (e) => { const b = e.target.closest(".dots"), li = b && b.closest("[data-menu]"); if (li) show(li); });
    root.addEventListener("contextmenu", (e) => {
      const li = e.target.closest("[data-menu]"); if (!li || e.target.closest("a, input")) return;
      e.preventDefault(); clearTimeout(press.t); if (!dlg().open) show(li, e.clientX || e.clientY ? { x: e.clientX, y: e.clientY } : null);
    });
    const press = { t: 0, x: 0, y: 0 };
    root.addEventListener("touchstart", (e) => {
      const li = e.target.closest("[data-menu]"); clearTimeout(press.t);
      if (!li || e.touches.length > 1 || e.target.closest(".dots, .heart")) return;
      press.x = e.touches[0].clientX; press.y = e.touches[0].clientY;
      press.t = setTimeout(() => { press.held = true; if (!dlg().open) show(li, { x: press.x, y: press.y }); }, 500);
    }, { passive: true });
    root.addEventListener("touchmove", (e) => { const t = e.touches[0]; if (Math.hypot(t.clientX - press.x, t.clientY - press.y) > 10) clearTimeout(press.t); }, { passive: true });
    // the finger that opened the menu lifts over it: that isn't a press on what is under it
    root.addEventListener("touchend", (e) => { clearTimeout(press.t); if (press.held) { press.held = false; e.preventDefault(); } });
    root.addEventListener("touchcancel", () => { clearTimeout(press.t); press.held = false; });
  }
  window.SonoMenu = { open, rows, icon };
})();
