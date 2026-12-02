# Components

React versions live in [`../src/components`](../src/components); the dashboard has the same pieces as plain JavaScript helpers (`dashboard/static/app/js/ui/`) with the same class names. All need `tokens.css` and `sonomill.css` loaded and an ancestor with class `sm-root`.

| Component | Props | Use it for | Notes |
|---|---|---|---|
| `Button` | `variant` default / primary / brand, `size` md / sm, `href`, `disabled`, `icon` | Actions | One `primary` per view. `brand` (label red) only on the website and onboarding, never in the dashboard |
| `IconButton` | `label` (required), `variant` default / ink / flat | Icon-only actions | `label` is the accessible name and tooltip |
| `Card` | `variant` default / dark / hero, `icon`, `title`, `summary`, `meta`, `actions`, `footer` | Every section on a page | `meta` is where freshness goes ("updated 2 min ago"). One `dark` card per page at most |
| `SectionHeading` | `title`, `note` | Above a group of cards | |
| `Stat` | `label`, `value`, `detail` | A number with its name | `detail` in words: "8 more than yesterday" |
| `Pill` | `tone` default / warn / bad | Short status | warn = outlined, bad = solid ink |
| `Chip` | `pressed`, `dim`, `onClick` | Filters and tags | With `onClick` it is a toggle button (`aria-pressed`) |
| `Badge` | `outline` | Counts | |
| `StatusDot` | `status` ok / warn / bad / run / info / off, `label` | State of a check or service | Shape carries meaning; a screen-reader word is always included |
| `SegmentedControl` | `items`, `value`, `onChange`, `label`, `role` tablist / radiogroup | Page tabs, either/or settings | Arrow keys, Home and End |
| `Input` | `label`, `hint`, `error`, `search`, plus any input prop | Text and search fields | `error` sets `aria-invalid` and replaces the hint |
| `Calm` | `tone` default / big / bad | The one-line "all fine" state | `bad` (ink) when something needs the person |
| `Empty` | `title`, `action` | Nothing here yet | Say what to do next |
| `Unavailable` | `what`, `reason`, `action` | Data could not be read | Always give the reason |
| `Waiting` | `label`, `seconds` | Loading | After 20 s it says the server is slow |
| `Toast` | `fixed` | Short confirmations | Polite live region |
| `Modal` | `title`, `actions`, `onClose`, `open`, `inline` | Confirmations and small forms | Escape and the scrim close it; becomes a bottom sheet on phones in the dashboard |
| `Logo`, `Mark` | `variant` color / mono, `size`, `showWordmark`, `href` | Headers, about pages | See BRAND.md |

## States every component handles

| State | Look |
|---|---|
| Hover | Surface steps one shade (`--surface-2`), ink buttons lift to `--ink-raised` |
| Focus | 2 px ink outline, 2 px offset (inputs: ink border) |
| Selected | White pill with a card shadow inside the grey track (tabs), ink fill (chips) |
| Disabled | `--text-3` on `--surface-2`, no pointer |
| Loading | `Waiting` or a pulsing skeleton bar |
| Error | `Unavailable`, or `Calm tone="bad"` when the person must act |

## Do and don't

| Do | Don't |
|---|---|
| Show freshness in the card's meta slot | Leave a card blank while it loads |
| Use shape and words for status | Use a red or green dot on its own |
| Keep one primary button per view | Put label red on dashboard buttons |
| Use the 4 px scale | Invent a 10 px or 18 px gap |
