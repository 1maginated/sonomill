r"""Roadmap item 14's acceptance test (cover review UI v2): "flagging 20 covers by keyboard only works".
Starts the real dashboard server on a temp covers folder with 20 AI covers waiting for review, opens Library > Cover review
in a headless browser and flags all 20 with the keyboard alone (F, then 1 to 6 for the issue; the card leaves and the next one has focus).
No mouse, no clicks. Then it reads the flags back from the covers folder, so the test checks what was saved, not only the page.

It needs Playwright for Python and its Chromium (pip install playwright, then python -m playwright install chromium).
Without them the test skips, so the plain test run and CI stay as they are.
    python -m unittest tests.test_cover_review_keyboard -v
"""
import sys, tempfile, threading, time, unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))

try:
    from playwright.sync_api import sync_playwright
except ImportError:                       # not installed: the test skips
    sync_playwright = None

N = 20
ISSUE_KEYS = "123456"                      # the flag menu's number keys, in the order of cover_ai_review.ISSUES


def _browser_ok():
    if sync_playwright is None:
        return False
    try:
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:
        return False


@unittest.skipUnless(_browser_ok(), "needs Playwright for Python with Chromium")
class KeyboardFlagging(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        from sonomill.covers import ai as A
        from sonomill.covers import ai_review as V
        from sonomill.covers import router as R
        import sonopaths
        import server
        server.LOG = server.Path(server.os.devnull)   # not the real dashboard.log of the folder the tests run in
        self.V = V
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cov = Path(self.tmp.name) / "covers"
        (self.cov / "ai-out").mkdir(parents=True)
        self.ids = ["kb%02d" % i for i in range(N)]
        now = int(time.time())
        st = {}
        for i, vid in enumerate(self.ids):
            b = Path(self.tmp.name) / (vid + ".jpg")
            Image.new("RGB", (640, 360), (30 + i * 9, 80, 150)).save(b, "JPEG")
            R.save_original(vid, b.read_bytes(), covers=self.cov)
            with mock.patch("time.time", return_value=now - 1000):    # queued before it was painted
                R.queue_ai(vid, {"method": "ai_outpaint", "shape": "wide_title", "why": "test"}, covers=self.cov)
            Image.new("RGB", (A.SIDE, A.SIDE), (30 + i * 9, 80, 150)).save(self.cov / "ai-out" / (vid + ".png"))
            st[vid] = {"status": "review", "t": now - (N - i)}
        A.save_state(self.cov, st)
        for p in (mock.patch.object(sonopaths, "COVERS", self.cov), mock.patch.object(V, "mp3_index", return_value={})):
            p.start()
            self.addCleanup(p.stop)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.url = "http://127.0.0.1:%d/#/library/review" % self.httpd.server_address[1]

    def _flags(self):
        """The saved flags, read back from the covers folder the way the panel lists them."""
        return {it["id"]: (it.get("flag") or {}).get("issue") for it in self.V.items(self.cov) if it["status"] == "review"}

    def test_flag_twenty_covers_with_the_keyboard_only(self):
        issues = list(self.V.ISSUES)
        with sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1280, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(self.url)
            page.wait_for_selector(".crv-card", timeout=15000)
            self.assertEqual(page.locator(".crv-card").count(), N)
            # the first card has focus on load (desktop), so the keys work without touching the page
            page.wait_for_function("document.activeElement && document.activeElement.closest('.crv-card')", timeout=5000)
            want = {}
            for i in range(N):                                                  # a flagged card leaves the list, so the next one is always the first
                vid = page.evaluate("document.activeElement.closest('.crv-card').dataset.id")
                page.keyboard.press("f")
                page.wait_for_selector(".menu", timeout=5000)
                k = ISSUE_KEYS[i % len(ISSUE_KEYS)]
                page.keyboard.press(k)
                page.wait_for_selector(".menu", state="detached", timeout=5000)
                page.wait_for_selector('.crv-card[data-id="%s"]' % vid, state="detached", timeout=5000)
                want[vid] = issues[int(k) - 1]
                if i < N - 1:
                    page.wait_for_function("document.activeElement && document.activeElement.closest('.crv-card')", timeout=5000)
            b.close()
        self.assertEqual(errors, [])
        self.assertEqual(len(want), N)
        self.assertEqual(self._flags(), want)


if __name__ == "__main__":
    unittest.main()
