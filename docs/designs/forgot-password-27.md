# Item 27: forgot password, build spec and adversarial review (14 Dec 2026)

The flow Milique approved is in [review-2026-12.md, section 4](review-2026-12.md#4-forgot-password-approved-self-reset-with-no-relaying):
the listener asks on their own device, an admin approves with one tap, and the listener sets the new password on that same
device. This file turns it into parts, routes and tests, and records the adversarial review the roadmap asks for before code.

## Parts

| Part | Where | Job |
|---|---|---|
| Request store | `dashboard/resetreq.py` (new) | Saves requests in `password-resets.json` beside `users.secrets.json` (owner-only file, atomic write, timestamped backup). Holds only hashes of device secrets, never a password. |
| Internal routes | `dashboard/server.py`, `/api/reset/*` | Answer only the listener page: request from 127.0.0.1 with the `X-Sonomill-Proxy` token. No session, no admin user needed, nothing else reaches them. |
| Admin approval | `dashboard/panels/listeners.py` actions `reset_approve`, `reset_deny` | A card per waiting request on Listeners > People and a badge; one tap each, with the usual confirm. |
| Listener routes | `sonoweb/server.py`, `/api/reset/request`, `/api/reset/status`, `/api/reset/finish` | Public (no session), `X-Sonomill: 1` header, forwarded to the internal routes. Sonoweb holds no Navidrome admin rights. |
| Sign-in page | `sonoweb/static` | "Forgot password?" link, "Waiting for approval", "Set a new password", success note about music apps. |
| Alerts | `health_alerts.send` | "Lena asked to reset her password (Firefox on Windows, tailnet, new device)". No link that approves anything. Reminder after 24 hours; "password changed" note after. |

## Request record

`{id, nd_id or null (decoy), login (lowercased), device_hash, created, state, device: {browser, os, network, ip_prefix},
seen_device, approved_by, approved_at, reminded, done_at}`. States: `waiting`, `approved`, `denied`, `expired`,
`superseded`, `done`. `seen_device` is true when this browser's sign-in cookie was ever used by the same login (sonoweb
sends a yes/no, never the cookie).

## Routes

1. **`POST /api/reset/request {username}`** (sonoweb). Makes a 32-byte secret, sets it as cookie `sonomill_reset`
   (HttpOnly, SameSite=Strict, Secure on HTTPS, Path=/, 7 days), forwards `{login, device_hash, device}` to the
   dashboard. The answer is always `{"ok": true, "state": "waiting"}`, whatever the name. Unknown names, blocked logins
   (the scripts' service account) and admin accounts get a decoy record that can never be approved. An admin account
   gets a separate alert: "<name> (an admin) asked for a reset; admin passwords are changed in Navidrome."
2. **`GET /api/reset/status`** (sonoweb). No cookie: `none`. Otherwise the state for this device's request. A decoy
   always reads `waiting` until it expires.
3. **`POST /api/reset/finish {new, confirm}`** (sonoweb). Same password rules as `/api/me/password` (minimum length from
   settings, at most 128, not the username, confirm matches). The dashboard checks the hash, `approved`, and approval
   younger than 24 hours, under one lock; marks the record `done` before it writes (single use); backs up
   `navidrome.db`; sets the password with `users-admin.set_password`. Sonoweb then ends every listener-page session of
   that login and clears the cookie. The success page says music apps need the new password too.
4. **Admin actions** `reset_approve` and `reset_deny` (dashboard, the usual gate and confirm). Approve works only on a
   `waiting`, non-decoy record. The confirm text names the device, network, time and the "new device" flag, and says to
   check with the person first.

## Limits and timing

7-day expiry; one reminder alert after 24 hours; 24 hours to finish after approval; one open request per login (a newer
one marks the older `superseded`); at most 3 requests per login and 10 per network address per day, decoys included;
requests also count on the sign-in failure limit of the address. Expiry and the reminder run in the dashboard's 10-minute
alert pass.

## Adversarial review

| # | Attack | Result | Change to the design |
|---|---|---|---|
| A1 | **Stolen signed-in device approves its own reset (option F).** A thief with someone's phone makes a request on their own laptop, then taps Approve on the stolen phone, and gets the password, which also opens every music app. A session today can't change the password without the current one, so F would widen what a stolen session can do. | Real | **F is not built as an approval.** The other device may only answer "Was it me?": "Yes" is shown on the admin's card, "No" denies the request at once. An admin still approves. |
| A2 | Someone asks for another person's reset and hopes the admin taps Approve. | Real, the known weak point | The card and the alert show device, network, time and "new device"; the confirm says to check with the person. Only the requesting device can finish, so the requester must also convince the admin. |
| A3 | Finding out which usernames exist. | Blocked | Same answer, same cookie and same timing path for every name; decoys count on the limits like real requests. |
| A4 | Another site makes the browser send a request (CSRF). | Blocked | `X-Sonomill: 1` header plus SameSite=Strict cookies, as for sign-in. |
| A5 | A leaked or forwarded ntfy alert approves the request. | Blocked | The alert carries no link or code; approval needs the signed-in dashboard. |
| A6 | Replay of the device secret, or two finishes at once. | Blocked | Only the SHA-256 hash is stored; `done` is written under a lock before the password is set. |
| A7 | Spam requests to flood the admin or lock a listener out. | Limited | Per-login and per-address daily caps. A request never changes the current password, so spam can't lock anyone out. |
| A8 | A break-in on the listener page (sonoweb) resets anyone. | Limited | Sonoweb has no admin rights; the dashboard still needs an admin's approval of that exact request. |
| A9 | An admin account is reset through the flow. | Blocked | Admin accounts get decoys; `set_password` refuses admins anyway. |
| A10 | Passwords or secrets in logs or alerts. | Blocked | Logs name the login, state and address prefix only; tests check that no secret or password reaches a log line. |
| A11 | A request made from the internet through Funnel. | Allowed, limited | Same limits; the card says "internet" so the admin sees it. |

## Tests (written first)

Expiry at 7 days and the 24-hour finish window; single use; decoys for unknown, blocked and admin names; the same
answer for every name; per-login and per-address caps; superseding; approve refused on decoys and on non-waiting
records; "No" from another device denies; finish refused without approval, with a wrong cookie, after expiry, and with
weak passwords; sessions end after success; internal routes refuse anything without the proxy token or from another
address; no password or secret in any log line.

## Browser check (still to do once built)

Sign-in page states (link, waiting, set new password, success, denied, expired) at 375 px and desktop, light and dark;
the admin card on Listeners > People.

## As built (14 Dec 2026)

- `dashboard/resetreq.py` (store), `dashboard/resetapi.py` (lookup, password write, alerts), `sonoweb/resetweb.py`
  (listener routes), `sonoweb/static/reset.js` (sign-in page and "Was it you?"), and the Password resets card on
  Listeners > People. Internal calls go through `sonoweb/adminproxy.call` with the proxy token and `X-Sonomill-Reset: 1`,
  which `adminproxy.forward` never passes on.
- The dashboard sweeps every 10 minutes (expiry and the one reminder), not in the health alert pass.
- Not built: `seen_device` and the "new device" flag. The listener page can't tell a new browser from one whose session
  ran out without keeping a long-lived marker cookie, so the alert and the confirm name the browser, system and network
  kind (server network, Tailscale or the internet) instead. Can be added later if wanted.
- `set_password` gained `min_len`, so the listener page's own rule (`password_min_length`, default 8) applies to a
  password the listener picks; the owner's command line keeps 12.

## Changed after use (25 Dec 2026)

An admin asked for a listener's reset, saw no alert, set a new password from the listener's card instead, and then couldn't
type it: the sign-in page hid its form behind "Waiting for an admin" on every load.

- **The form stays.** A waiting or ended request is a note above the sign-in form. Only picking the new password after an
  approval takes the form's place.
- **An admin's new password closes the login's open requests** (state `set_by_admin`), from the dashboard and the command
  line. The browser that asked says "An admin set a new password for you". An approval given earlier can't put another
  password over it, not even one that was being finished at that moment (`holds`).
- **Requests nobody can approve show for the admin.** The spec made unknown, blocked and admin names silent decoys so that
  the *requester* can't tell which names exist (A3). It also left the admin with nothing after a typo. Now Listeners > People
  lists them, at most five, with Dismiss, the bell has one line for all of them, and the phone gets at most three such
  alerts a day (A7). The requester still gets one answer for every name: `status` adds only the name that browser typed, for
  every name alike, and the daily count is looked up in the background, so the answer takes as long either way.
- **The card says when the phone alert failed or none is set up**, and `dashboard.log` notes the result without the name.
- **Settings search** ("reset password") lands on Approve when a request waits, else on New password, and the New password
  confirmation says when that person already asked.
- A denial, an expiry or an admin's new password tells the browser that asked. That says that the login exists, as an
  approval always did; it takes an admin's own act.
