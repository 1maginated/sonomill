"""14 Dec 2026 (roadmap item 26): the browser side of wallpapers per account (sonoweb/static/look.js).

Runs the real look.js in node with the fake DOM of test_per_user_look.py and a fake fetch: the phone picture, the
account copy (first frame from the cached switch, then the server's look), pushing changes while the switch is on, and
the wallpaper colours as tokens in style.css.
"""
import json
import pathlib
import re
import unittest

from tests.test_per_user_look import FAKE_DOM, LOOK, NODE, run_node

ROOT = pathlib.Path(__file__).resolve().parents[1]
STYLE = ROOT / "sonoweb" / "static" / "style.css"

FAKE_FETCH = r"""
const calls = [];
globalThis.fetch = async (url, opts) => {
  calls.push({ url: String(url), method: (opts && opts.method) || "GET", body: opts && typeof opts.body === "string" ? JSON.parse(opts.body) : null,
               header: opts && opts.headers ? opts.headers["X-Sonomill"] || "" : "" });
  return { ok: true, json: async () => globalThis.ANSWER };
};
globalThis.ANSWER = { enabled: true, keep: false, look: null, pictures: { desktop: null, mobile: null } };
"""


def look(steps, seed=None, fetch=False):
    src = LOOK.read_text(encoding="utf-8")
    pre = FAKE_DOM + (FAKE_FETCH if fetch else "globalThis.fetch = undefined;\n")
    return run_node(pre + src + "\nconst out = {};\n" + steps + "\nconsole.log(JSON.stringify(out));", seed)


def later(ms, body):
    """steps that print their result after the page's own timers ran (run_node reads the last line)."""
    return "setTimeout(() => { %s; console.log(JSON.stringify(out)); }, %d);" % (body, ms)


@unittest.skipUnless(NODE, "node is not installed")
class PhonePicture(unittest.TestCase):
    def test_phone_picture_is_its_own_property(self):
        r = look("SonoLook.use('milique'); out.wm = attrs.has('data-wall-m'); out.m = props.get('--wall-m') || ''; out.w = props.get('--wall') || '';",
                 seed={"sono.look.who": "milique", "sono.look@milique": json.dumps({"wall": "own"}),
                       "sono.look.own@milique": "data:image/jpeg;base64,DESK", "sono.look.ownm@milique": "data:image/jpeg;base64,PHONE"})
        self.assertTrue(r["wm"])
        self.assertIn("PHONE", r["m"])
        self.assertIn("DESK", r["w"])

    def test_phone_picture_only_with_your_picture(self):
        r = look("SonoLook.use('milique'); out.wm = attrs.has('data-wall-m');",
                 seed={"sono.look@milique": json.dumps({"wall": "fern"}), "sono.look.ownm@milique": "data:image/jpeg;base64,PHONE"})
        self.assertFalse(r["wm"])

    def test_another_listener_never_gets_the_phone_picture(self):
        r = look("SonoLook.use('david'); out.wm = attrs.has('data-wall-m');",
                 seed={"sono.look.who": "milique", "sono.look@milique": json.dumps({"wall": "own"}),
                       "sono.look.ownm@milique": "data:image/jpeg;base64,PHONE"})
        self.assertFalse(r["wm"])


@unittest.skipUnless(NODE, "node is not installed")
class AccountCopy(unittest.TestCase):
    def test_first_frame_uses_the_cached_account_pictures(self):
        r = look("out.w = props.get('--wall') || ''; out.m = props.get('--wall-m') || '';",
                 seed={"sono.look.who": "milique", "sono.look@milique": json.dumps({"wall": "own"}),
                       "sono.look.acct@milique": json.dumps({"enabled": True, "keep": True, "desktop": "111", "mobile": "222"})})
        self.assertIn("/sonomill/api/me/look/picture/desktop?v=111", r["w"])
        self.assertIn("/sonomill/api/me/look/picture/mobile?v=222", r["m"])

    def test_without_the_switch_account_pictures_are_not_used(self):
        r = look("out.w = props.get('--wall') || '';",
                 seed={"sono.look.who": "milique", "sono.look@milique": json.dumps({"wall": "own"}),
                       "sono.look.acct@milique": json.dumps({"keep": False, "desktop": "111"})})
        self.assertEqual(r["w"], "")

    def test_sign_in_takes_the_look_from_the_account(self):
        r = look("""
          ANSWER = { enabled: true, keep: true, look: { theme: "dark", wall: "own", glass: 30, large: true, calm: false },
                     pictures: { desktop: "9", mobile: null } };
          SonoLook.use("milique");
        """ + later(30, "out.theme = root.dataset.theme; out.w = props.get('--wall') || ''; out.keys = Object.fromEntries(_mem); out.calls = calls"),
                 fetch=True)
        self.assertEqual(r["theme"], "dark")
        self.assertIn("picture/desktop?v=9", r["w"])
        self.assertEqual(json.loads(r["keys"]["sono.look.acct@milique"])["keep"], True)
        self.assertEqual(json.loads(r["keys"]["sono.look@milique"])["glass"], 30)
        self.assertEqual([c["method"] for c in r["calls"]], ["GET"])
        self.assertTrue(r["calls"][0]["url"].endswith("/sonomill/api/me/look"))

    def test_switch_off_on_the_account_keeps_this_browsers_look(self):
        r = look("SonoLook.use('milique');" + later(30, "out.theme = root.dataset.theme || 'auto'"),
                 seed={"sono.look@milique": json.dumps({"theme": "light"})}, fetch=True)
        self.assertEqual(r["theme"], "light")

    def test_changes_are_sent_while_the_switch_is_on(self):
        r = look("""
          ANSWER = { enabled: true, keep: true, look: { theme: "auto", wall: "none" }, pictures: {} };
          SonoLook.use("milique");
          setTimeout(() => SonoLook.set("theme", "dark"), 20);
        """ + later(900, "out.calls = calls"), fetch=True)
        posts = [c for c in r["calls"] if c["method"] == "POST"]
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["body"]["keep"], True)
        self.assertEqual(posts[0]["body"]["look"]["theme"], "dark")
        self.assertEqual(posts[0]["header"], "1", "every POST carries the page header")

    def test_nothing_is_sent_when_the_switch_is_off(self):
        r = look("SonoLook.use('milique'); setTimeout(() => SonoLook.set('theme', 'dark'), 20);" + later(900, "out.calls = calls"),
                 fetch=True)
        self.assertEqual([c["method"] for c in r["calls"]], ["GET"])

    def test_signed_out_asks_nothing(self):
        r = look("SonoLook.use('');" + later(30, "out.calls = calls"), fetch=True)
        self.assertEqual(r["calls"], [])


class TonesInStyle(unittest.TestCase):
    css = STYLE.read_text(encoding="utf-8")

    def test_tones_used_for_edge_focus_and_card_wash(self):
        self.assertIn(":root[data-tones] .glass { border-color", self.css)
        self.assertIn(":root[data-tones] :focus-visible", self.css)
        self.assertIn(":root[data-tones] .glass.thick", self.css)

    def test_focus_ring_stays_mostly_ink(self):
        line = next(x for x in self.css.splitlines() if x.startswith(":root[data-tones] :focus-visible"))
        self.assertIn("var(--tone-2) 35%, var(--ink)", line)

    def test_tones_never_reach_text_buttons_or_the_brand(self):
        bare = re.sub(r"/\*.*?\*/", "", self.css, flags=re.DOTALL)
        uses = [x for x in bare.splitlines() if "--tone-" in x]
        self.assertTrue(uses)
        for x in uses:
            self.assertNotIn("brand", x)
            self.assertFalse(x.lstrip().startswith(("button", ".tab", ".seg", "color:")), x)
            self.assertNotRegex(x, r"(?<![-\w])color\s*:", x)

    def test_phone_picture_by_media_query(self):
        self.assertIn("@media (max-width: 720px) { :root[data-wall-m] .wall", self.css)


if __name__ == "__main__":
    unittest.main()
