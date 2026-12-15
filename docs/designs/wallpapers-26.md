# Wallpapers per account (roadmap item 26)

14 Dec 2026. The owner said yes to the opt-in on 14 Dec. Source: section 6 of `review-2026-12.md` and bug 2.

## What the listener gets

On the listener page, You > Appearance:

- **Keep my look on my account** (a switch, off by default). Off: everything stays in this browser, as before.
  On: the theme, wallpaper choice, glass strength, larger text, calm motion and the listener's own pictures are kept on the
  Sonomill server for their Navidrome account, so the same look appears on any browser they sign in on.
- **A phone picture.** Next to "Use your own picture" there is a second, optional picture. When "Your picture" is the
  wallpaper, screens up to 720 px wide show the phone picture (chosen by a CSS media query), wider screens the main one.
- **Wallpaper colours used for real** (bug 2). The five colours picked from the wallpaper become tokens `--tone-1` to
  `--tone-5` on `<html>` (with `data-tones`). They tint three things only: the glass edge (`--tone-1`), the keyboard
  focus ring (`--tone-2`, mixed 35% into the ink colour so the ring keeps its contrast) and a light wash on cards
  (`--tone-3` at 9%). Text, buttons, the tab pill and every status colour stay monochrome; the brand red never appears.

## Server

`sonoweb/lookweb.py`, routes in `sonoweb/server.py`:

| Route | What it does |
|---|---|
| `GET /api/me/look` | `{enabled, keep, look, pictures: {desktop, mobile}, cap_mb, used_kb}`; versions, never paths |
| `POST /api/me/look` `{keep, look}` | keep true saves the cleaned settings; keep false deletes the account copy (settings and pictures) |
| `POST /api/me/look/picture/<desktop\|mobile>` | raw picture bytes (JPEG, PNG or WebP, 15 MB at most); needs keep on |
| `POST /api/me/look/picture/<which>/remove` | deletes that picture |
| `GET /api/me/look/picture/<which>` | the signed-in account's own picture only |

- **Stored** in `digest/looks/<sha256 of the Navidrome user id, 32 hex>/`: `look.json`, `desktop.jpg`, `mobile.jpg`.
  The folder name never comes from the request; a listener can only reach their own folder.
- **Every upload is re-encoded** with Pillow: decoded (formats JPEG, PNG, WebP only; 60 megapixels at most), turned
  upright from its EXIF orientation, converted to RGB, shrunk to 2560 px (desktop) or 1440 x 3200 (phone) and saved as a
  fresh JPEG with no EXIF, GPS, XMP, comments or colour profile. What is stored never holds the bytes that were sent.
- **Size cap per account**: `listener_dashboard.wallpaper_mb` (default 4, 1 to 20) for both pictures together. A picture
  that does not fit is saved at lower quality, then smaller; if it still does not fit, the upload is refused with the cap.
- **Switch for the admin**: `listener_dashboard.wallpaper_account` (default on). Off: the switch is hidden, uploads are
  refused, and kept pictures stay on disk until the listener or the admin removes them.
- Uploads need the session and the `X-Sonomill` header, like every other POST on the page.
- No Pillow on the server: settings still follow the account; picture uploads say the server can't check pictures.

## Browser (look.js)

- Signing in fetches `/api/me/look`. With keep on, the account's settings replace this browser's, and the pictures come
  from the server URLs (with `?v=` versions). A small `sono.look.acct@<user>` entry remembers the keep flag and the
  versions, so the first frame is drawn right before the fetch returns.
- Every change is sent to the server (debounced) while keep is on.
- Turning keep on uploads the pictures this browser already has. Turning it off first copies the account pictures into
  this browser (when there is room), then deletes the account copy.

## Checks

- `tests/test_lookweb.py`: re-encode strips EXIF and GPS, orientation applied, non-pictures and huge pictures refused,
  size cap, one account never reaches another's folder, keep off deletes everything, settings cleaned.
- `tests/test_per_user_look.py`: phone picture and tones in the browser file, no account calls without `fetch`.
- [PC] Browser check at 375 px and desktop, light and dark: wallpaper follows the account to a second browser; phone
  picture on a phone; focus ring visible on the busiest built-in wallpaper.
