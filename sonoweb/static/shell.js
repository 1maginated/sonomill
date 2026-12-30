// shell.js - the side list on a computer (30 Dec 2026, roadmap 79): the four places, every playlist and mix, and who is signed in. On a
// phone the same places are the tab bar and the rest of this isn't shown (shell.css). Also the one Add music menu, which the side list
// and the Library page both open. Rows open a list's own page through mixes.js (data-mix).
"use strict";
(() => {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const el = (id) => document.getElementById(id), L = () => window.SonoLibrary;
  const roomy = matchMedia("(min-width: 1200px)");
  const KEY = "sono.side";                                  // about the screen, not the person: kept in this browser
  let open = null, now = "", can = {};                      // open: chosen since the page was opened on a narrow window

  function kept() { try { return localStorage.getItem(KEY) !== "fold"; } catch (e) { return true; } }
  // A wide window remembers the choice. A narrow one starts folded each time, so the page itself has room
  const folded = () => (roomy.matches ? !kept() : open !== true);
  function fold() {
    const f = folded(), b = el("foldBtn"), say = f ? "Unfold the side list" : "Fold the side list";
    document.documentElement.dataset.side = f ? "fold" : "open";
    b.setAttribute("aria-expanded", String(!f)); b.setAttribute("aria-label", say); b.title = say;
    names(f);
    if (typeof movePill === "function") movePill();
  }
  // Folded, a place or a list is only its picture: its name is there for the mouse. Screen readers have the words either way
  function names(f) {
    document.querySelectorAll("#nav .tab").forEach((t) => { t.title = f ? t.querySelector("span").textContent : ""; });
    document.querySelectorAll("#sideUl [data-mix]").forEach((t) => { t.title = f ? t.dataset.name : ""; });
  }
  el("foldBtn").addEventListener("click", () => {
    const f = !folded();
    if (roomy.matches) { try { localStorage.setItem(KEY, f ? "fold" : "open"); } catch (e) { /* it lasts until the page is closed */ } }
    else open = !f;
    fold();
  });
  roomy.addEventListener("change", () => { open = null; fold(); });

  function row(p, sources) {
    const s = L().sourceOf(p, sources), name = L().nameOf(p), left = s && s.state === "ok" && s.songs != null && s.downloaded != null && s.songs > s.downloaded;
    const inner = `${L().cover(p.cover)}<span class="what"><b>${h(name)}</b><span>${L().what(p)}, ${L().songs(p.songs)}</span></span>${s
      ? `<span class="dot ${left ? "warn" : h(s.state)}" aria-hidden="true"></span>` : ""}`;
    return p.id ? `<li><button type="button" class="sidelist" data-mix="${h(p.id)}" data-name="${h(name)}">${inner}</button></li>` : "";
  }
  function mark() {
    document.querySelectorAll("#sideUl [data-mix]").forEach((b) => { if (b.dataset.mix === now) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  }

  window.SonoShell = {
    // app.js: somebody is signed in and past the first steps, so the places are on the page; id = the list that is open
    at(on, id) { document.body.classList.toggle("sided", on); now = id || ""; mark(); if (on) fold(); },
    who(user) {
      el("sideName").textContent = user.name;
      el("sideAvatar").textContent = String(user.name || "?").trim().charAt(0).toUpperCase();
      el("sideLists").hidden = !user.listener;
    },
    // home.js: the lists, the source playlists they follow, and which ways to add music this server has
    lists(d) {
      can = { link: !!d.self_sources, file: !!d.playlist_files };
      const ul = el("sideUl"), m = d.mixes; if (!ul || !L()) return;
      const y = ul.scrollTop;
      ul.innerHTML = Array.isArray(m) ? (m.length ? L().sorted(m).map((p) => row(p, d.sources)).join("") : `<li class="muted small sidenone">Your mixes appear after your first few days of listening.</li>`)
        : m && m.loading ? `<li>${typeof skel === "function" ? skel(4) : ""}</li>` : `<li class="muted small sidenone">Your playlists are unavailable right now.</li>`;
      ul.scrollTop = y;
      mark(); names(folded());
    },
    // how many new songs wait for a yes or a no: the number on Library
    count(n) {
      const b = el("libCount"); if (!b) return;
      b.hidden = !n; b.innerHTML = n ? `${n > 99 ? "99+" : n}<span class="sr"> new ${n === 1 ? "song" : "songs"} to try</span>` : "";
      if (typeof movePill === "function") movePill();
    },
  };

  function to(view, sel) {
    show(view, { focus: !sel });
    const x = sel && document.querySelector(sel); if (!x) return;
    const d = x.closest("details"); if (d) d.open = true;
    x.scrollIntoView({ block: "center" }); x.focus({ preventScroll: true });
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("[data-addmusic]"); if (!b) return;
    const items = [{ icon: "search", label: "Find or request a song", run: () => show("find") }];
    if (can.link) items.push({ icon: "link", label: "Add a playlist by its link", run: () => to("sources", "#srcForm [name=link]") });
    if (can.file) items.push({ icon: "file", label: "Add playlists from a file", run: () => to("sources", "#srcFile summary") });
    if (window.SonoBox && window.SonoBox.on) items.push({ icon: "words", label: "Describe a playlist", run: () => to("describe", "#boxQ") });
    window.SonoMenu.open(b, { title: "Add music", sub: "", cover: "", items });
  });
  if (typeof ME !== "undefined" && ME) window.SonoShell.who(ME.user);       // app.js was ready before this file
  if (!el("nav").hidden) window.SonoShell.at(true, typeof AT === "string" ? AT : "");
})();
