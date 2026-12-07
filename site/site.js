/* Sonomill site: switches table, install tabs, cover slider, theme, and the GSAP motion.
   Motion rules (docs/HOW-WE-BUILD.md): one hero timeline, reveals that run once, nothing loops,
   prefers-reduced-motion turns all of it off. Without GSAP the page is complete and static. */
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement;

  // leaning headings: skew each word on its own baseline, so wrapped lines stay aligned
  $$(".lean").forEach(el => {
    if (el.children.length) return;
    el.innerHTML = el.textContent.split(/(\s+)/).map(t => /^\s+$/.test(t) ? t : `<span class="w">${t}</span>`).join("");
    el.classList.add("split");
  });

  // switches table (one source of truth for the rows)
  const rows = [
    ["Playlist sync", 1, "Nothing extra"],
    ["Tag cleanup and covers", 1, "Nothing extra"],
    ["Daily mixes", 1, "Listening history"],
    ["Lyrics sidecars", 1, "LRCLIB and lyrics.ovh"],
    ["Listener page and song requests", 1, "Navidrome logins"],
    ["SoundCloud and Bandcamp sources", 1, "yt-dlp"],
    ["Weekly Discovery", 1, "yt-dlp"],
    ["Taste layer (short and long term)", 0, "A switch; nothing to download"],
    ["Auto-promote out of quarantine", 0, "A switch: matched or all"],
    ["Genre tagging and playlist names", 0, "A local model (LM Studio, Ollama, or a second PC)"],
    ["Playlist box", 0, "AudioMuse-AI in Docker"],
    ["Exact plays and skips", 0, "The Navidrome plugin"]];
  const sw = $("#sw");
  if (sw) sw.innerHTML = rows.map(([f, on, n]) =>
    `<tr><td data-l="Feature">${f}</td><td data-l="Out of the box" class="on ${on ? "y" : "n"}">${on ? "On" : "Off"}</td><td data-l="Needs">${n}</td></tr>`).join("");

  // install tabs (arrow keys move between tabs)
  const tabs = $$("[role=tab]");
  const pick = t => tabs.forEach(b => {
    const on = b === t;
    b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1;
    $("#" + b.getAttribute("aria-controls")).hidden = !on;
  });
  tabs.forEach((b, i) => {
    b.addEventListener("click", () => pick(b));
    b.addEventListener("keydown", e => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const n = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
      n.focus(); pick(n);
    });
  });

  // theme: follows the system until the visitor picks one
  const tbtn = $("#theme");
  const sys = matchMedia("(prefers-color-scheme: dark)");
  const dark = () => root.dataset.theme ? root.dataset.theme === "dark" : sys.matches;
  const label = () => tbtn && tbtn.setAttribute("aria-label", dark() ? "Switch to light theme" : "Switch to dark theme");
  label();
  if (tbtn) tbtn.addEventListener("click", () => {
    root.dataset.theme = dark() ? "light" : "dark";
    try { localStorage.setItem("sm-theme", root.dataset.theme); } catch (e) { /* private mode */ }
    label();
  });
  sys.addEventListener("change", label);

  // cover slider: a native range input carries keyboard and screen reader use
  const cmp = $("#cmp");
  if (cmp) {
    const r = $("input", cmp);
    r.addEventListener("input", () => cmp.style.setProperty("--x", r.value + "%"));
  }

  // karaoke line: fills word by word once when seen, and again on request
  const words = $$("#karaoke span"), again = $("#again");
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (!window.gsap || !window.ScrollTrigger || calm) {
    const k = $("#karaoke"); if (k) k.parentElement.classList.add("no-k");
    if (again) again.hidden = true;
    return;
  }
  root.classList.add("motion");
  gsap.registerPlugin(ScrollTrigger);

  const sing = () => gsap.fromTo(words, { "--k": "0%" }, { "--k": "100%", duration: .32, ease: "none", stagger: .32, overwrite: true });
  if (again) again.addEventListener("click", sing);

  const mm = gsap.matchMedia();
  mm.add("(prefers-reduced-motion: no-preference)", () => {
    // hero: type presses in, the sun rises, the orbit draws, the note settles, the sparkle lands
        gsap.timeline({ defaults: { ease: "power4.out" } })
      .from(".hero h1 .ln > span", { yPercent: 105, duration: .9, stagger: .09 })
      .from(".sun", { scale: .4, autoAlpha: 0, duration: 1.1, ease: "expo.out" }, .1)
      .fromTo(".orbit ellipse", { strokeDasharray: "0 1" }, { strokeDasharray: "1 0", duration: 1.3, ease: "power2.inOut" }, .35)
      .from(".bigmark .nt", { rotation: 2, svgOrigin: "48 88", autoAlpha: 0, y: 10, duration: .9, ease: "back.out(2)" }, .45)
      .from(".bigmark .spark", { scale: .6, autoAlpha: 0, duration: .3, ease: "back.out(3)" }, 1.1)
      .from(".tate", { autoAlpha: 0, y: -16, duration: .6 }, .7)
      .fromTo(".hero [data-rise]", { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: .7, stagger: .08 }, .55);

    // the mill: the belt runs once as the strip comes into view, stations land in order
    const across = matchMedia("(min-width: 900px)").matches;
        gsap.timeline({ scrollTrigger: { trigger: ".strip", start: "top 78%", once: true } })
      .from(".belt", { [across ? "scaleX" : "scaleY"]: 0, duration: 1, ease: "power2.inOut" })
      .fromTo(".strip li", { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: .5, stagger: .1, ease: "power3.out" }, .1);

    // panels and screens: a quiet ink-in, once
    ScrollTrigger.batch(".bento [data-rise], .shots [data-rise]", {
      start: "top 88%", once: true,
      onEnter: els => gsap.fromTo(els, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: .6, stagger: .08, ease: "power3.out" })
    });
    ScrollTrigger.create({ trigger: "#karaoke", start: "top 80%", once: true, onEnter: sing });
  });
  // a keyboard user who tabs into a panel before it was revealed sees it at once
  document.addEventListener("focusin", e => {
    const el = e.target.closest("[data-rise]");
    if (el && getComputedStyle(el).opacity !== "1") gsap.to(el, { opacity: 1, y: 0, duration: .2, overwrite: true });
  });
  if (document.fonts) document.fonts.ready.then(() => ScrollTrigger.refresh());
})();
