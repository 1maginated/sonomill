// Theme switch for the guide pages; same stored choice ("sm-theme") as the home page.
(() => {
  const root = document.documentElement, btn = document.getElementById("theme");
  const sys = matchMedia("(prefers-color-scheme: dark)");
  const dark = () => root.dataset.theme ? root.dataset.theme === "dark" : sys.matches;
  const label = () => btn && btn.setAttribute("aria-label", dark() ? "Switch to light theme" : "Switch to dark theme");
  label();
  if (btn) btn.addEventListener("click", () => {
    root.dataset.theme = dark() ? "light" : "dark";
    try { localStorage.setItem("sm-theme", root.dataset.theme); } catch (e) { /* private mode */ }
    label();
  });
  sys.addEventListener("change", label);
})();
