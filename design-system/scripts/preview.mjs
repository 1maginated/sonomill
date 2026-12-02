// Builds docs/preview.html from scripts/preview.jsx. Usage: node scripts/preview.mjs
import { build } from "esbuild";
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const out = join(here, ".preview-bundle.mjs");
await build({ entryPoints: [join(here, "preview.jsx")], bundle: true, format: "esm", platform: "node", outfile: out,
  jsx: "automatic", loader: { ".js": "jsx" }, external: ["react", "react-dom"], logLevel: "warning" });
const { render } = await import(out + "?" + Date.now());
writeFileSync(join(here, "..", "docs", "preview.html"), render());
console.log("wrote docs/preview.html");
