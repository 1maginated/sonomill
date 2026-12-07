// Renders every component into docs/preview.html (static HTML, no JavaScript needed to view it).
// Build: node scripts/preview.mjs   (needs react, react-dom and esbuild installed somewhere on NODE_PATH)
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  Button, IconButton, Card, Pill, Chip, Badge, StatusDot, SegmentedControl, Input,
  Calm, Empty, Unavailable, Waiting, Toast, Modal, SectionHeading, Stat, Logo, Mark,
} from "../src/index.js";

const Plus = () => (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>);
const Note = () => (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M9 18V5l12-2v13" /><circle cx="6" cy="18" r="3" /><circle cx="18" cy="16" r="3" /></svg>);

const SW = [["--brand-night", "Night Port"], ["--brand-clay", "Clay"], ["--brand-kiln", "Kiln"], ["--brand-seal", "Seal"], ["--brand-rose-300", "Rose"], ["--brand-rose-200", "Light Rose"], ["--brand-paper-100", "Paper"], ["--brand-salt", "Salt"]];

function Sheet() {
  return (
    <div className="sm-root pv">
      <header className="pv-top">
        <Logo size={26} />
        <span className="muted">Sonomill design system · Codex</span>
      </header>

      <SectionHeading title="Colour" note="Warm monochrome first. Seal red is the live accent." />
      <div className="pv-sw">
        {SW.map(([v, n]) => (<div key={v}><i style={{ background: `var(${v})` }} /><b>{n}</b><code>{v}</code></div>))}
      </div>

      <SectionHeading title="Type" note="Manrope, one family" />
      <div className="card">
        <p style={{ font: "800 var(--fs-hero)/1 var(--font)", letterSpacing: "var(--track-display)", margin: 0 }}>Your playlists, milled.</p>
        <p style={{ font: "800 var(--fs-display)/1.1 var(--font)", letterSpacing: "var(--track-display)", margin: 0 }}>Display 40 / 800</p>
        <p style={{ font: "700 var(--fs-section)/24px var(--font)", margin: 0 }}>Section 18 / 700</p>
        <p style={{ font: "600 var(--fs-title)/20px var(--font)", margin: 0 }}>Card title 15 / 600</p>
        <p style={{ margin: 0 }}>Body 14 / 500. Every section says how old its data is and never shows a blank.</p>
        <p className="muted" style={{ fontSize: "var(--fs-caption)", margin: 0 }}>Caption 12, the smallest size allowed</p>
      </div>

      <SectionHeading title="Buttons and controls" />
      <div className="pv-row">
        <Button variant="primary">Save</Button>
        <Button>Cancel</Button>
        <Button variant="brand">Get Sonomill</Button>
        <Button size="sm" icon={<Plus />}>Add source</Button>
        <Button disabled>Disabled</Button>
        <IconButton label="Add"><Plus /></IconButton>
        <IconButton label="Add" variant="ink"><Plus /></IconButton>
      </div>
      <div className="pv-row">
        <SegmentedControl label="Library" value="tag" items={[{ value: "tag", label: "Tagging" }, { value: "cov", label: "Covers" }, { value: "nd", label: "Navidrome" }, { value: "talk", label: "Talk" }]} />
        <div style={{ width: 260 }}><Input search placeholder="Search songs" aria-label="Search songs" /></div>
      </div>
      <div className="pv-row">
        <Pill>Synced</Pill><Pill tone="warn">Check</Pill><Pill tone="bad">Failed</Pill>
        <Chip>Pop</Chip><Chip onClick={() => {}} pressed>Gym</Chip><Chip dim>Talk</Chip>
        <Badge>3</Badge><Badge outline>12</Badge>
        <StatusDot status="ok" /><StatusDot status="warn" /><StatusDot status="bad" /><StatusDot status="run" /><StatusDot status="off" />
      </div>

      <SectionHeading title="Cards and states" />
      <div className="pv-grid">
        <Card variant="dark" icon={<Note />} title="Today" summary="42 plays across 3 listeners" meta="updated 2 min ago">
          <div className="pv-stats"><Stat label="Plays" value="42" detail="8 more than yesterday" /><Stat label="New songs" value="17" /></div>
        </Card>
        <Card icon={<Note />} title="Library" summary="Tagging, covers and Navidrome" meta="updated just now" footer={<><StatusDot status="ok" /> All checks passed</>}>
          <Calm>Nothing needs you. 3,412 songs are tagged.</Calm>
          <Waiting label="Reading covers" seconds={6} />
        </Card>
        <Card title="Requests" summary="Songs listeners asked for">
          <Empty title="No requests yet">Listeners can ask for songs from Search.</Empty>
          <Unavailable what="Navidrome" reason="The server did not answer in 20 seconds." action={<Button size="sm">Retry</Button>} />
          <Calm tone="bad">2 downloads failed. Open To do.</Calm>
        </Card>
      </div>

      <div className="pv-row" style={{ alignItems: "flex-start" }}>
        <Modal inline title="Remove this source?" actions={<><Button>Keep</Button><Button variant="primary">Remove</Button></>}>
          Songs already in the library stay. New uploads stop arriving.
        </Modal>
        <Toast>Saved</Toast>
      </div>

      <SectionHeading title="Logo" note="Orbit-note mark + leaning Oswald wordmark" />
      <div className="pv-logos">
        <div className="pv-tile"><Logo size={32} /></div>
        <div className="pv-tile inv"><Logo size={32} /></div>
        <div className="pv-tile"><Logo size={32} variant="mono" /></div>
        <div className="pv-tile"><Mark size={72} title="Sonomill" /></div>
        <div className="pv-tile"><Mark size={24} title="Sonomill, small cut" /><Mark size={16} title="Sonomill, 16 px" /></div>
        <div className="pv-tile"><img src="../brand/app-icon.svg" width="88" height="88" alt="App icon" /><img src="../brand/app-icon-light.svg" width="88" height="88" alt="App icon, light" /></div>
      </div>
    </div>
  );
}

const CSS = `
body{margin:0;background:var(--surface-3)}
.pv{max-width:1120px;margin:0 auto;padding:32px 16px 64px;display:flex;flex-direction:column;gap:20px}
.pv-top{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.pv-sw{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:12px}
.pv-sw div{display:flex;flex-direction:column;gap:4px;background:var(--surface);border-radius:var(--r-tile);padding:12px;box-shadow:var(--shadow-card)}
.pv-sw i{display:block;height:56px;border-radius:var(--r-row);border:1px solid var(--line)}
.pv-sw code{font:12px var(--mono);color:var(--text-2)}
.pv-row{display:flex;flex-wrap:wrap;gap:12px;align-items:center}
.pv-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:var(--gap);align-items:start}
.pv-stats{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.pv-logos{display:flex;flex-wrap:wrap;gap:12px}
.pv-tile{display:flex;align-items:center;justify-content:center;gap:16px;min-height:120px;min-width:200px;padding:20px;background:var(--surface);border-radius:var(--r-tile);box-shadow:var(--shadow-card)}
.pv-tile.inv{background:var(--brand-night)}
.pv-tile.inv .logo{--ink:var(--brand-salt);--surface:var(--brand-night);color:var(--brand-salt)}
`;

export function render(theme) {
  const body = renderToStaticMarkup(<Sheet />);
  return `<!doctype html>
<html lang="en"${theme ? ` data-theme="${theme}"` : ""}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sonomill design system</title>
<link rel="icon" href="../brand/favicon.svg">
<link rel="stylesheet" href="../tokens/tokens.css">
<link rel="stylesheet" href="../src/sonomill.css">
<style>${CSS}</style>
</head>
<body>
${body}
</body>
</html>
`;
}
