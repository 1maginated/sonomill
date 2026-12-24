# Sonomill dashboard design system

What the dashboard looks like today and the rules that keep it consistent. It describes the code as of 26 Nov 2026 (the 21 Nov redesign plus later pages). When this file and the code disagree, the code wins; fix this file. Backlog UI-06.

**Sonomill-wide design system:** [design-system/](../design-system/README.md) holds the shared tokens, React components, logo and brand rules for the dashboard, listener page and website. This dashboard is its reference implementation, and `tests/test_design_tokens.py` fails if `static/app/css/tokens.css` drifts from `design-system/tokens/tokens.css`.

Related: [README.md](README.md) (what the dashboard is), [DEVELOPMENT.md](DEVELOPMENT.md) (panel contract, adding pages and checks), and the shared [design-system guide](../design-system/README.md).

## Principles

1. **Monochrome first.** Ink on near-white (or near-white on charcoal in dark mode). Colour is never the only carrier of meaning. Status hues show only on a small dot and on the left edge of an alert row, and only when the owner turns them on (`data-signal="hue"`).
2. **Honest states.** Every section says how old its data is (`freshness()`), counts while it waits (`waiting()` and `tickWaits()`), and says "Unavailable" with a reason instead of showing a blank or a zero.
3. **Calm by default.** When nothing needs attention, a section shows one calm line (`.calm`), not an empty table.
4. **Fixed pages, data-only panels.** Pages are hand-built. Panels (`dashboard/panels/*.py`) return data blocks and never create pages, tabs or cards. (Project > Lab, which drew trial panels as raw cards, was removed on 18 Dec 2026.)
5. **Phone is a first-class size.** Every page works at 375 px with no horizontal scroll.

## Tokens

`static/app/css/tokens.css` is the only file with raw colours, radii and shadows. Everything else uses `var(--…)`. Known exceptions still to clean up: colour literals in `glass.css` and `prefs.js`.

| Group | Tokens | Notes |
|---|---|---|
| Backdrop and shell | `--backdrop`, `--backdrop-image`, `--shell`, `--shell-solid`, `--shell-edge`, `--shell-hi` | `--backdrop-image` is the wallpaper slot (Settings > Appearance) |
| Surfaces | `--surface`, `--side`, `--surface-2`, `--surface-3`, `--line`, `--line-strong`, `--card-edge`, `--scrim` | cards, the sidebar, insets and hairlines |
| Ink and text | `--ink`, `--ink-raised`, `--ink-glow`, `--text`, `--text-2`, `--text-3`, `--on-ink`, `--on-ink-2`, `--white` | `--ink` is the strongest colour; hero cards and the "bad" calm state are ink with `--on-ink` text |
| Charts | `--chart-1`, `--chart-2`, `--chart-3` | three greys, strongest first |
| Status | `--sig-ok`, `--sig-warn`, `--sig-bad` | used only with `data-signal="hue"`, on a dot or a row edge |
| Radius | `--r-shell` 36, `--r-side` 28, `--r-card` 24, `--r-tile` 18, `--r-row` 14, `--r-frame` 14, `--r-pill` 999 | px; outer containers are rounder than what they hold |
| Spacing | `--s1` 4, `--s2` 8, `--s3` 12, `--s4` 16, `--s5` 20, `--s6` 24, `--s7` 32; `--pad`, `--pad-hero`, `--gap`, `--shell-margin`, `--side-w` | a 4 px scale; use the scale, never a new number |
| Elevation | `--shadow-shell`, `--shadow-card`, `--shadow-pop`, `--blur` | |
| Type | `--font` (Manrope, then Segoe UI), `--display` (Oswald), `--mono`, `--body-size` 14, `--body-leading` 20, and the scale `--fs-*` / `--lh-*` | The pairing and scale are in design-system/docs/FOUNDATIONS.md, Type |
| Motion | `--ease` (150 ms) | |
| Hit target | `--hit` 40 px, 44 px on phones and touch screens | |

### Modes (attributes on `<html>`, set by `js/prefs.js`)

| Attribute | Values | Effect |
|---|---|---|
| `data-theme` | `light`, `dark` | the dark block in `tokens.css` redefines every surface, ink, chart and shadow token |
| `data-density` | `comfortable`, `compact` | compact shrinks `--pad`, `--pad-hero`, `--gap`, `--shell-margin` |
| `data-text-size` | `normal`, `large` | large sets body 16/23 px |
| `data-signal` | absent or `hue` | turns on the status hues |
| `data-glass` with `--lg` (0 to 1) | glass strength from the Settings slider | `glass.css`: blur, sheen, edge refraction (Chromium), reflection of the wallpaper (`reflect.js`, `refract.js`) |

The system preferences are respected too: `prefers-contrast: more` turns hairlines into ink, `prefers-reduced-transparency` makes the shell solid, and `prefers-reduced-motion` stops spinners and hover movement.

## Breakpoints

| Width | What changes |
|---|---|
| 1920 px and up | shell margin 24 |
| up to 1439 px | gap and shell margin 16 |
| up to 1279 px | the sidebar collapses to icons (76 px); Today's two columns become 7 + 5 |
| up to 1023 px | the sidebar becomes a drawer (264 px); every grid becomes one column |
| up to 767 px (phone) | no shell margin, smaller radii and padding, 44 px hit targets |
| `pointer: coarse` | 44 px hit targets at any width |

Token values per breakpoint live in `tokens.css`; layout rules live in `shell.css` and each page's block in `redesign.css` or `pages.css`.

## Components

The shared pieces live in `static/app/js/ui/` (most in `sections.js`). Use them instead of writing new markup.

| Component | Where | Use it for |
|---|---|---|
| `section({id, ic, title, sub, cls, panel, body})` | `ui/sections.js` | every card on a fixed page: icon, title, one-line summary, a meta slot on the right and a body. `panel` wires action buttons inside it to that panel |
| `.sys-grid.duo` | `css/redesign.css` | short cards side by side from 1024 px; `.full` on a card takes the whole row |
| `.cs-two` | `css/redesign.css` | short groups of one form side by side from 1024 px, inside a `.cs` card |
| `.set-split` | `css/redesign.css` | words on the left, their buttons on the right from 1024 px |
| `freshness(res)` | `ui/sections.js` | the meta slot: "updated 2 min ago · refreshing" |
| `waiting(label)` with `tickWaits(root)` | `ui/sections.js` | loading: a spinner and a label that counts seconds, and after 20 s says the server is slow |
| `unavailable(what)` | `ui/sections.js` | the error state, with a reason |
| `.calm`, `.calm.big`, `.calm.bad` | `css/redesign.css` | the one-line "all fine" state; `.bad` is ink |
| `seg(label, items, cur)` with `wireSeg()` | `ui/sections.js` | a segmented control (radio group) with arrow, Home and End keys |
| `checkRow(c, href)` | `ui/sections.js` | a check row: dot, plain name, one line of text, and a screen-reader word (OK, Check, Problem, Unknown). Used by Today > Safety and System > Backups |
| `statList(b)` | `ui/sections.js` | stats whose values are sentences |
| `pick(res, type, title)`, `block(b)` | `ui/sections.js` | draw one of a panel's data blocks (bars, table, stats, list and so on, renderers in `js/blocks/`) inside a section |
| `dot`, `statusPill`, `badge` | `ui/pill.js` | status marks and counts |
| `tabsHtml` with `wireTabs` | `ui/tabs.js` | page tabs |
| `openModal`, `confirmDialog`, `promptDialog` | `ui/modal.js`, `ui/confirm.js` | dialogs, with focus trapped |
| `openMenu` | `ui/menu.js` | pop-up menus |
| `toast(msg)` | `ui/toast.js` | short confirmations |
| `skeleton(n)` | `ui/skeleton.js` | the first paint of a section body |
| `icon(id)` | `ui/icon.js` | icons from the `/app/icons.svg` sprite, by id |

## Pages

Registered in `static/app/js/pages.js`. Each page module exports `mount(root, ctx)` and returns a dispose function.

| Group | Page | Tabs |
|---|---|---|
| (no heading) | Home (`overview`) | Today, To do |
| (no heading) | Listening | |
| Music | Library | Overview; To check: Cover review, File check, Recognise, Talk; Add and make: Following, Playlist box, Activity tags; Tidy up: Covers, Tidy names |
| Music | Photos | |
| People | Listeners | People, Requests, Add someone, Collections, Access |
| Server | System | Health, Machines, Navidrome, Jobs, Backups, Logs, Ask |
| Server | Project | Git, Lab, Map |
| (own link under the groups) | Settings | Appearance, Server config, Covers, Worker, Lyrics, Services & keys, About this dashboard, Data sources |

A tab with a `group` sits under that heading, in the sidebar and (below 1280 px) in the menu that one button under the title
opens. A tab with a `count` shows that feed figure beside its name when it is above zero.

Old addresses still work through `ALIASES` in `pages.js` (`#/todo` opens Home; the To do tab was removed on 14 Dec 2026).

"Today refined" shell (8 Dec 2026, owner's pick from the dashboard mockups):
- One command bar in the header (Ctrl K or /) finds pages, tabs, single settings, panels and alerts and runs the quick actions. A setting shows its value and place, and opens on its control, marked for a moment. A new setting needs a line in `sonomill/settings/catalogue.py` (name, the other words people use, where it is); a test fails without one. There is no separate Search or Quick actions button.
- The sidebar's current page carries a sliding pill (`.nav-ind`, moved by `moveInd()` in `app.js`) with the page's tabs listed under it. From 1280 px up the tab row under the title is hidden because the sidebar shows the same links; the icon rail and the phone drawer keep the tab row.
- Page titles, numbers and the now-playing title use Oswald (`--display`, from tokens.css); everything you read stays Manrope. Sizes come only from the `--fs-*` / `--lh-*` scale (9 Dec 2026).
- Motion lives in `refined.css`: each new page or tab adds `.enter` to the page for 1.6 s, so the title and cards rise in once, bars grow and progress fills. The Home status dot breathes when all is well. Everything stops for `prefers-reduced-motion`.

## Stylesheets and load order

`index.html` loads `tokens.css`, `base.css`, `shell.css`, `components.css`, `blocks.css`, `widgets.css`, `pages.css`, `redesign.css`, `glass.css` and then `refined.css`. With equal specificity the later file wins, so a rule that must beat an earlier one goes in a later file. Page-specific styles have a commented block per page in `redesign.css` (Today, To do, Listening, Listeners, Library > Talk and so on) or `pages.css` (Listening, Covers, Library, Workbench).

## Rules for anything new

- Colours only from tokens. Text never below 12 px. Use the 4 px spacing scale.
- Every button, tab, chip and clickable value is at least 44 px high on a phone or touch screen.
- Every control has an accessible name and a visible focus ring. Status is never shown by colour alone.
- `hidden` must really hide. A widget that sets `display` also gets `[hidden] { display: none !important; }`.
- A new section shows waiting, unavailable, calm and freshness states, not just the happy path.
- Check new work at 1440 px and 375 px. `node dashboard\_dev\ui_check.mjs` checks every route for overflow, small text and JavaScript errors (DEVELOPMENT.md).
