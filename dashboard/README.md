# Sonomill dashboard

The dashboard is the project's status and control surface. It runs from dashboard/server.py on port 4540, using Python's standard library.

- Main interface: http://127.0.0.1:4540/ on this PC or http://100.x.y.z:4540/ over the tailnet. The old /next path remains an alias.
- Covers are reviewed in Library > Cover review. (The classic /legacy page was removed on 14 Dec 2026 and the old /review cover page on 15 Dec 2026.)
- Seven fixed pages (redesign of 21 Nov 2026): **Home**, **Listening**, **Library** (Tagging, Covers, Cover review, Navidrome, Talk), **Photos**, **System** (Health, Ask, Jobs, Machines, Backups, Logs) and **Project** (Git, Lab, Map), plus Settings. Since 21 Nov 2026 also **Listeners** (People, Add someone, Access): multi-user control, see DEVELOPMENT.md. Old addresses such as #/events, #/server or #/navidrome redirect to their new place.
- Panels in dashboard\panels are data sources. They no longer create pages, tabs or cards. The one exception is Project › Lab, which shows trial panels as raw cards until the owner promotes one.
- Alerts carry a tier: data at risk, not answering, worth a look, or dashboard and Lab. Dashboard and Lab notices never count in the headline, the bell or the sidebar dots.
- Settings include theme, density, text size, start page and Today sections; wallpaper image or looping muted MP4/WebM; optional wallpaper-colour matching; liquid-glass strength; edge refraction; and reduced-motion-aware animation. **Server config** edits `dashboard/config.json` through the local dashboard or the signed-in Navidrome Admin page; secret values remain in the dedicated secret stores. Saves keep a timestamped backup and require restarting Sonomill for path or network changes.
- Preferences are per browser. Uploaded wallpaper media is stored by the dashboard server and can be selected on another device by its /app/ path.

## Safety and operation

The dashboard contains both read-only views and state-changing controls. Exact permissions belong to each route in server.py and panel action handler. Most writes require a local or tailnet request plus X-Dash. The Ask box (System > Ask) only reads. Cover-review Apply/Undo can write cover art into music files, so use it only after the owner has approved the reviewed set. The To do page is read-only.

Panel modules reload when edited. Changes to server.py, feedlib.py, askbox.py, common.py or anything they import (for example C:\navidrome\feedhealth.py) require restarting the Navidrome Dashboard task. Do not stop unrelated Python processes.

## Where to work

- Backend and HTTP routes: server.py. The panel cache serves the last result at once and refreshes it in the background (stale-while-revalidate); `?fresh=1` forces a wait.
- The merged feed (alerts with tiers, services, tasks, metrics): feedlib.py.
- Panel data and actions: panels/.
- Pages: static/app/js/pages/ (overview.js is Today), the registry and redirects in js/pages.js, shared section helpers in js/ui/sections.js, styles in css/redesign.css.
- Classic interface: static/index.html.
- Ask box: askbox.py (facts and model call) and static/app/js/widgets/ask.js.
- User-visible behavior and historical feature notes: DEVELOPMENT.md. Read only the relevant section; start with "Fixed pages".
- Project-level safety, backups and task-specific references: ../AGENTS.md and ../AGENT_CONTEXT.md.

For panel contracts, widget lifecycles, style rules, offline previews, and implementation history, see DEVELOPMENT.md. Do not treat old phase-status statements there as current deployment status.
