# Two-step sign-in (roadmap 56)

21 Dec 2026. Roadmap 56: "an optional second step at sign-in for admin and listener accounts. Done when an admin can turn
it on for their own account."

## What others do

- **Jellyfin** has no second step of its own (a plugin adds TOTP); **Plex** offers an authenticator app code with
  recovery codes; **Nextcloud**, **Gitea** and **Home Assistant** all use TOTP from an authenticator app, with one-time
  recovery codes, and turn it on only after a code from the app is typed back.
- **Navidrome** has none, and Subsonic apps sign in with the password (or a token made from it), so a second step can't
  cover the music apps. Sonomill's own page is what it can protect, and that page holds the Admin tab.

So: TOTP (RFC 6238: SHA-1, 6 digits, 30 seconds, one step either side), the standard every authenticator app reads, plus
ten one-time recovery codes. Passkeys (WebAuthn) were left for later: they need HTTPS on a fixed host name, and many
owners reach the page by a Tailscale address or plain HTTP on their own network.

## How it works

- You page > Two-step sign-in > Turn on: the server makes a key, the page draws its QR code in the browser (qrcode.js,
  MIT, vendored unmodified) and shows the key as text and as an otpauth link for a phone. Typing a code from the app
  turns it on and shows the recovery codes once.
- Sign-in: a right password for such an account answers with a ticket, not a cookie. The page asks for the code; a
  ticket works once, from the address that got it, for five minutes and five codes, and wrong codes also count on the
  address's sign-in limit. A code is never accepted twice. A recovery code works once.
- Turning it off, or new recovery codes, need a current code or a recovery code, so a session left open on a shared
  computer can't remove the second step.
- Lost phone and lost codes: the admin runs `python -m sonoweb.twostep off USERNAME` on the server.
- Storage: `two-step.secrets.json` in Sonomill's home folder (not the digest folder, which some owners sync elsewhere),
  mode 0600, each key sealed with `two-step.key`; recovery codes kept only as salted hashes. Both files are gitignored and
  in the encrypted backup.

## For the server (22 Dec 2026)

- Listeners > Access > Two-step sign-in (`dashboard/panels/two_step.py`): every account with whether it has two-step on,
  since when and how many recovery codes are left. **Lost phone** turns it off for one account, after asking; an admin
  on the listener page can't do that for their own account, where it needs a code. The owner gets an alert.
- **Require it for admins** (`admin_web.require_two_step`, off by default): the Admin tab, and everything on the listener
  page that needs an admin, opens only for admins who have it on. Nobody is locked out: they still sign in with their
  password, the Admin tab sends them to the card under You that turns it on, and then it opens. The dashboard's own
  address on the server (port 4540) isn't behind that sign-in, so the switch can always be turned off there.

## Later

- Passkeys once the page has a fixed HTTPS name (the Funnel setup).
