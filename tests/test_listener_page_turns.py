"""1 Jan 2027: on the listener page the last press counts, also when an older answer comes in later.

The real functions of sonoweb/static run in node with answers that come back in the wrong order.
"""
import unittest
from pathlib import Path

from tests.test_look_account_js import later, look
from tests.test_per_user_look import NODE, run_node

STATIC = Path(__file__).resolve().parents[1] / "sonoweb" / "static"
WAIT = "const w = (ms) => new Promise((r) => setTimeout(r, ms)); const out = {};\n"
END = "\n.then(() => console.log(JSON.stringify(out)), (e) => { console.error(e); process.exit(1); });"


def source(name):
    return (STATIC / name).read_text(encoding="utf-8")


def part(name, start, end):
    """The text of a file from `start` up to `end`, each found once."""
    src = source(name)
    for mark in (start, end):
        assert src.count(mark) == 1, (name, mark, src.count(mark))
    return src[src.index(start):src.index(end)]


def run(pre, steps):
    return run_node(WAIT + pre + "\n(async () => {" + steps + "})()" + END)


@unittest.skipUnless(NODE, "node is not installed")
class Hearts(unittest.TestCase):
    PRE = """
      const said = [], calls = [], window = {}, CSS = { escape: String }, document = { querySelectorAll: () => [], addEventListener: () => {} }; let slow = [], no = false;
      const toast = (m) => said.push(m);
      const api = async (path, body) => { calls.push(body.on); await w(slow.shift() || 1); if (no) throw new Error("no"); return { message: "" }; };
    """
    STEPS = "const s = { id: 'a', loved: %s }, love = () => SonoLove.set(s.id, !s.loved); SonoLove.on((id, on) => { s.loved = on; });"

    def love(self, steps, loved=False):
        """The real love.js (one place for every heart on the page since 2 Jan 2027), with a list that keeps its song as mixes.js does."""
        return run(self.PRE + source("love.js") + "\nconst SonoLove = window.SonoLove;", self.STEPS % str(loved).lower() + steps)

    def test_quick_presses_end_on_the_last_one(self):
        r = self.love("slow = [40, 1, 1]; love(); love(); await w(80); out.calls = calls; out.loved = s.loved;")
        self.assertEqual(r, {"calls": [True, False], "loved": False})

    def test_a_press_that_was_taken_back_sends_nothing_more(self):
        r = self.love("slow = [40]; love(); love(); love(); await w(80); out.calls = calls; out.loved = s.loved;")
        self.assertEqual(r, {"calls": [True], "loved": True})

    def test_a_no_goes_back_to_what_the_server_has(self):
        r = self.love("no = true; love(); out.at_once = s.loved; await w(20); out.loved = s.loved; out.said = said;", loved=True)
        self.assertEqual(r, {"at_once": False, "loved": True, "said": ["no"]})


@unittest.skipUnless(NODE, "node is not installed")
class OnlineResults(unittest.TestCase):
    PRE = """
      const els = {}; let have = [];
      const el = (id) => els[id] = els[id] || { innerHTML: "", insertAdjacentHTML: (at, t) => have.push(t) };
      const $ = (s) => el(s), $$ = (s) => s.includes("data-have") ? have.map((x, i) => ({ remove: () => { have = have.filter((y) => y !== x); } })) : [];
      const esc = String, bindRequest = () => {}, onlineRow = (r) => r.title; let searchSeq = 1;
      const TIME = { ytm: 40, sc: 5 };
      const api = async (p) => { const src = /src=(\\w+)/.exec(p)[1]; await w(TIME[src]); if (TIME.fail === src) throw new Error("bad " + src);
        return { here: [{ title: "mine", artist: src }], get: [{ title: "from " + src }] }; };
    """

    def online(self, steps):
        return run(self.PRE + part("app.js", "let onlineTurn = 0;", "async function artistTop("), steps)

    def test_the_source_pressed_last_stays(self):
        r = self.online("online('q', 'ytm', 1); online('q', 'sc', 1); await w(80); out.shown = $('#rOnline').innerHTML; out.have = have.length;")
        self.assertEqual(r, {"shown": "from sc", "have": 1})

    def test_an_older_failure_stays_quiet(self):
        r = self.online("TIME.fail = 'ytm'; online('q', 'ytm', 1); online('q', 'sc', 1); await w(80); out.shown = $('#rOnline').innerHTML;")
        self.assertEqual(r, {"shown": "from sc"})

    def test_songs_you_have_are_listed_once(self):
        r = self.online("await online('q', 'sc', 1); await online('q', 'ytm', 1); out.have = have.length;")
        self.assertEqual(r, {"have": 1})


@unittest.skipUnless(NODE, "node is not installed")
class PlayerSwitch(unittest.TestCase):
    PRE = """
      const said = [], calls = []; let slow = [], refuse = null, drawn = 0, started = 0;
      const server = { on: false, orbit: true, asked: true };
      const toast = (m) => said.push(m), window = { loadHome: { redraw: () => { drawn++; } } }, document = { getElementById: () => null };
      let mine = Object.assign({}, server);
      const run = async () => { started++; };
      const api = async (p, c) => { calls.push(c); await w(slow.shift() || 1); if (refuse && refuse in c) throw new Error("no"); return Object.assign({}, Object.assign(server, c)); };
    """

    def player(self, steps):
        return run(self.PRE + part("playing.js", "  let line = Promise.resolve()", "  function card() {"), steps)

    def test_presses_arrive_in_order_and_the_last_one_counts(self):
        r = self.player("slow = [40, 1, 1]; await Promise.all([set({ on: true }), set({ on: false }), set({ on: true })]); out.calls = calls; out.mine = mine.on; out.server = server.on; out.started = started;")
        self.assertEqual(r, {"calls": [{"on": True}, {"on": False}, {"on": True}], "mine": True, "server": True, "started": 1})

    def test_one_refused_press_leaves_the_other(self):
        r = self.player("refuse = 'orbit'; await Promise.all([set({ on: true }), set({ orbit: false })]); out.on = mine.on; out.orbit = mine.orbit; out.said = said;")
        self.assertEqual(r, {"on": True, "orbit": True, "said": ["no"]})


@unittest.skipUnless(NODE, "node is not installed")
class LookWhileItLoads(unittest.TestCase):
    def test_a_change_made_before_the_account_answered_is_kept(self):
        r = look("""
          const plain = globalThis.fetch;
          globalThis.fetch = async (u, o) => { const a = await plain(u, o); if (!o || !o.method || o.method === "GET") await new Promise((r) => setTimeout(r, 60)); return a; };
          ANSWER = { enabled: true, keep: true, look: { theme: "light", wall: "none" }, pictures: {} };
          SonoLook.use("milique"); setTimeout(() => SonoLook.set("theme", "dark"), 10);
        """ + later(1200, "out.theme = root.dataset.theme; out.sent = calls.filter((c) => c.method === 'POST').map((c) => c.body.look.theme)"), fetch=True)
        self.assertEqual(r, {"theme": "dark", "sent": ["dark"]})


class PlayerSwitchKeepsForms(unittest.TestCase):
    def test_you_is_not_drawn_again(self):
        """Somebody may be typing under You while the player is switched on there: only "Your listening" changes."""
        home = source("home.js")
        self.assertIn("window.loadHome.redraw = () => { if (DATA) renderPlayer(DATA); };", home)
        body = part("home.js", "  function renderPlayer(d) {", "  function render(d) {")
        self.assertNotIn("youBody", body)
        self.assertIn("#you-listening", body)


if __name__ == "__main__":
    unittest.main()
