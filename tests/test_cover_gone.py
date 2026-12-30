"""Covers of songs that left the library (28 Dec 2026): hidden from Library > Cover review, never deleted, and not painted; and
every cover there names its song. Song files here are empty, since only their names count.
    python -m unittest tests.test_cover_gone -v
"""
import importlib.util, json, os, shutil, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "dashboard"), str(ROOT / "tests")]

from sonomill.covers import ai as A  # noqa: E402
from sonomill.covers import ai_review as V  # noqa: E402
from sonomill.covers import changes as C  # noqa: E402
from sonomill.covers import lanes as L  # noqa: E402
from sonomill.covers import settings as S  # noqa: E402
from sonomill.core import users  # noqa: E402
from test_cover_ai import NIGHT  # noqa: E402

STATES = {"ready": "review", "skipped": "rejected", "broken": "failed", "again": "retry", "queued": None}


class Base(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        self.cov, self.lib = t / "covers", t / "lib"
        (self.cov / "ai-out").mkdir(parents=True)
        (self.lib / "Main").mkdir(parents=True)
        (t / "config.json").write_text("{}", encoding="utf-8")
        for p in (mock.patch.object(S, "CONFIG", t / "config.json"), mock.patch.object(C, "_lib", side_effect=lambda lib=None: Path(lib or self.lib)),
                  mock.patch("sonopaths.LIB", self.lib), mock.patch("sonomill.core.ndread.connect", side_effect=self.connect),
                  mock.patch.object(users, "CONFIG", t / "users.json")):
            p.start()
            self.addCleanup(p.stop)
        self.nd, self.reads = [(1, "Main/somebody.mp3", "Some Song", "Somebody", 0)], []
        self.addCleanup(S.load, True)
        S._cache["v"] = None
        self.read_again()
        self.addCleanup(self.read_again)
        # for every state a song that is there and one that isn't
        self.t, st = int(time.time()) - 900, {}
        with open(self.cov / "ai-queue.jsonl", "w", encoding="utf-8") as f:
            for name, state in STATES.items():
                for vid in ("in_" + name, "out_" + name):
                    f.write(json.dumps({"id": vid, "t": self.t - 60, "shape": "wide", "method": "ai_outpaint"}) + "\n")
                    if state:
                        st[vid] = {"status": state, "t": self.t}
                        Image.new("RGB", (32, 32)).save(self.cov / "ai-out" / (vid + ".png"))
                self.song("Main/in_%s.mp3" % name)
        A.save_state(self.cov, st)
        self.addCleanup(self.look_again)

    def connect(self, **kw):
        """Navidrome's database with the songs in self.nd: (library, path, title, artist, missing). None: it can't be read."""
        self.reads.append(kw)
        if self.nd is None:
            raise RuntimeError("SQLite backup failed after 3 attempts")
        con = sqlite3.connect(":memory:")
        con.executescript("create table library (id integer, path text); insert into library values (1, '/music'), (2, '/listeners/u2');"
                          "create table media_file (library_id integer, path text, title text, artist text, missing integer);")
        con.executemany("insert into media_file values (?, ?, ?, ?, ?)", self.nd)
        return con

    def read_again(self):
        C._names.update(t=0.0, rel={}, stem={}, ids=None, tried=0.0, why="")

    def look_again(self):
        V._MP3.update(t=0.0, lib=None, map={}, whole=None)

    def song(self, rel):
        p = self.lib / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")
        self.look_again()
        return p

    def hidden(self):
        self.look_again()
        return sorted(i["id"] for i in V.items(self.cov) if i.get("gone"))


class GoneTest(Base):
    OUT = sorted("out_" + n for n in STATES)

    def test_a_song_that_left_hides_its_cover_and_brings_it_back(self):
        before = {p.name: p.read_bytes() for p in self.cov.rglob("*") if p.is_file()}
        self.assertEqual(self.hidden(), self.OUT)
        self.song("Main/out_ready.mp3")
        self.assertEqual(self.hidden(), [v for v in self.OUT if v != "out_ready"])
        self.assertEqual({p.name: p.read_bytes() for p in self.cov.rglob("*") if p.is_file()}, before)      # nothing deleted or changed

    def test_moved_on_trial_or_another_kind_of_file_is_not_gone(self):
        self.song("_store/out_ready.mp3")
        self.song("Discovery Trial/out_skipped.mp3")
        self.song("Sources/Someone/out_broken.opus")
        (self.lib / "Discovery Trial" / "out_again.lrc").write_text("only its lyrics are left", encoding="utf-8")
        self.assertEqual(self.hidden(), ["out_again", "out_queued"])

    def test_a_song_navidrome_plays_is_not_gone(self):
        self.nd.append((2, "out_ready.mp3", "A", "B", 0))
        self.nd.append((2, "out_queued.mp3", "A", "B", 1))                      # Navidrome knows it, and that its file left
        self.assertEqual(self.hidden(), [v for v in self.OUT if v != "out_ready"])

    def test_a_listeners_song_is_not_gone_while_titles_are_hidden_from_admins(self):
        self.nd.append((2, "out_ready.mp3", "Private", "Somebody", 0))
        users.CONFIG.write_text('{"hide_listener_titles": true}', encoding="utf-8")
        self.assertNotIn("out_ready", self.hidden())
        self.assertNotIn("out_ready", C._load_names()["stem"])                  # its title stays private

    def test_navidrome_that_cannot_be_read_hides_nothing(self):
        for nd in (None, []):                                                   # an error, and a database without a song
            self.nd = nd
            self.read_again()
            self.assertEqual(self.hidden(), [])
            self.assertTrue(C._names["why"])

    def test_a_read_that_stops_halfway_hides_nothing(self):
        real = self.connect

        def broken(**kw):
            con = real(**kw)

            class Half:
                close = con.close

                def execute(self, *a):
                    yield from con.execute(*a)
                    raise sqlite3.DatabaseError("database disk image is malformed")
            return Half()
        with mock.patch("sonomill.core.ndread.connect", side_effect=broken):
            self.assertEqual(self.hidden(), [])

    def test_one_bad_read_is_over_soon_and_keeps_the_names(self):
        self.assertEqual(self.hidden(), self.OUT)
        good, self.nd = self.nd, None
        C._names["t"] = C._names["tried"] = time.time() - C.NAMES_TTL - 1
        self.assertEqual(self.hidden(), [])
        self.assertEqual(C._load_names()["stem"]["somebody"], ("Some Song", "Somebody"))
        n, self.nd = len(self.reads), good
        self.assertEqual(self.hidden(), [])                                     # not asked again at once: a try can take seconds
        self.assertEqual(len(self.reads), n)
        C._names["tried"] -= C.NAMES_RETRY + 1
        self.assertEqual(self.hidden(), self.OUT)

    def test_a_song_newer_than_navidromes_list_is_not_gone(self):
        self.assertEqual(self.hidden(), self.OUT)
        with open(self.cov / "ai-queue.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": "listeners_new", "t": C._names["t"] - 60}) + "\n")
        self.assertNotIn("listeners_new", self.hidden())

    def test_a_drive_that_is_away_hides_nothing(self):
        away = self.lib.with_name("away")
        self.lib.rename(away)
        self.assertEqual(self.hidden(), [])
        self.lib.mkdir()                                                        # its folder is there, and empty
        self.assertEqual(self.hidden(), [])
        self.lib.rmdir()
        away.rename(self.lib)
        self.assertEqual(self.hidden(), self.OUT)

    def test_a_folder_that_cannot_be_read_hides_nothing(self):
        real = os.scandir

        def scandir(p="."):
            if str(p).endswith("Second drive"):
                raise OSError("the device is not ready")
            return real(p)
        self.song("Second drive/x.mp3")
        with mock.patch("os.scandir", scandir):
            self.assertEqual(self.hidden(), [])

    def test_most_songs_gone_is_not_believed(self):
        with open(self.cov / "ai-queue.jsonl", "a", encoding="utf-8") as f:
            f.writelines(json.dumps({"id": "x%d" % n, "t": self.t}) + "\n" for n in range(30))
        self.assertEqual(self.hidden(), [])

    def test_a_song_queued_after_the_last_look_is_looked_for(self):
        self.assertEqual(self.hidden(), self.OUT)
        with open(self.cov / "ai-queue.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": "fresh", "t": time.time() + 1}) + "\n")
        (self.lib / "Main" / "fresh.mp3").write_bytes(b"")
        self.assertNotIn("fresh", [i["id"] for i in V.items(self.cov) if i.get("gone")])


class PaintTest(Base):
    def test_the_night_job_leaves_them_queued(self):
        S.save({"preset": "best", "ai_where": "local"})
        painted, logs = [], []

        def paint(vid, row, cfg, comfy, covers, note, before=None):
            painted.append(vid)
            note.update(seam={"score": 0}, start="grey", tries=1, box=[0, 0, 1, 1])
        with mock.patch.object(A, "paint", paint):
            A.run(self.cov, log=logs.append, now=NIGHT, comfy=mock.Mock(alive=lambda: True), lib=self.lib)
        self.assertEqual(sorted(painted), ["in_again", "in_queued"])
        self.assertTrue(any("2 waiting songs aren't in the library" in m for m in logs), logs)
        self.assertEqual(sorted(r["id"] for r in A.queue(self.cov)), ["out_again", "out_queued"])          # still there for later
        self.song("Main/out_queued.mp3")
        self.assertEqual([r["id"] for r in A.to_paint(self.cov)], ["out_queued"])

    def test_every_count_of_waiting_songs_agrees(self):
        self.assertEqual(A.status(self.cov)["waiting"], 2)
        self.assertEqual(L.view(self.cov)["waiting"], 2)
        self.assertEqual({i["id"]: i.get("place") for i in V.items(self.cov) if "place" in i},
                         {"in_again": 1, "in_queued": 2, "out_again": None, "out_queued": None})

    def test_one_painted_elsewhere_waits_for_its_song(self):
        (self.cov / "out").mkdir()
        for vid in ("in_queued", "out_queued"):
            Image.new("RGB", (32, 32)).save(self.cov / "out" / (vid + ".png"))
        self.assertEqual(A.adopt_outside(self.cov, lib=self.lib), ["in_queued"])
        self.song("Main/out_queued.mp3")
        self.assertEqual(A.adopt_outside(self.cov, lib=self.lib), ["out_queued"])


class PanelTest(Base):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("panel_cover_review_gone", ROOT / "dashboard" / "panels" / "cover_review_ai.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)
        p = mock.patch.object(self.P, "_covers", return_value=self.cov)
        p.start()
        self.addCleanup(p.stop)

    def ask(self, status):
        code, r = self.P.act("list", {"status": status}, mock.Mock())
        self.assertEqual(code, 200)
        return r

    def test_the_list_leaves_them_out_and_says_how_many(self):
        for status, ids in (("review", ["in_ready"]), ("waiting", ["in_again", "in_queued"]), ("failed", ["in_broken"]), ("rejected", ["in_skipped"])):
            r = self.ask(status)
            self.assertEqual(([i["id"] for i in r["items"]], r["all_ids"], r["total"]), (ids, ids, len(ids)))
            self.assertEqual((r["counts"]["status"][status], r["hidden"][status]), (len(ids), len(ids)))

    def test_a_bad_read_is_in_the_log(self):
        self.nd, ctx = None, mock.Mock()
        r = self.P.act("list", {"status": "review"}, ctx)[1]
        self.assertEqual((sorted(i["id"] for i in r["items"]), r["hidden"]), (["in_ready", "out_ready"], {}))
        self.assertIn("SQLite backup failed", str(ctx.log.call_args_list))

    def test_the_number_beside_the_page(self):
        import feedkit
        feedkit._cache.pop("cover_review.gone", None)
        self.addCleanup(feedkit._cache.pop, "cover_review.gone", None)
        V.items(self.cov)                                                       # the library has been looked at
        self.assertEqual(self.P.feed()["metrics"]["covers_to_review"], 1)
        with mock.patch("sonomill.covers.vision.model_name", return_value=""):
            self.assertIn("1 ready for review", self.P.get()["summary"])

    def test_every_cover_names_its_song(self):
        self.nd.append((1, "Main/in_ready.mp3", "Night Harbour", "Kaito Mori", 0))
        self.assertEqual({k: self.ask("review")["items"][0][k] for k in ("title", "artist")}, {"title": "Night Harbour", "artist": "Kaito Mori"})
        with mock.patch.object(C, "_own_tags", return_value=("From the file", "Someone")):
            self.assertEqual([(i["title"], i["artist"]) for i in self.ask("waiting")["items"]], [("From the file", "Someone")] * 2)
        self.assertEqual(self.ask("failed")["items"][0]["title"], "")             # no name anywhere: the page shows the id

    def test_the_page_shows_the_names(self):
        js = (ROOT / "dashboard/static/app/js/pages/coverreview.js").read_text(encoding="utf-8")
        card, large = js.split("function card(it, i)")[1].split("function drawGrid")[0], js.split("function compare(i)")[1].split("function compareSong")[0]
        for part in (card, large):
            self.assertIn("songName(it)", part)
            self.assertIn("esc(it.artist)", part)
        self.assertIn("S.hidden[S.status]", js)


if __name__ == "__main__":
    unittest.main()
