// playerwords.js - the words of the song in the full view, moving along with it (1 Jan 2027, roadmap 79i). Fetched with the player only.
// Where they come from: sonoweb/wordsweb.py. playerview.js says when the full view opens and makes room for them.
//
// The line that is sung is lit and stays a little above the middle. Who scrolls reads on in peace, and after a few seconds without a
// touch the words follow the song again. A press on a line jumps to it. Where nobody sings, three dots fill up until the next line.
// Words without times stand still and say so. With calm motion the lines are lit all the same, but they jump instead of gliding.
"use strict";
(() => {
  const P = window.SonoPlayer, g = () => P.get();
  const EARLY = .2, LEAVE = 5000, AHEAD = 20;                       // s a line is lit before it is sung; ms after the last touch; s before the end the next song's words are fetched
  const INTRO = 5, EMPTY = 4, SILENT = 6;                           // s without words that are worth the dots: before the first line, at an empty line, after a line that must be over
  const box = document.createElement("section");
  box.className = "pllyr"; box.tabIndex = 0; box.setAttribute("aria-label", "Words of the song");
  const known = new Map();                                          // song id: {items, synced, ai}, or null while there are none
  let wish = false, open = false, shown = "", items = [], at = -1, free = 0, timer = 0, changed = () => {}, asked = false;
  try { wish = localStorage.getItem("sono.words") === "1"; } catch (e) { /* not kept */ }

  // ------------------------------------------------------------------------------------------ lines and breaks
  // how long a line takes to sing, more or less: only to know that a long silence after it is one
  const sung = (text) => Math.min(8, Math.max(3, text.split(/\s+/).length * .5));
  // [{at, end, text}], text "" = nobody sings until end
  function build(lines) {
    const out = [], first = lines.find((l) => l.text);
    if (first && first.at >= INTRO) out.push({ at: 0, end: first.at, text: "" });
    lines.forEach((l, i) => {
      if (first && l.at < first.at) return;
      const next = lines.slice(i + 1).find((n) => n.text), end = next ? next.at : Infinity;
      if (!l.text) { if (next && end - l.at >= EMPTY && (!out.length || out.at(-1).text)) out.push({ at: l.at, end, text: "" }); return; }
      out.push({ at: l.at, end, text: l.text });
      const over = l.at + sung(l.text);
      if (next && lines[i + 1] === next && end - over >= SILENT) out.push({ at: over, end, text: "" });
    });
    return out;
  }
  const find = (list, t) => list.findLastIndex((x) => x.at <= t);

  async function fetchWords(s) {
    if (known.has(s.id)) return known.get(s.id);
    const d = await api("/api/play/words/" + encodeURIComponent(s.id));
    const w = d.lines.length ? { synced: d.synced, ai: d.ai, items: d.synced ? build(d.lines) : d.lines } : null;
    if (known.size > 60) known.delete(known.keys().next().value);
    known.set(s.id, w); return w;
  }

  // ------------------------------------------------------------------------------------------ on the page
  async function load() {
    const s = g().now, mine = s ? s.id : ""; if (!open || !s) return;
    if (mine === shown) return changed();
    let w = null;
    try { w = await fetchWords(s); } catch (e) { if (asked) toast(e.message); asked = false; return; }        // asked again with the next press, or the next song
    if (!open || !g().now || g().now.id !== mine) return;
    shown = mine; items = w && w.synced ? w.items : []; at = -1; free = 0;
    box.classList.toggle("plstill", !!w && !w.synced);
    const note = w && [w.ai ? "Written down by AI from the singing, so some of it can be wrong." : "", w.synced ? "" : "These words have no times, so they don't move along."].filter(Boolean).join(" ");
    box.innerHTML = !w ? "" : `${note ? `<p class="small">${note}</p>` : ""}${w.synced
      ? `<ol>${items.map((x, i) => `<li><button type="button" data-line="${i}"${x.text ? "" : ' class="plgap" aria-label="No words here"'}>${x.text ? esc(x.text) : "<i></i><i></i><i></i>"}</button></li>`).join("")}</ol>`
      : w.items.map((x) => x.text ? esc(x.text) + "<br>" : "<br>").join("")}`;
    box.scrollTop = 0;
    if (asked && !w) toast("There are no words for this song."); asked = false;
    changed(); follow(true);
  }
  // lights the line of this moment. now: without gliding there
  function follow(now = false) {
    clearTimeout(timer); if (!open || !items.length || !showing()) return;
    const st = g(), t = P.clock() + EARLY, i = find(items, t), x = items[i], rows = box.querySelectorAll("[data-line]");
    if (i !== at) {
      if (rows[at]) { rows[at].removeAttribute("aria-current"); }
      at = i; if (rows[i]) rows[i].setAttribute("aria-current", "true");
    }
    if (x && !x.text) rows[i].style.setProperty("--f", Math.min(1, (t - x.at) / (x.end - x.at)).toFixed(3));
    if (Date.now() > free && (now || i !== follow.at || free)) { free = 0; follow.at = i; centre(rows[Math.max(0, i)], now); }
    if (!st.playing || st.busy) return;
    const next = items[i + 1], wait = next ? (next.at - t) * 1000 / st.rate : 1000;                    // the player's own clock ticks four times a second: too coarse for a line
    if (wait < 400) timer = setTimeout(follow, Math.max(20, wait));
  }
  function centre(row, now) {
    if (!row) return;
    const top = row.offsetTop - box.clientHeight * .36 + row.offsetHeight / 2;
    box.scrollTo({ top, behavior: now === true || calm() ? "auto" : "smooth" });
  }
  const leave = () => { free = Date.now() + LEAVE; };               // the listener scrolls: the words wait
  for (const what of ["wheel", "touchmove"]) box.addEventListener(what, leave, { passive: true });
  box.addEventListener("keydown", (e) => { if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", "Tab"].includes(e.key)) leave(); });
  box.addEventListener("click", (e) => {
    const b = e.target.closest("[data-line]"); if (!b) return;
    free = 0; follow.at = -2; P.seek(items[+b.dataset.line].at); follow();
  });

  const showing = () => wish && open && !!shown && !!g().now && g().now.id === shown && !!known.get(shown);
  // has: true or false once it is known whether this song has words, null before
  const has = () => { const s = g().now; return s && known.has(s.id) ? !!known.get(s.id) : null; };
  P.on((what) => {
    if (what === "song") { clearTimeout(timer); load(); }
    else if (what === "time") {
      follow(); const st = g(), n = [...st.next, ...st.list, ...st.station][0];
      if (showing() && n && st.length - st.at < AHEAD && !known.has(n.id)) ahead(n);
    } else if (what === "state") follow();
  });
  let fetching = "";
  function ahead(s) { if (fetching === s.id) return; fetching = s.id; fetchWords(s).catch(() => {}); }        // once; the song itself asks again

  window.SonoPlayerWords = {
    box, showing, has, wish: () => wish, _build: build, _find: find,
    wire(f) { changed = f; },
    // the full view opened or closed
    full(on) { open = on; if (on) load(); else clearTimeout(timer); },
    turn(on) { wish = on; try { localStorage.setItem("sono.words", on ? "1" : ""); } catch (e) { /* not kept */ } asked = on; follow.at = -2; if (on && shown !== (g().now || {}).id) load(); else { asked = false; changed(); follow(true); } },
    follow,
  };
})();
