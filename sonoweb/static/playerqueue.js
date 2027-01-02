// playerqueue.js - what can be done with a song in the queue: another place by dragging, by the arrow keys or from its menu (1 Jan 2027,
// roadmap 79i). playerview.js draws the rows, player.js keeps the lists; this only moves them. Fetched with the player only.
//
// A mouse drags the whole row, a finger only the grip, so the list still scrolls. While a row is in the hand the others make room, and the
// queue isn't drawn again (busy), also when the next song begins meanwhile: what is moved is the song, not its number.
// A song goes anywhere in its own list, or into Up next. Nothing goes from Up next into a playlist or the station.
"use strict";
(() => {
  const P = window.SonoPlayer, g = () => P.get(), SORT = ["next", "list", "station"];
  const START = 5, EDGE = 56, AFTER = 24;                           // px: from a press to a drag; where the list scrolls by itself; below Up next, still part of it
  let box = null, redraw = () => {}, tell = () => {}, d = null;

  const songOf = (li) => (g()[li.dataset.l] || [])[+li.dataset.i];
  const plain = ({ id, title, artist, duration, cover, loved, starred }) => ({ id, title, artist, duration, cover, loved: loved ?? starred });
  const nameOf = (list, st = g()) => (list === "next" ? "Up next" : list === "list" && st.of ? st.of.name : "your station");

  // ------------------------------------------------------------------------------------------ the same two lines in every song's menu (mixes.js, Find, here)
  function after(s) {
    const go = (f, words) => () => { const first = !g().now; f(plain(s)); if (!first) toast(`${s.title} ${words}.`); };
    return [{ icon: "after", label: "Play next", run: go(P.playNext, "plays next") }, { icon: "add", label: "Add to Up next", run: go(P.playLast, "is in Up next") }];
  }
  const playlist = (s) => ({ icon: "plus", label: "Add to a playlist", run: () => window.SonoAddTo && window.SonoAddTo.open(s.id, s.title + (s.artist ? " - " + s.artist : "")) });

  // ------------------------------------------------------------------------------------------ one move, said and followed by the keyboard
  function put(from, song, to, before, follow) {
    if (!P.move(from, song, to, before)) return redraw();
    const l = g()[to], i = l.indexOf(song);
    tell(`${song.title}: ${i + 1} of ${l.length} in ${nameOf(to)}.`);
    const b = follow && box.querySelector(`li[data-l="${to}"][data-i="${i}"] .plgrip`);
    if (b) { b.focus({ preventScroll: true }); b.closest("li").scrollIntoView({ block: "nearest" }); }
  }
  // one place up or down. Above the first song of a playlist or the station stands the end of Up next
  function step(li, way) {
    const l = li.dataset.l, i = +li.dataset.i, all = g()[l], song = all[i]; if (!song) return;
    if (way < 0) { if (i) put(l, song, l, all[i - 1], true); else if (l !== "next") put(l, song, "next", null, true); }
    else if (i < all.length - 1) put(l, song, l, all[i + 2] || null, true);
  }

  function menu(li) {
    const s = songOf(li), l = li.dataset.l, i = +li.dataset.i, st = g(); if (!s) return null;
    const head = { title: s.title, sub: s.artist, cover: s.cover ? U("/api/cover/") + encodeURIComponent(s.cover) : "" };
    if (l === "past") return Object.assign(head, { items: [{ icon: "play", label: "Play again", run: () => P.replay(st.past.indexOf(s)) }, ...after(s), playlist(s)] });
    const items = [];
    if (l !== "next" || i) items.push({ icon: "after", label: "Play next", run: () => put(l, s, "next", st.next[0] || null, true) });
    if (l !== "next") items.push({ icon: "add", label: "Add to Up next", run: () => put(l, s, "next", null, true) });
    if (i || l !== "next") items.push({ icon: "more", label: "Move up", run: () => step(at(l, s) || li, -1) });
    if (i < st[l].length - 1) items.push({ icon: "less", label: "Move down", run: () => step(at(l, s) || li, 1) });
    items.push(playlist(s), null, { icon: "out", label: "Take out of the queue", run: () => { const n = g()[l].indexOf(s); if (n >= 0) P.take(l, n); } });
    return Object.assign(head, { items });
  }
  // the row a song has now: the lists may have moved on while its menu was open
  const at = (l, s) => box.querySelector(`li[data-l="${l}"][data-i="${g()[l].indexOf(s)}"]`);

  // ------------------------------------------------------------------------------------------ dragging
  // d: {li, id, y0, y: the pointer, live}; once it is live also song, from, h, grab, parts: everything that makes room, others: the rows it can stand between
  function measure() {
    d.top = d.li.offsetTop; d.h = d.li.offsetHeight; d.high = box.scrollHeight;
    d.parts = [...box.querySelectorAll(".plqrest :is(li[data-l], .plqh, p)")].filter((el) => el !== d.li && el.offsetHeight).map((el) => ({ el, top: el.offsetTop, dy: 0 }));
    for (const p of d.parts) p.low = p.top > d.top ? p.top - d.h : p.top;                    // where it stands without the row in the hand
    d.others = d.parts.filter((p) => p.el.dataset.l === d.from || p.el.dataset.l === "next");
  }
  function lift() {
    const song = songOf(d.li); if (!song) { d = null; return; }
    Object.assign(d, { live: true, song, from: d.li.dataset.l }); measure();
    d.grab = d.y0 - d.li.getBoundingClientRect().top;
    try { d.li.setPointerCapture(d.id); } catch (e) { /* let go already */ }
    d.li.classList.add("lift"); box.toggleAttribute("data-sorting", true);
    d.frame = requestAnimationFrame(roll);
  }
  function place() {
    if (box.scrollHeight !== d.high) { const was = d.parts; measure(); for (const p of was) p.el.style.transform = ""; }       // more of a long list was drawn
    const first = d.others[0], last = d.others.at(-1), y = d.y - box.getBoundingClientRect().top + box.scrollTop - d.grab;
    const top = Math.max(Math.min(first ? first.low : d.top, d.top) - 8, Math.min((last ? last.low + d.h : d.top) + 8, y));
    let j = 0; while (j < d.others.length && d.others[j].low + d.h / 2 < top) j++;
    const over = d.others[j - 1], under = d.others[j], list = (p) => p && p.el.dataset.l;
    // between the end of Up next and the list below it there is a heading: near the last row it is still Up next
    const up = list(over) === "next" && list(under) !== "next" && (d.from === "next" || top < over.low + d.h + AFTER);
    d.to = up ? "next" : list(under) || d.from; d.before = up || !under ? null : songOf(under.el);
    const gap = up || !under ? (over && (up || list(over) === d.to) ? over.low + d.h : d.top) : under.low;
    for (const p of d.parts) { const dy = p.low + (p.low >= gap ? d.h : 0) - p.top; if (dy !== p.dy) p.el.style.transform = (p.dy = dy) ? `translateY(${dy}px)` : ""; }
    d.li.style.transform = `translateY(${top - d.top}px)`;
  }
  // near the upper or lower edge the list goes on by itself, faster the nearer
  function roll() {
    if (!d || !d.live) return;
    const r = box.getBoundingClientRect(), up = r.top + EDGE - d.y, down = d.y - r.bottom + EDGE;
    if (up > 0) box.scrollTop -= Math.min(up, EDGE) / 5; else if (down > 0) box.scrollTop += Math.min(down, EDGE) / 5;
    place(); d.frame = requestAnimationFrame(roll);
  }
  function end(keep) {
    const was = d; d = null; if (!was || !was.live) return;
    cancelAnimationFrame(was.frame); box.removeAttribute("data-sorting");
    for (const p of was.parts) if (p.el.tagName !== "LI") p.el.style.transform = "";          // headings stay on the page; rows are drawn anew and glide from here
    const stop = (e) => { e.stopPropagation(); e.preventDefault(); };                         // letting go isn't a press on the song
    addEventListener("click", stop, { capture: true, once: true }); setTimeout(() => removeEventListener("click", stop, true), 50);
    if (keep && was.to && was.before !== was.song) put(was.from, was.song, was.to, was.before); else redraw();
  }

  function wire(box_, redraw_, tell_) {
    box = box_; redraw = redraw_; tell = tell_;
    box.addEventListener("pointerdown", (e) => {
      const li = !d && !e.button && e.isPrimary && e.target.closest("li[data-l]"); if (!li || !SORT.includes(li.dataset.l)) return;
      if (!e.target.closest(".plgrip") && (e.pointerType !== "mouse" || e.target.closest(".plrm"))) return;
      d = { li, id: e.pointerId, y0: e.clientY, y: e.clientY, live: false };
    });
    addEventListener("pointermove", (e) => { if (!d || e.pointerId !== d.id) return; d.y = e.clientY; if (!d.live && Math.abs(d.y - d.y0) > START) lift(); });
    addEventListener("pointerup", (e) => { if (d && e.pointerId === d.id) { if (d.live) { d.y = e.clientY; place(); } end(true); } });
    addEventListener("pointercancel", (e) => { if (d && e.pointerId === d.id) end(false); });
    addEventListener("keydown", (e) => { if (e.key === "Escape" && d && d.live) { e.stopPropagation(); e.preventDefault(); end(false); } }, true);
    box.addEventListener("dragstart", (e) => e.preventDefault());                             // the browser's own dragging of a picture
    box.addEventListener("keydown", (e) => {
      const way = { ArrowUp: -1, ArrowDown: 1 }[e.key], b = way && e.target.closest(".plgrip"); if (!b || e.altKey || e.ctrlKey || e.metaKey) return;
      e.preventDefault(); step(b.closest("li"), way);
    });
    window.SonoMenu.rows(box, menu);
  }
  window.SonoPlayerQueue = { wire, after, playlist, busy: () => !!(d && d.live) };
})();
