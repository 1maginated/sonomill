r"""sonomill/covers/lanes.py (24 Dec 2026, roadmap 77): AI covers painted by several places at once, with fake ComfyUIs and a fake
cloud service. Temp config, temp covers folder, nothing online.
    python -m unittest tests.test_cover_lanes -v
"""
import json, sys, threading, time, unittest
from collections import Counter
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sonomill.covers import ai as A  # noqa: E402
from sonomill.covers import cloud as C  # noqa: E402
from sonomill.covers import lanes as L  # noqa: E402
from sonomill.covers import router as R  # noqa: E402
from sonomill.covers import settings as S  # noqa: E402
from test_cover_ai import Base, FakeComfy, NIGHT, jpeg  # noqa: E402
from test_cover_cloud import FakePost  # noqa: E402


class Painter(FakeComfy):
    """A ComfyUI that writes down which songs it painted. wait: an Event it waits for before each cover is finished."""
    def __init__(self, wait=None, up=True, dies_after=None):
        super().__init__()
        self.wait, self.up, self.dies_after, self.songs, self.began = wait, up, dies_after, [], threading.Event()

    def alive(self):
        return self.up

    def run(self, graph):
        self.began.set()
        if self.dies_after is not None and len(self.songs) >= self.dies_after:
            self.up = False
            raise ConnectionError("connection refused")
        if self.wait is not None and not self.wait.wait(20):
            raise RuntimeError("the test never let this cover finish")
        self.songs.append(graph["2"]["inputs"]["image"][len("sonomill_"):-len(".png")])
        return super().run(graph)


class Lanes(Base):
    def setUp(self):
        super().setUp()
        self.log = []
        for p in (mock.patch.object(L, "RECHECK_S", 0.01), mock.patch.object(A, "_unload", lambda *a: None)):
            p.start(); self.addCleanup(p.stop)
        self.save(ai_also=["remote"])

    def save(self, **kw):
        S.save(dict({"preset": "best", "ai_where": "local"}, **kw))

    def add(self, *ids):
        for vid in ids:
            R.save_original(vid, jpeg(1280, 720), covers=self.cov)
            R.queue_ai(vid, {"method": "ai_outpaint", "shape": "wide_title", "why": "t"}, covers=self.cov)

    def run_it(self, comfy, now=NIGHT, **kw):
        with mock.patch.object(S, "comfyui_url", lambda raw=None: "http://192.0.2.7:8188"):
            return A.run(self.cov, log=self.log.append, now=now, comfy=comfy, **kw)


class Together(Lanes):
    def test_every_song_is_painted_once(self):
        self.add(*("s%02d" % i for i in range(12)))
        a, b = Painter(), Painter()
        res = self.run_it({"local": a, "remote": b})
        self.assertEqual(res["done"], 15)
        self.assertEqual(set(Counter(a.songs + b.songs).values()), {1})
        self.assertEqual(A.status(self.cov), {"waiting": 0, "review": 15})
        self.assertEqual(L.load(self.cov)["claims"], {})

    def test_a_slow_place_does_not_hold_up_the_other(self):
        self.add("d4", "e5")
        gate = threading.Event()
        slow, fast, out = Painter(wait=gate), Painter(), {}
        t = threading.Thread(target=lambda: out.update(self.run_it({"local": slow, "remote": fast})))
        t.start()
        for _ in range(400):                                    # the fast one does the other four meanwhile
            if slow.began.is_set() and len(fast.songs) == 4:
                break
            time.sleep(0.02)
        self.assertEqual((len(fast.songs), slow.songs), (4, []))
        gate.set()
        t.join(20)
        self.assertEqual(out["done"], 5)
        self.assertEqual(len(slow.songs), 1)

    def test_the_night_number_counts_all_places(self):
        self.add("d4", "e5", "f6")
        self.save(ai_also=["remote"], ai_per_night=4)
        a, b = Painter(), Painter()
        self.assertEqual(self.run_it({"local": a, "remote": b})["done"], 4)
        self.assertEqual(len(a.songs + b.songs), 4)

    def test_the_cloud_is_a_place_with_its_own_day_number(self):
        self.add("d4", "e5")
        self.save(ai_also=["cloud"], ai_cloud_per_day=1)
        post, local = FakePost(), Painter()
        res = self.run_it({"local": local}, cloud=C.Cloudflare("acct", "tok", post))
        self.assertEqual(res["done"], 5)
        self.assertLessEqual(len(post.calls), 1)
        self.assertEqual(len(local.songs) + len(post.calls), 5)

    def test_a_refused_cloud_key_leaves_the_others_painting(self):
        self.save(ai_also=["cloud"])
        svc = C.Cloudflare("acct", "tok", FakePost(status=403, payload={"errors": [{"message": "bad token"}]}))
        res = self.run_it({"local": Painter()}, cloud=svc)
        self.assertEqual((res["done"], res["failed"]), (3, 0))

    def test_an_error_in_one_place_stays_there(self):
        class Broken(Painter):
            def alive(self):
                raise RuntimeError("odd")
        res = self.run_it({"local": Painter(), "remote": Broken()})
        self.assertEqual(res["done"], 3)
        self.assertIn("odd", res["places"]["remote"]["why"])

    def test_dry_run_paints_nothing(self):
        a, b = Painter(), Painter()
        self.assertEqual(self.run_it({"local": a, "remote": b}, dry=True)["would"], 3)
        self.assertEqual(a.songs + b.songs, [])


class Away(Lanes):
    def test_a_computer_that_goes_away_costs_no_song_a_try(self):
        self.add("d4", "e5")
        gone, there = Painter(dies_after=0), Painter()
        there.wait = gone.began                                 # so the one that dies gets its song
        res = self.run_it({"local": there, "remote": gone})
        self.assertEqual(res["places"]["local"]["done"], 5)     # also the song the other one dropped
        self.assertEqual(A.status(self.cov), {"waiting": 0, "review": 5})

    def test_the_only_computer_going_away_leaves_the_queue_as_it_was(self):
        """Before: every song left that night failed at once, and after three such nights it was given up."""
        self.save(ai_also=[])
        gone = Painter(dies_after=1)
        self.run_it(gone)
        st = A.load_state(self.cov)
        self.assertEqual({v: s["status"] for v, s in st.items()}, {"a1": "review", "b2": "retry"})
        self.assertEqual((st["b2"]["fails"], st["b2"]["away"]), (0, 1))
        self.assertEqual([r["id"] for r in A.queue(self.cov)], ["b2", "c3"])

    def test_a_song_that_takes_the_computer_down_each_time_is_given_up(self):
        self.save(ai_also=[])
        for _ in range(9):
            self.run_it(Painter(dies_after=0))
        self.assertEqual(A.load_state(self.cov)["a1"]["status"], "failed")

    def test_a_busy_place_is_looked_at_again(self):
        gate, late = threading.Event(), Painter(up=False)
        here = Painter(wait=gate)

        def sleep(_):
            late.up = True                                      # it woke up while the first place was at work
            threading.Event().wait(0.02)
        t = threading.Thread(target=lambda: L.run_all(self.cov, S.load(True), 99, self.log.append, NIGHT,
                                                      {"local": here, "remote": late}, sleep=sleep))
        t.start()
        for _ in range(1000):
            if len(late.songs) == 2:
                break
            time.sleep(0.02)
        gate.set()
        t.join(20)
        self.assertEqual((len(here.songs), len(late.songs)), (1, 2))


class Hours(Lanes):
    def test_each_place_keeps_its_own_hours(self):
        self.save(ai_also=["remote"], ai_hours={"remote": "03:00-05:00"})
        clock = [NIGHT]                                         # 02:00
        a, b = Painter(), Painter()
        sleep = mock.Mock()
        with mock.patch.object(L, "NIGHT_S", 60):               # its hours are too far off for this run
            L.run_all(self.cov, S.load(True), 99, self.log.append, lambda: clock[0], {"local": a, "remote": b}, sleep=sleep)
        self.assertEqual((len(a.songs), b.songs), (3, []))

    def test_a_place_waits_for_its_hours(self):
        self.save(ai_also=["remote"], ai_hours={"local": "03:00-05:00", "remote": "04:00-05:00"})
        clock, naps = [NIGHT], []

        def sleep(s):
            naps.append(s)
            clock[0] = datetime(2026, 12, 2, 3, 30)
        a, b = Painter(), Painter()
        L.run_all(self.cov, S.load(True), 99, self.log.append, lambda: clock[0], {"local": a, "remote": b}, sleep=sleep)
        self.assertEqual((len(a.songs), b.songs), (3, []))
        self.assertTrue(naps)

    def test_outside_every_hour_nothing_starts(self):
        a, b = Painter(), Painter()
        res = self.run_it({"local": a, "remote": b}, now=datetime(2026, 12, 2, 12, 0))
        self.assertEqual((res["done"], a.songs + b.songs), (0, []))

    def test_until_open(self):
        self.assertEqual(L._until_open("01:00-07:00", NIGHT), 0)
        self.assertEqual(L._until_open("03:00-05:00", NIGHT), 3600)
        self.assertEqual(L._until_open("01:00-01:30", NIGHT), 23 * 3600)

    def test_whose_hours(self):
        cfg = S.clean({"ai_where": "local", "ai_also": ["cloud"], "ai_hours": {"cloud": "22:00-23:00"}})
        self.assertEqual((S.hours(cfg, "local"), S.hours(cfg, "cloud")), ("01:00-07:00", "22:00-23:00"))
        cfg = S.clean({"ai_where": "local", "ai_also": ["cloud"], "ai_hours": {"cloud": "22:00-23:00"}, "ai_quiet_hours_only": False})
        self.assertEqual((S.hours(cfg, "local"), S.hours(cfg, "cloud")), ("", "22:00-23:00"))
        one = S.clean({"ai_where": "local", "ai_hours": {"local": "22:00-23:00"}})      # one place: the quiet hours, as before
        self.assertEqual(S.hours(one, "local"), "01:00-07:00")


class Claims(Lanes):
    def test_a_song_another_run_is_painting_is_left_alone(self):
        self.save(ai_also=[])
        with L.edit(self.cov) as d:
            d["claims"]["b2"] = {"place": "remote", "t": int(time.time()), "pid": 1}
        p = Painter()
        self.run_it(p)
        self.assertEqual(p.songs, ["a1", "c3"])
        self.assertEqual(list(L.load(self.cov)["claims"]), ["b2"])      # and its claim isn't touched

    def test_a_claim_from_a_crash_ends(self):
        self.save(ai_also=[])
        with L.edit(self.cov) as d:
            d["claims"]["b2"] = {"place": "remote", "t": int(time.time()) - L.LEASE_S - 5, "pid": 1}
        p = Painter()
        self.run_it(p)
        self.assertEqual(p.songs, ["a1", "b2", "c3"])

    def test_a_broken_file_is_no_obstacle(self):
        (self.cov / L.FILE).write_text("[not json", encoding="utf-8")
        self.assertEqual(self.run_it({"local": Painter(), "remote": Painter()})["done"], 3)


class Places(Lanes):
    def test_settings(self):
        d = S.clean({})
        self.assertEqual((d["ai_also"], d["ai_hours"], d["ai_local_busy"]), ([], {}, False))
        self.assertEqual(S.clean({"ai_also": ["cloud", "moon", "local"], "ai_hours": {"local": "25:00-26:00", "cloud": " 01:00-02:00"}})["ai_also"],
                         ["local", "cloud"])
        self.assertEqual(S.clean({"ai_hours": {"local": "25:00-26:00", "cloud": " 01:00-02:00"}})["ai_hours"], {"cloud": "01:00-02:00"})
        self.assertEqual(S.clean({"ai_also": "local", "ai_hours": [1]})["ai_also"], [])
        self.assertEqual(S.places(S.clean({"ai_where": "off", "ai_also": ["cloud"]})), [])
        self.assertEqual(S.places(S.clean({"ai_where": "remote", "ai_also": ["remote", "cloud"]})), ["remote", "cloud"])

    def test_one_place_is_as_before(self):
        self.save(ai_also=[])
        p = Painter()
        self.assertEqual(self.run_it(p), {"done": 3, "failed": 0})

    def test_the_same_comfyui_twice_is_one_place(self):
        cfg = S.clean({"ai_where": "local", "ai_also": ["remote"]})
        self.assertEqual(L.places(cfg, {"comfyui_url": "http://localhost:8188/"}), ["local"])
        self.assertEqual(L.places(cfg, {"comfyui_url": "http://192.0.2.7:8188"}), ["local", "remote"])

    def test_the_cloud_stands_in_once_when_no_computer_answers(self):
        self.save(ai_also=["remote"], ai_cloud_fallback=True)
        post = FakePost()
        res = self.run_it({"local": Painter(up=False), "remote": Painter(up=False)}, cloud=C.Cloudflare("acct", "tok", post))
        self.assertEqual((res["done"], len(post.calls)), (3, 3))


class Busy(Lanes):
    def busy(self, queue=None, cpu=10, free=16):
        comfy = mock.Mock()
        comfy._req.return_value = json.dumps({"queue_running": queue or [], "queue_pending": []}).encode()
        from sonomill.ops import sysstat
        ticks = iter([(0, 0), (100 - cpu, 100)])
        with mock.patch.object(sysstat, "mem", lambda: (32 * 2 ** 30, free * 2 ** 30)), \
                mock.patch.object(sysstat, "cpu_times", lambda: next(ticks)):
            return L.busy_here(comfy, 0)

    def test_what_counts_as_busy(self):
        self.assertEqual(self.busy(), "")
        self.assertIn("1 other job", self.busy(queue=[[0, "x"]]))
        self.assertIn("95%", self.busy(cpu=95))
        self.assertIn("1.0 GB", self.busy(free=1))

    def test_only_when_asked_for(self):
        self.save(ai_also=[])
        with mock.patch.object(L, "busy_here", lambda *a: "its processor is busy (99%)"):
            self.assertEqual(self.run_it(Painter())["done"], 3)
            self.add("d4")
            self.save(ai_also=[], ai_local_busy=True)
            p = Painter()
            self.assertEqual(self.run_it(p)["done"], 0)
        self.assertEqual(p.songs, [])
        self.assertIn("processor is busy", self.log[-1])


class View(Lanes):
    def test_time_left_is_worked_out_per_place(self):
        self.add("d4", "e5", "f6")                              # 6 waiting
        now = time.time()
        with L.edit(self.cov) as d:
            d.update(started=int(now) - 600, ended=None)
            d["places"] = {"local": {"secs": [3000, 3600, 9000], "state": "painting", "song": "a1", "since": now - 600},
                           "remote": {"secs": [60, 40, 50], "state": "waiting", "why": "CPU busy (90%)", "done": 2}}
        with mock.patch.object(S, "comfyui_url", lambda raw=None: "http://192.0.2.7:8188"):
            v = L.view(self.cov, now=now)
        a, b = v["places"]
        self.assertEqual((a["usual_s"], a["left_s"], a["song"]), (3600, 3000, "a1"))
        self.assertEqual((b["usual_s"], b["left_s"], b["done"], b["why"]), (50, None, 2, "CPU busy (90%)"))
        self.assertEqual((v["running"], v["waiting"], v["left_s"]), (True, 6, 6 * 3600))

    def test_a_job_that_was_killed_is_not_running(self):
        with L.edit(self.cov) as d:
            d.update(started=int(time.time()) - 9 * 3600, ended=None)
            d["places"] = {"local": {"state": "painting", "song": "a1", "since": time.time() - 9 * 3600}}
        v = L.view(self.cov)
        self.assertEqual((v["running"], v["places"][0]["state"], v["places"][0]["song"]), (False, "idle", None))

    def test_after_a_run(self):
        self.run_it({"local": Painter(), "remote": Painter()})
        with mock.patch.object(S, "comfyui_url", lambda raw=None: "http://192.0.2.7:8188"):
            v = L.view(self.cov)
        self.assertEqual((v["running"], v["waiting"], sum(p["done"] for p in v["places"])), (False, 0, 3))

    def test_nothing_yet(self):
        v = L.view(self.cov)
        self.assertEqual((v["running"], v["left_s"]), (False, None))


class Panel(Lanes):
    """What Settings > Covers gets."""
    def get(self, **kw):
        sys.path.insert(0, str(ROOT / "dashboard"))
        from dashboard.panels import cover_settings as P
        self.save(**kw)
        with mock.patch.object(P, "_covers", lambda: self.cov), mock.patch.object(C, "configured", lambda: False):
            return P.get()

    def test_every_place_is_listed(self):
        with mock.patch.object(S, "comfyui_url", lambda raw=None: "http://192.0.2.7:8188"):
            got = self.get(ai_also=["remote"])
        self.assertEqual([p["place"] for p in got["data"]["lanes"]["places"]], ["local", "remote"])
        self.assertEqual(got["alerts"], [])

    def test_what_is_missing_is_said_for_an_extra_place_too(self):
        with mock.patch.object(S, "comfyui_url", lambda raw=None: ""):
            text = " ".join(a["text"] for a in self.get(ai_also=["remote", "cloud"])["alerts"])
        self.assertIn("no ComfyUI address", text)
        self.assertIn("no Cloudflare account ID", text)

    def test_the_page_saves_what_the_settings_know(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "coversettings.js").read_text(encoding="utf-8")
        for key in ("ai_also", "ai_hours", "ai_local_busy"):
            self.assertIn("draft." + key, js)
            self.assertIn(key, S.EDITABLE)


if __name__ == "__main__":
    unittest.main()
