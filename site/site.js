/* Sonomill site: switches, install tabs, theme, the demo player, the feature preview, the mix coverflow, glass light and
   refraction, and the GSAP scroll motion.
   Motion rules: motion answers scroll or the pointer and never loops on its own. prefers-reduced-motion turns it all off,
   and without GSAP the page is complete and still. */
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const hover = matchMedia("(hover: hover) and (pointer: fine)").matches;
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

  // leaning headings: skew each word on its own baseline, so wrapped lines stay aligned
  $$(".lean").forEach(el => {
    if (el.children.length) return;
    // 11 Dec 2026 (code scanning alert 6): built from text nodes, so a heading's text is never read back as HTML
    const parts = el.textContent.split(/(\s+)/).filter(t => t !== "");
    el.replaceChildren(...parts.map(t => {
      if (/^\s+$/.test(t)) return document.createTextNode(t);
      const w = document.createElement("span");
      w.className = "w";
      w.textContent = t;
      return w;
    }));
  });

  // switches: the Admin tab's list, as a new install starts (one source of truth for the rows)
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
  if (sw) sw.innerHTML = rows.map(([f, on, n], i) =>
    `<label class="glass" for="sw${i}"><b>${f}</b><small>${on ? "On" : "Off"} at install. Needs: ${n}</small><input type="checkbox" role="switch" id="sw${i}"${on ? " checked" : ""}></label>`).join("");

  // install tabs (arrow keys move between tabs) and the copy button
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
  const copy = $("#copy");
  if (copy) {
    if (!navigator.clipboard) copy.hidden = true;
    copy.addEventListener("click", () => {
      const pre = $("[role=tabpanel]:not([hidden]) pre");
      const text = pre.textContent.split("\n").map(l => l.replace(/\s+#.*$/, "")).filter(l => l.trim()).join("\n");
      navigator.clipboard.writeText(text).then(() => { copy.textContent = "Copied"; setTimeout(() => { copy.textContent = "Copy"; }, 1600); });
    });
  }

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

  // feature list: the sticky preview shows the item in the middle of the screen (wide screens)
  const flist = $("#flist"), preview = $("#preview");
  if (flist && preview) {
    const items = $$(":scope > li", flist);
    items.forEach(li => { const pv = $(".pv", li); if (pv) preview.appendChild(pv.cloneNode(true)); });
    const pvs = $$(".pv", preview);
    const show = i => { items.forEach((li, j) => li.classList.toggle("on", j === i)); pvs.forEach((p, j) => p.classList.toggle("on", j === i)); };
    show(0);
    // the panel is as tall as its tallest card, so short cards don't sit in an empty box
    const fit = () => { const h = Math.max(...pvs.map(p => p.offsetHeight)); if (h) preview.style.setProperty("--pvh", (h + 28) + "px"); };
    fit(); addEventListener("resize", fit); if (document.fonts) document.fonts.ready.then(fit);
    const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) show(items.indexOf(e.target)); }),
      { rootMargin: "-45% 0px -45% 0px" });
    items.forEach(li => io.observe(li));
  }

  // pointer light: the sheen on a glass panel follows the pointer; the player and phone tilt toward it
  if (hover && !calm) {
    $$(".glass").forEach(el => el.addEventListener("pointermove", e => {
      const r = el.getBoundingClientRect();
      el.style.setProperty("--mx", ((e.clientX - r.left) / r.width * 100).toFixed(1) + "%");
      el.style.setProperty("--my", ((e.clientY - r.top) / r.height * 100).toFixed(1) + "%");
    }));
    $$("[data-tilt]").forEach(el => {
      const box = el.parentElement;
      box.addEventListener("pointermove", e => {
        const r = box.getBoundingClientRect();
        const x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
        el.style.setProperty("--ry", (x * 22).toFixed(2) + "deg");
        el.style.setProperty("--rx", (-y * 16).toFixed(2) + "deg");
      });
      box.addEventListener("pointerleave", () => { el.style.removeProperty("--ry"); el.style.removeProperty("--rx"); });
    });
  }

  // edge refraction (Chromium only): the dashboard's refract.js method. An SVG displacement map inside backdrop-filter bends
  // what is behind a panel near its rounded edge, like thick glass. Only the hero player and the phone get it.
  const chromium = (() => { try { const b = navigator.userAgentData && navigator.userAgentData.brands; return b ? b.some(x => /Chromium|Chrome|Edge/i.test(x.brand)) : false; } catch (e) { return false; } })();
  if (chromium && !matchMedia("(prefers-reduced-transparency: reduce)").matches) {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("aria-hidden", "true"); svg.style.cssText = "position:absolute;width:0;height:0;overflow:hidden";
    const defs = document.createElementNS(NS, "defs"); svg.appendChild(defs); document.body.appendChild(svg);
    const map = (w, h, radius, bevel) => {
      const k = Math.min(1, 320 / Math.max(w, h)), cw = Math.max(8, Math.round(w * k)), ch = Math.max(8, Math.round(h * k));
      const rr = Math.min(radius * k, cw / 2, ch / 2), bv = Math.max(2, bevel * k);
      const c = document.createElement("canvas"); c.width = cw; c.height = ch;
      const g = c.getContext("2d"), im = g.createImageData(cw, ch), d = im.data, hx = cw / 2 - rr, hy = ch / 2 - rr;
      for (let y = 0; y < ch; y++) for (let x = 0; x < cw; x++) {
        const px = x + .5 - cw / 2, py = y + .5 - ch / 2, qx = Math.abs(px) - hx, qy = Math.abs(py) - hy;
        const ox = Math.max(qx, 0), oy = Math.max(qy, 0), len = Math.hypot(ox, oy);
        const depth = -(len + Math.min(Math.max(qx, qy), 0) - rr);
        let nx, ny;
        if (len > 0) { nx = Math.sign(px) * ox / len; ny = Math.sign(py) * oy / len; }
        else if (qx > qy) { nx = Math.sign(px) || 1; ny = 0; } else { nx = 0; ny = Math.sign(py) || 1; }
        const t = clamp(1 - depth / bv, 0, 1), s = t * t, i = (y * cw + x) * 4;
        d[i] = Math.round(128 - 127 * nx * s); d[i + 1] = Math.round(128 - 127 * ny * s); d[i + 2] = 128; d[i + 3] = 255;
      }
      g.putImageData(im, 0, 0); return c.toDataURL("image/png");
    };
    $$(".lens").forEach((el, n) => {
      const f = document.createElementNS(NS, "filter"), img = document.createElementNS(NS, "feImage"), disp = document.createElementNS(NS, "feDisplacementMap");
      f.id = "lens" + n; f.setAttribute("x", "0"); f.setAttribute("y", "0"); f.setAttribute("width", "100%"); f.setAttribute("height", "100%");
      f.setAttribute("color-interpolation-filters", "sRGB");
      img.setAttribute("preserveAspectRatio", "none"); img.setAttribute("result", "m");
      disp.setAttribute("in", "SourceGraphic"); disp.setAttribute("in2", "m"); disp.setAttribute("scale", "40");
      disp.setAttribute("xChannelSelector", "R"); disp.setAttribute("yChannelSelector", "G");
      f.append(img, disp); defs.appendChild(f);
      let last = "";
      const draw = () => {
        const w = el.offsetWidth, h = el.offsetHeight, key = w + "x" + h;
        if (w < 24 || h < 24 || key === last) return; last = key;
        img.setAttribute("href", map(w, h, parseFloat(getComputedStyle(el).borderTopLeftRadius) || 24, Math.min(34, Math.min(w, h) / 2.2)));
      };
      draw(); new ResizeObserver(draw).observe(el);
      el.style.setProperty("--refract", `url(#lens${n})`);
    });
    root.setAttribute("data-refract", "");
  }

  // the demo player: play runs the progress bar and steps through what Sonomill did overnight; the arrows step through them
  const player = $("#player"), pp = $("#pp"), lineEl = $("#line"), tnow = $("#tnow");
  const lines = [[62, "Daily Mix 2: 12 new songs"], [66, "Lyrics: synced for 38 songs"], [71, "Genre: Dub techno"], [77, "Backup: done at 2:30 AM"]];
  let cur = 1, timer = 0;
  const fmt = s => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
  const setLine = (i, sing) => {
    cur = (i + lines.length) % lines.length;
    const [t, words] = lines[cur];
    if (tnow) tnow.textContent = fmt(t);
    if (player) player.style.setProperty("--p", (t / 214).toFixed(3));
    lineEl.innerHTML = words.split(" ").map(w => `<span class="k">${w}</span>`).join(" ");
    const ks = $$(".k", lineEl);
    if (sing && window.gsap && !calm) gsap.fromTo(ks, { "--k": "0%" }, { "--k": "100%", duration: .28, ease: "none", stagger: .28 });
    else ks.forEach(k => k.style.setProperty("--k", "100%"));
  };
  const stop = () => { clearTimeout(timer); timer = 0; player.classList.remove("playing"); pp.setAttribute("aria-pressed", "false"); pp.setAttribute("aria-label", "Play the demo"); };
  const run = () => { setLine(cur + 1, true); timer = cur === lines.length - 1 ? setTimeout(stop, 2600) : setTimeout(run, 2600); };
  if (player && lineEl) {
    setLine(1, false);
    pp.addEventListener("click", () => {
      if (timer) return stop();
      player.classList.add("playing"); pp.setAttribute("aria-pressed", "true"); pp.setAttribute("aria-label", "Pause the demo");
      if (cur === lines.length - 1) cur = -1;
      run();
    });
    $("#prev").addEventListener("click", () => { stop(); setLine(cur - 1, true); });
    $("#next").addEventListener("click", () => { stop(); setLine(cur + 1, true); });
  }

  // coverflow: each mix turns toward the centre as you scroll the row
  const flow = $("#flow");
  if (flow) {
    const cards = $$("li", flow);
    const step = dir => flow.scrollBy({ left: dir * (cards[0].offsetWidth + 18), behavior: calm ? "auto" : "smooth" });
    $("#fprev").addEventListener("click", () => step(-1));
    $("#fnext").addEventListener("click", () => step(1));
    if (!calm) {
      let raf = 0;
      const bend = () => {
        raf = 0;
        const mid = flow.scrollLeft + flow.clientWidth / 2;
        cards.forEach(li => {
          const d = clamp((li.offsetLeft + li.offsetWidth / 2 - mid) / (li.offsetWidth + 18), -2.5, 2.5);
          li.style.setProperty("--fy", (-d * 24).toFixed(2) + "deg");
          li.style.setProperty("--fs", (1 - Math.min(Math.abs(d), 2.5) * .07).toFixed(3));
        });
      };
      const q = () => { if (!raf) raf = requestAnimationFrame(bend); };
      flow.addEventListener("scroll", q, { passive: true }); addEventListener("resize", q);
      flow.scrollLeft = (cards[1].offsetLeft + cards[1].offsetWidth / 2) - flow.clientWidth / 2;
      bend();
    }
  }

  // nav: mark the section in view
  const navs = $$(".links a[href^='#']");
  const secIo = new IntersectionObserver(es => es.forEach(e => {
    if (!e.isIntersecting) return;
    navs.forEach(a => a.classList.toggle("on", a.getAttribute("href") === "#" + e.target.id));
  }), { rootMargin: "-40% 0px -55% 0px" });
  navs.forEach(a => { const s = $(a.getAttribute("href")); if (s) secIo.observe(s); });

  if (!window.gsap || !window.ScrollTrigger || calm) { root.classList.add("still"); return; }
  root.classList.add("motion");
  gsap.registerPlugin(ScrollTrigger);
  const scene = $(".scene");
  const mm0 = gsap.matchMedia();

  // hero: type presses in, the sun rises, the ring spins up, the player floats in
  gsap.timeline({ defaults: { ease: "power4.out" } })
    .from(".hero h1 .ln > span", { yPercent: 105, duration: .9, stagger: .09 })
    .from(".orb", { scale: .5, autoAlpha: 0, duration: 1.4, ease: "expo.out" }, .05)
    .fromTo(scene, { "--ri": "-140deg" }, { "--ri": "0deg", duration: 2.2, ease: "expo.out" }, .1)
    .fromTo(".hero [data-rise]", { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: .8, stagger: .08 }, .45)
    .from(".floaty", { y: 20, autoAlpha: 0, scale: .9, duration: .7, stagger: .15, ease: "back.out(2)" }, 1);
  if (lineEl) gsap.delayedCall(1.2, () => setLine(1, true));

  // the scene drifts as you read: the sun travels across the page, the ring turns, the glows trade places
  // The sun stays on the side where the pictures are, so it never sits behind text; it swells, sinks and rises on the way.
  const drift = gsap.timeline({ scrollTrigger: { trigger: document.body, start: "top top", end: "bottom bottom", scrub: 1.2 } })
    .to(scene, { "--rz": "540deg", ease: "none", duration: 4 }, 0)
    .to(scene, { "--gx": "60%", "--gy": "4%", "--hx": "-12%", "--hy": "46%", ease: "sine.inOut", duration: 2 }, 0)
    .to(scene, { "--gx": "-6%", "--gy": "70%", "--hx": "72%", "--hy": "-6%", ease: "sine.inOut", duration: 2 }, 2);
  mm0.add("(min-width: 1000px)", () => {
    drift.to(scene, { "--sx": "80%", "--sy": "60%", "--ss": 1.25, ease: "sine.inOut", duration: 1 }, 0)
      .to(scene, { "--sx": "76%", "--sy": "34%", "--ss": .85, ease: "sine.inOut", duration: 1 }, 1)
      .to(scene, { "--sx": "74%", "--sy": "62%", "--ss": 1.05, ease: "sine.inOut", duration: 1 }, 2)
      .to(scene, { "--sx": "86%", "--sy": "30%", "--ss": .75, ease: "sine.inOut", duration: 1 }, 3);
  });
  if (hover) addEventListener("pointermove", e => {
    gsap.to(scene, { "--py": ((e.clientX / innerWidth - .5) * 14).toFixed(1) + "deg", "--px": ((.5 - e.clientY / innerHeight) * 10).toFixed(1) + "deg", duration: 1.2, ease: "power2.out", overwrite: "auto" });
  });

  const mm = gsap.matchMedia();
  // the story: pinned on wide screens, the cards assemble as you scroll and the steps light up in turn
  mm.add("(min-width: 1000px) and (min-height: 560px)", () => {
    const steps = $$("#steps li"), story = $(".story");
    story.classList.add("pin");
    // pin only if the text column fits on screen; otherwise the steps would be cut off while the page is locked
    if ($(".story .wrap > div").offsetHeight > innerHeight - 120) { story.classList.remove("pin"); return; }
    const tl = gsap.timeline({
      scrollTrigger: { trigger: ".story", start: "top top", end: "+=160%", pin: true, scrub: .8,
        onUpdate: s => { const i = Math.min(steps.length - 1, Math.floor(s.progress * steps.length * .999 + .15)); steps.forEach((li, j) => li.classList.toggle("on", j === i)); } }
    });
    tl.from(".vid", { rotateY: -18, rotateX: 8, y: 30, duration: 1, transformPerspective: 900 })
      .from("#crop", { opacity: 0, scale: 1.4, duration: .8 }, .4)
      .from("#tagc", { x: 80, y: 40, opacity: 0, rotateY: 20, transformPerspective: 900, duration: 1 }, 1.1)
      .from("#tagc dd", { opacity: 0, x: 12, stagger: .12, duration: .4 }, 1.5)
      .from("#libc", { y: 90, opacity: 0, rotateX: -14, transformPerspective: 900, duration: 1 }, 2.3)
      .from("#libc .trk.new", { height: 0, padding: 0, opacity: 0, duration: .5 }, 2.9)
      .to({}, { duration: .4 });
    return () => $(".story").classList.remove("pin");
  });
  mm.add("(max-width: 999px), (max-height: 559px)", () => {
    gsap.from("#crop", { opacity: 0, scale: 1.3, duration: .8, scrollTrigger: { trigger: ".vid", start: "top 70%", once: true } });
  });

  // screens: the deck lies back and stands up as it arrives
  gsap.fromTo("#tiltdeck", { "--sxr": "22deg", y: 40 }, { "--sxr": "0deg", y: 0, ease: "none", scrollTrigger: { trigger: ".deck", start: "top 95%", end: "top 35%", scrub: .6 } });

  // the phone turns a little as it passes
  gsap.fromTo(".phonewrap", { rotate: -3, y: 50 }, { rotate: 2, y: -30, ease: "none", scrollTrigger: { trigger: ".home", start: "top bottom", end: "bottom top", scrub: .8 } });

  // everything else marked data-rise: a quiet rise, once
  ScrollTrigger.batch("[data-rise]:not(.hero [data-rise])", {
    start: "top 90%", once: true,
    onEnter: els => gsap.fromTo(els, { opacity: 0, y: 30 }, { opacity: 1, y: 0, duration: .8, stagger: .08, ease: "power3.out" })
  });
  // a keyboard user who tabs into a panel before it was revealed sees it at once
  document.addEventListener("focusin", e => {
    const el = e.target.closest("[data-rise]");
    if (el && getComputedStyle(el).opacity !== "1") gsap.to(el, { opacity: 1, y: 0, duration: .2, overwrite: true });
  });
  if (document.fonts) document.fonts.ready.then(() => ScrollTrigger.refresh());
})();
