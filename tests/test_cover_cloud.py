"""Roadmap 58 step 1: cover AI through Cloudflare Workers AI, with the service faked. Nothing goes online."""
import base64, io, json, sys, unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from test_cover_ai import Base, FakeComfy, NIGHT  # noqa: E402
from sonomill.covers import ai as A  # noqa: E402
from sonomill.covers import cloud as C  # noqa: E402
from sonomill.covers import settings as S  # noqa: E402


def png_b64(colour=(0, 0, 255), side=1024):
    b = io.BytesIO()
    Image.new("RGB", (side, side), colour).save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


class FakePost:
    def __init__(self, status=200, payload=None, raw=None):
        self.status, self.calls = status, []
        self.raw = raw if raw is not None else json.dumps(
            payload if payload is not None else {"success": True, "result": {"image": png_b64()}}).encode()

    def __call__(self, url, token, body, ctype):
        self.calls.append((url, token, body, ctype))
        return self.status, self.raw


class ServiceTest(unittest.TestCase):
    def test_request_shape(self):
        post = FakePost()
        out = C.Cloudflare("abc123", "tok", post).paint(Image.new("RGB", (1024, 1024), (9, 9, 9)), seed=5)
        self.assertEqual(out.size, (1024, 1024))
        url, token, body, ctype = post.calls[0]
        self.assertEqual(url, "https://api.cloudflare.com/client/v4/accounts/abc123/ai/run/@cf/black-forest-labs/flux-2-klein-4b")
        self.assertEqual(token, "tok")
        self.assertTrue(ctype.startswith("multipart/form-data; boundary="))
        self.assertIn(b'name="input_image_0"; filename="cover.png"', body)
        self.assertIn(b'name="width"\r\n\r\n1024', body)
        self.assertIn(b'name="seed"\r\n\r\n5', body)
        # the reference picture is under the service's 512 px limit
        start = body.index(b"\x89PNG")
        ref = Image.open(io.BytesIO(body[start:]))
        self.assertEqual(ref.size, (C.REF_SIDE, C.REF_SIDE))
        self.assertLess(C.REF_SIDE, 512)

    def test_no_key_or_bad_account(self):
        with self.assertRaises(C.CloudStop):
            C.Cloudflare("", "", FakePost())
        with self.assertRaisesRegex(C.CloudStop, "letters and numbers"):
            C.Cloudflare("abc/../x", "tok", FakePost())

    def test_stops_and_failures(self):
        img = Image.new("RGB", (64, 64))
        err = {"success": False, "errors": [{"message": "Authentication error"}]}
        with self.assertRaisesRegex(C.CloudStop, "refused the token: Authentication error"):
            C.Cloudflare("a1", "t", FakePost(401, err)).paint(img)
        with self.assertRaisesRegex(C.CloudStop, "limit is reached"):
            C.Cloudflare("a1", "t", FakePost(429, {"errors": []})).paint(img)
        used = {"success": False, "errors": [{"message": "you have used up your daily free allocation of 10,000 neurons"}]}
        with self.assertRaisesRegex(C.CloudStop, "limit is reached"):
            C.Cloudflare("a1", "t", FakePost(400, used)).paint(img)
        with self.assertRaises(C.CloudStop):
            C.Cloudflare("a1", "t", FakePost(503, raw=b"")).paint(img)
        with self.assertRaisesRegex(RuntimeError, "no picture"):
            C.Cloudflare("a1", "t", FakePost(200, {"success": True, "result": {}})).paint(img)
        with self.assertRaisesRegex(RuntimeError, "couldn't be read"):
            C.Cloudflare("a1", "t", FakePost(200, {"success": True, "result": {"image": "bm90IGFuIGltYWdl"}})).paint(img)

    def test_unreachable(self):
        def down(*a):
            raise ConnectionResetError()
        with self.assertRaisesRegex(C.CloudStop, "didn't answer"):
            C.Cloudflare("a1", "t", down).paint(Image.new("RGB", (64, 64)))


class RunTest(Base):
    def service(self, **k):
        return C.Cloudflare("acct", "tok", FakePost(**k))

    def test_cloud_paints_keeps_original_middle(self):
        S.save({"preset": "best", "ai_where": "cloud", "ai_per_night": 5})
        res = A.run(self.cov, log=lambda *_: None, now=NIGHT, cloud=self.service())
        self.assertEqual(res["done"], 3)
        self.assertEqual(C.sent_today(self.cov), 3)
        out = np.asarray(Image.open(self.cov / "ai-out" / "a1.png"))
        self.assertEqual(tuple(out[2, A.SIDE // 2]), (0, 0, 255))             # the edge is the service's picture
        self.assertNotEqual(tuple(out[A.SIDE // 2, A.SIDE // 2]), (0, 0, 255))  # the middle is the kept original

    def test_day_limit(self):
        S.save({"preset": "best", "ai_where": "cloud", "ai_cloud_per_day": 2})
        self.assertEqual(A.run(self.cov, log=lambda *_: None, now=NIGHT, cloud=self.service())["done"], 2)
        res = A.run(self.cov, log=lambda *_: None, now=NIGHT, cloud=self.service())
        self.assertEqual(res["skipped"], "cloud day limit")

    def test_refused_token_stops_the_night(self):
        S.save({"preset": "best", "ai_where": "cloud"})
        svc = self.service(status=403, payload={"errors": [{"message": "bad token"}]})
        res = A.run(self.cov, log=lambda *_: None, now=NIGHT, cloud=svc)
        self.assertEqual(res, {"done": 0, "failed": 0})
        self.assertEqual(len(svc.post.calls), 1)                              # stopped after the first refusal
        self.assertIn("bad token", C.load_usage(self.cov)["stopped"]["why"])
        self.assertEqual(A.status(self.cov)["waiting"], 3)                    # nothing counted as a failed cover

    def test_no_key(self):
        S.save({"preset": "best", "ai_where": "cloud"})
        from sonomill.core import sonokeys
        real = sonokeys.get
        sonokeys.get = lambda name: ""
        try:
            res = A.run(self.cov, log=lambda *_: None, now=NIGHT)
        finally:
            sonokeys.get = real
        self.assertTrue(res["skipped"].startswith("cloud: No Cloudflare"))

    def test_fallback_only_when_comfyui_is_down(self):
        S.save({"preset": "best", "ai_where": "local", "ai_cloud_fallback": True, "ai_per_night": 1})
        up = FakeComfy()
        svc = self.service()
        A.run(self.cov, log=lambda *_: None, now=NIGHT, comfy=up, cloud=svc)
        self.assertEqual((len(up.graphs), len(svc.post.calls)), (1, 0))         # ComfyUI first when it answers

        class Down(FakeComfy):
            def alive(self):
                return False
        S.save({"ai_per_night": 5})
        res = A.run(self.cov, log=lambda *_: None, now=NIGHT, comfy=Down(), cloud=svc)
        self.assertEqual(res["done"], 2)
        self.assertEqual(len(svc.post.calls), 2)

    def test_no_fallback_by_default(self):
        S.save({"preset": "best", "ai_where": "local"})

        class Down(FakeComfy):
            def alive(self):
                return False
        svc = self.service()
        res = A.run(self.cov, log=lambda *_: None, now=NIGHT, comfy=Down(), cloud=svc)
        self.assertEqual(res["skipped"], "comfyui down")
        self.assertEqual(svc.post.calls, [])

    def test_settings(self):
        c = S.clean({})
        self.assertEqual((c["ai_where"], c["ai_cloud_fallback"], c["ai_cloud_per_day"]), ("off", False, 70))
        self.assertEqual(S.clean({"ai_where": "cloud"})["ai_where"], "cloud")


if __name__ == "__main__":
    unittest.main()
