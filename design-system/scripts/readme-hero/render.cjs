// Records hero.html frame by frame and builds the README GIF with ffmpeg.
// Run from the repo root: node design-system/scripts/readme-hero/render.cjs [out.gif] [--stills]
// Needs Node with Playwright and ffmpeg on PATH.
const { chromium } = require("playwright");
const fs = require("fs"), path = require("path"), os = require("os"), { execFileSync } = require("child_process");

const FPS = 15, W = 960, H = 540, OUT_W = 800;
const out = path.resolve(process.argv.find((a, i) => i > 1 && a.endsWith(".gif")) || "docs/media/sonomill-hero.gif");
const stills = process.argv.includes("--stills");

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hero-"));
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: W, height: H } });
  await page.goto("file://" + path.join(__dirname, "hero.html"));
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
  const dur = await page.evaluate(() => window.DURATION);
  const n = Math.round(dur * FPS);
  for (let i = 0; i < n; i++) {
    await page.evaluate(t => window.frame(t), i / FPS);
    await page.screenshot({ path: path.join(tmp, `f${String(i).padStart(4, "0")}.png`) });
  }
  if (stills) for (const t of [2, 5, 9]) {
    await page.evaluate(t => window.frame(t), t);
    await page.screenshot({ path: out.replace(/\.gif$/, `-t${t}.png`) });
  }
  await browser.close();
  fs.mkdirSync(path.dirname(out), { recursive: true });
  const filter = `fps=${FPS},scale=${OUT_W}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];` +
    `[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle`;
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", path.join(tmp, "f%04d.png"),
    "-filter_complex", filter, "-loop", "0", out]);
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log(out, (fs.statSync(out).size / 1024).toFixed(0) + " KB", n + " frames");
})();
