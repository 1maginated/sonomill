"""14 Dec 2026 (roadmap item 26): wallpapers per account on the listener page.

The look (theme, wallpaper, glass, text size, motion) and the listener's own pictures can follow their Navidrome account
to any browser. It is opt-in, every picture is re-encoded on the server (no EXIF or GPS survives), and each account has a
size cap. These tests cover sonoweb/lookweb.py; spec: docs/designs/wallpapers-26.md.
"""
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

try:
    from PIL import Image
except ImportError:      # pragma: no cover - Pillow is in requirements.txt
    Image = None

from sonoweb import lookweb

ALICE = {"id": "nd-alice-1", "username": "alice", "uid": "u2"}
BOB = {"id": "nd-bob-2", "username": "bob", "uid": "u3"}
CFG = {"wallpaper_account": True, "wallpaper_mb": 4}


def jpeg_with_gps(w=800, h=600, orientation=None, colour=(30, 90, 160)):
    img = Image.new("RGB", (w, h), colour)
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"                          # Make
    exif[0x0110] = "PhoneModel"                          # Model
    gps = {1: "N", 2: (10.0, 38.0, 5.0), 3: "W", 4: (61.0, 17.0, 3.0)}
    exif[0x8825] = gps                                   # GPSInfo
    if orientation:
        exif[0x0112] = orientation
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif.tobytes(), comment=b"taken at home")
    return buf.getvalue()


def opened(path):
    return Image.open(io.BytesIO(path.read_bytes()))


def noise_png(w, h):
    return Image.frombytes("RGB", (w, h), os.urandom(w * h * 3))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"SONO_LOOK_DIR": str(self.root)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def keep(self, user=ALICE, look=None):
        return lookweb.save(user, {"keep": True, "look": look or {"theme": "dark", "wall": "own", "glass": 40}}, CFG)


class Settings(Base):
    def test_off_by_default(self):
        r = lookweb.get(ALICE, CFG)
        self.assertTrue(r["enabled"])
        self.assertFalse(r["keep"])
        self.assertEqual(r["pictures"], {"desktop": None, "mobile": None})
        self.assertEqual(list(self.root.iterdir()), [], "reading never creates a folder")

    def test_keep_saves_only_known_settings_with_clean_values(self):
        self.keep(look={"theme": "dark", "wall": "../../etc", "glass": 900, "large": "yes", "calm": True,
                        "evil": "<script>", "url": "https://x"})
        r = lookweb.get(ALICE, CFG)
        self.assertTrue(r["keep"])
        self.assertEqual(r["look"], {"theme": "dark", "wall": "none", "glass": 100, "large": True, "calm": True})

    def test_folder_is_a_hash_of_the_navidrome_id_not_a_name_from_the_request(self):
        self.keep()
        names = [p.name for p in self.root.iterdir()]
        self.assertEqual(len(names), 1)
        self.assertRegex(names[0], r"^[0-9a-f]{32}$")
        self.assertNotIn("alice", names[0])

    def test_accounts_are_separate(self):
        self.keep(ALICE, {"theme": "dark"})
        self.assertFalse(lookweb.get(BOB, CFG)["keep"])
        lookweb.save(BOB, {"keep": True, "look": {"theme": "light"}}, CFG)
        self.assertEqual(lookweb.get(ALICE, CFG)["look"]["theme"], "dark")
        self.assertEqual(lookweb.get(BOB, CFG)["look"]["theme"], "light")

    def test_keep_off_deletes_the_account_copy(self):
        self.keep()
        lookweb.put_picture(ALICE, "desktop", jpeg_with_gps(), CFG)
        lookweb.save(ALICE, {"keep": False}, CFG)
        self.assertFalse(lookweb.get(ALICE, CFG)["keep"])
        self.assertEqual([p for p in self.root.rglob("*") if p.is_file()], [])

    def test_switched_off_by_the_admin(self):
        cfg = dict(CFG, wallpaper_account=False)
        self.assertFalse(lookweb.get(ALICE, cfg)["enabled"])
        with self.assertRaises(lookweb.LookError) as e:
            lookweb.save(ALICE, {"keep": True, "look": {}}, cfg)
        self.assertEqual(e.exception.code, 403)

    def test_account_without_an_id_is_refused(self):
        with self.assertRaises(lookweb.LookError):
            lookweb.save({"id": "", "username": "x"}, {"keep": True}, CFG)

    def test_bad_body_is_refused(self):
        with self.assertRaises(lookweb.LookError):
            lookweb.save(ALICE, {"keep": "maybe"}, CFG)
        with self.assertRaises(lookweb.LookError):
            lookweb.save(ALICE, {"keep": True, "look": "dark"}, CFG)

    def test_cap_is_bounded(self):
        self.assertEqual(lookweb.cap_bytes({"wallpaper_mb": 0}), 1_000_000)
        self.assertEqual(lookweb.cap_bytes({"wallpaper_mb": 500}), 20_000_000)
        self.assertEqual(lookweb.cap_bytes({"wallpaper_mb": "x"}), 4_000_000)


@unittest.skipUnless(Image, "Pillow is not installed")
class Pictures(Base):
    def test_needs_keep_on_first(self):
        with self.assertRaises(lookweb.LookError) as e:
            lookweb.put_picture(ALICE, "desktop", jpeg_with_gps(), CFG)
        self.assertIn("Keep my look", e.exception.msg)

    def test_reencode_removes_exif_gps_and_comment(self):
        self.keep()
        raw = jpeg_with_gps()
        self.assertIn(b"PhoneModel", raw)
        v = lookweb.put_picture(ALICE, "desktop", raw, CFG)
        self.assertTrue(v)
        stored = lookweb.picture_path(ALICE, "desktop").read_bytes()
        self.assertNotEqual(stored, raw)
        for leak in (b"PhoneModel", b"PhoneMaker", b"taken at home", b"Exif"):
            self.assertNotIn(leak, stored)
        img = Image.open(io.BytesIO(stored))
        self.assertEqual(img.format, "JPEG")
        self.assertFalse(img.getexif(), "no EXIF block at all")
        self.assertNotIn("icc_profile", img.info)
        self.assertEqual(lookweb.get(ALICE, CFG)["pictures"]["desktop"], v)

    def test_orientation_is_applied_before_the_tag_is_dropped(self):
        self.keep()
        lookweb.put_picture(ALICE, "mobile", jpeg_with_gps(800, 600, orientation=6), CFG)   # 6 = rotate 90
        img = opened(lookweb.picture_path(ALICE, "mobile"))
        self.assertEqual(img.size, (600, 800))

    def test_png_and_webp_are_accepted_and_stored_as_jpeg(self):
        self.keep()
        for fmt in ("PNG", "WEBP"):
            buf = io.BytesIO()
            Image.new("RGBA", (300, 200), (10, 200, 30, 128)).save(buf, fmt)
            lookweb.put_picture(ALICE, "desktop", buf.getvalue(), CFG)
            self.assertEqual(opened(lookweb.picture_path(ALICE, "desktop")).format, "JPEG")

    def test_big_pictures_are_shrunk(self):
        self.keep()
        buf = io.BytesIO()
        Image.new("RGB", (5000, 2500), (200, 100, 50)).save(buf, "JPEG")
        lookweb.put_picture(ALICE, "desktop", buf.getvalue(), CFG)
        self.assertEqual(opened(lookweb.picture_path(ALICE, "desktop")).size, (2560, 1280))
        buf = io.BytesIO()
        Image.new("RGB", (2000, 5000), (200, 100, 50)).save(buf, "JPEG")
        lookweb.put_picture(ALICE, "mobile", buf.getvalue(), CFG)
        w, h = opened(lookweb.picture_path(ALICE, "mobile")).size
        self.assertLessEqual(w, 1440)
        self.assertLessEqual(h, 3200)

    def test_not_a_picture(self):
        self.keep()
        for raw in (b"", b"hello", b"GIF89a" + b"\0" * 40, b"<svg xmlns='http://www.w3.org/2000/svg'/>"):
            with self.assertRaises(lookweb.LookError):
                lookweb.put_picture(ALICE, "desktop", raw, CFG)
        buf = io.BytesIO()
        Image.new("RGB", (40, 40)).save(buf, "GIF")
        with self.assertRaises(lookweb.LookError):
            lookweb.put_picture(ALICE, "desktop", buf.getvalue(), CFG)

    def test_too_many_pixels_is_refused_without_decoding(self):
        self.keep()
        buf = io.BytesIO()
        Image.new("1", (12000, 6000)).save(buf, "PNG")          # 72 megapixels, a tiny file
        with self.assertRaises(lookweb.LookError) as e:
            lookweb.put_picture(ALICE, "desktop", buf.getvalue(), CFG)
        self.assertIn("too large", e.exception.msg)

    def test_upload_over_15_mb_is_refused(self):
        self.keep()
        with self.assertRaises(lookweb.LookError) as e:
            lookweb.put_picture(ALICE, "desktop", b"\xff\xd8\xff" + b"\0" * (lookweb.MAX_UPLOAD + 1), CFG)
        self.assertEqual(e.exception.code, 413)

    def test_bad_which(self):
        self.keep()
        with self.assertRaises(lookweb.LookError):
            lookweb.put_picture(ALICE, "../desktop", jpeg_with_gps(), CFG)

    def test_size_cap_shrinks_then_refuses(self):
        self.keep()
        buf = io.BytesIO()
        noise_png(1800, 1200).save(buf, "PNG")
        raw = buf.getvalue()
        lookweb.put_picture(ALICE, "desktop", raw, dict(CFG, wallpaper_mb=1))
        self.assertLessEqual(lookweb.picture_path(ALICE, "desktop").stat().st_size, 1_000_000)
        # the phone picture has to fit beside the desktop one: leave it about 10 KB, which no shrink of this noise fits
        lookweb.picture_path(ALICE, "desktop").write_bytes(b"x" * 990_000)
        with self.assertRaises(lookweb.LookError) as e:
            lookweb.put_picture(ALICE, "mobile", raw, dict(CFG, wallpaper_mb=1))
        self.assertIn("1 MB", e.exception.msg)
        self.assertIsNone(lookweb.picture_path(ALICE, "mobile"))

    def test_remove_picture(self):
        self.keep()
        lookweb.put_picture(ALICE, "mobile", jpeg_with_gps(), CFG)
        lookweb.remove_picture(ALICE, "mobile")
        self.assertIsNone(lookweb.get(ALICE, CFG)["pictures"]["mobile"])
        lookweb.remove_picture(ALICE, "mobile")                  # twice is fine

    def test_another_account_has_no_picture(self):
        self.keep()
        lookweb.put_picture(ALICE, "desktop", jpeg_with_gps(), CFG)
        self.assertIsNone(lookweb.picture_path(BOB, "desktop"))
        self.assertIsNone(lookweb.get(BOB, CFG)["pictures"]["desktop"])

    def test_no_pillow_says_so(self):
        self.keep()
        with mock.patch.object(lookweb, "_pil", side_effect=ImportError):
            with self.assertRaises(lookweb.LookError) as e:
                lookweb.put_picture(ALICE, "desktop", jpeg_with_gps(), CFG)
        self.assertEqual(e.exception.code, 503)


class Routes(unittest.TestCase):
    """The server wires the routes and reads the raw picture body before the 64 KB JSON limit."""
    def test_server_routes(self):
        src = (pathlib.Path(__file__).resolve().parents[1] / "sonoweb" / "server.py").read_text(encoding="utf-8")
        for route in ('"/api/me/look"', '"/api/me/look/picture/"'):
            self.assertTrue(route in src, route)
        post = src[src.index("def do_POST"):src.index("def _static")]
        self.assertLess(post.index('X-Sonomill") != "1"'), post.index("/api/me/look/picture/"),
                        "the picture upload still needs the page header")
        self.assertLess(post.index("/api/me/look/picture/"), post.index("body = self._body()"),
                        "the picture is read as raw bytes before the JSON body limit")

    def test_post_routes_go_to_the_look(self):
        src = (pathlib.Path(__file__).resolve().parents[1] / "sonoweb" / "server.py").read_text(encoding="utf-8")
        post = src[src.index("def route_post"):]
        post = post[:post.index("\n    def ", 10)]
        self.assertTrue('return self._look("POST", path, body)' in post)
        self.assertTrue('path.endswith("/remove")' in post)

    def test_settings_have_the_switch_and_cap(self):
        from sonoweb import settings
        self.assertIs(settings.DASH_DEFAULTS["wallpaper_account"], True)
        self.assertEqual(settings.DASH_DEFAULTS["wallpaper_mb"], 4)
        self.assertIn("wallpaper_account", settings.EDITABLE["listener_dashboard"])
        self.assertIn("wallpaper_mb", settings.EDITABLE["listener_dashboard"])


@unittest.skipUnless(Image, "Pillow is not installed")
class OverHttp(Base):
    """The real listener server with a signed-in session: switch on, send a picture, fetch it, remove it, switch off."""
    def setUp(self):
        super().setUp()
        import http.client
        import threading
        from http.server import ThreadingHTTPServer

        from sonoweb import server as web
        from sonoweb import settings as S
        self.http, self.web = http.client, web
        self._m = mock.patch.object(S, "dash", side_effect=lambda refresh=False: dict(S.DASH_DEFAULTS, enabled=True))
        self._m.start()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.ck = "sonomill_sid=" + web.new_session({"id": ALICE["id"], "username": "alice", "is_admin": False})

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self._m.stop()
        super().tearDown()

    def call(self, method, path, body=None, ctype="application/json", cookie=True, page=True):
        c = self.http.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        h = {"Content-Type": ctype}
        if page:
            h["X-Sonomill"] = "1"
        if cookie:
            h["Cookie"] = self.ck
        if isinstance(body, dict):
            body = json.dumps(body)
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        raw, ct = r.read(), r.getheader("Content-Type") or ""
        c.close()
        return r.status, (json.loads(raw) if "json" in ct else raw)

    def test_round_trip(self):
        st, d = self.call("GET", "/api/me/look")
        self.assertEqual((st, d["keep"], d["enabled"]), (200, False, True))
        self.assertEqual(self.call("POST", "/api/me/look/picture/desktop", jpeg_with_gps(), "image/jpeg")[0], 409)
        st, d = self.call("POST", "/api/me/look", {"keep": True, "look": {"theme": "dark", "wall": "own"}})
        self.assertEqual((st, d["look"]["theme"]), (200, "dark"))
        st, d = self.call("POST", "/api/me/look/picture/mobile", jpeg_with_gps(600, 1200), "image/jpeg")
        self.assertEqual(st, 200, d)
        st, raw = self.call("GET", "/api/me/look/picture/mobile")
        self.assertEqual(st, 200)
        self.assertNotIn(b"PhoneMaker", raw)
        self.assertNotIn(b"taken at home", raw)
        self.assertEqual(self.call("POST", "/api/me/look/picture/mobile/remove", {})[0], 200)
        self.assertEqual(self.call("GET", "/api/me/look/picture/mobile")[0], 404)
        self.assertEqual(self.call("POST", "/api/me/look", {"keep": False})[1]["keep"], False)

    def test_needs_sign_in_and_the_page_header(self):
        self.assertEqual(self.call("GET", "/api/me/look", cookie=False)[0], 401)
        self.assertEqual(self.call("POST", "/api/me/look", {"keep": True}, page=False)[0], 403)
        self.assertEqual(self.call("POST", "/api/me/look/picture/desktop", jpeg_with_gps(), "image/jpeg", page=False)[0], 403)
        self.assertEqual(self.call("POST", "/api/me/look/picture/desktop", jpeg_with_gps(), "image/jpeg", cookie=False)[0], 401)


if __name__ == "__main__":
    unittest.main()
