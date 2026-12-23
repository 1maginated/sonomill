r"""Playlist box (playlistbox.py, audiomuse_client.py, audiomuse_setup.py, dashboard panel; 30 Nov 2026, section B #18).
Made-up songs in a throw-away SQLite file, a fake model, fake Wikipedia and a fake AudioMuse: nothing here touches the live
database, Navidrome, LM Studio, AudioMuse or the network.
    python -m unittest tests.test_playlistbox -v
"""
import http.server
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

from sonomill.mixes import audiomuse as amc  # noqa: E402
from sonomill.mixes import audiomuse_setup  # noqa: E402
from sonomill.mixes import playlistbox as pb  # noqa: E402

GENRES = ["Phonk", "Funk", "Brazilian Funk", "Drill", "Lo-Fi", "Classical", "J-Pop", "Gym"]


def cfg(**kw):
    c = dict(pb.DEFAULTS, enabled=True, length=10, per_artist=2, pool_factor=5)
    c.update(kw)
    return c


def song(i, artist, title, genres, lib=1):
    return {"id": "s%d" % i, "artist": artist, "title": title, "album": "", "genres": list(genres), "year": 2020,
            "key": pb.song_key(artist, title), "lib": lib}


class FakeAM:
    """AudioMuse stand-in: search() answers with rows for queries that contain a word in `table`."""
    def __init__(self, table=None, down=False):
        self.table, self.down, self.queries = table or {}, down, []

    def search(self, q, limit=50):
        self.queries.append(q)
        if self.down:
            raise amc.Unavailable("down")
        for word, rows in self.table.items():
            if word in q.lower():
                return rows[:limit]
        return []


def fake_chat(reply):
    calls = []

    def chat(url, model, system, user, schema=None, timeout=0, **k):
        calls.append({"url": url, "model": model, "system": system, "user": user})
        return reply(len(calls), user) if callable(reply) else reply
    chat.calls = calls
    return chat


# ---------------------------------------------------------------------------------------------------- recipe pieces
class Names(unittest.TestCase):
    def test_proper_names(self):
        self.assertEqual(pb.candidate_names("music to read Blue Lock to"), ["Blue Lock"])
        self.assertEqual(pb.candidate_names("Music for Attack on Titan fights"), ["Attack on Titan"])
        self.assertEqual(pb.candidate_names("Phonk for Blue Lock"), ["Blue Lock"])
        self.assertEqual(pb.candidate_names('songs like "Hunter x Hunter"')[0], "Hunter x Hunter")

    def test_nothing_to_look_up(self):
        for t in ("chill lofi for studying", "I want gym hype", "Music please", "rainy night drive"):
            self.assertEqual(pb.candidate_names(t), [], t)


class Wikipedia(unittest.TestCase):
    def test_sends_only_the_name_and_skips_misses(self):
        urls = []

        def fetch(u):
            urls.append(u)
            if "opensearch" in u:
                return ["q", ["Blue Lock"]] if "Blue" in u else ["q", []]
            return {"extract": "Blue Lock is a Japanese football manga series."}
        out = pb.wikipedia_context(["Blue Lock", "Nothing Here", "third"], fetch=fetch)
        self.assertEqual(list(out), ["Blue Lock"])
        self.assertIn("football", out["Blue Lock"])
        self.assertEqual(len([u for u in urls if "opensearch" in u]), 2)      # at most two names are looked up
        self.assertTrue(all("music" not in u.lower() for u in urls))

    def test_network_errors_are_skipped(self):
        self.assertEqual(pb.wikipedia_context(["Blue Lock"], fetch=mock.Mock(side_effect=OSError)), {})


class Repair(unittest.TestCase):
    def test_keeps_only_known_tags_and_clamps(self):
        it = pb.repair_intent({"interpretation": "x", "title": "Blue/Lock: Hype?", "genres": ["phonk", "Hyperpop", "brazilian funk"],
                               "moods": ["INTENSE", "spooky"], "energy_min": 1.4, "energy_max": "0.6",
                               "sound_descriptions": [], "seed_artists": ["A", "B", "C", "D"]}, "music to read Blue Lock to", GENRES)
        self.assertEqual(it["genres"], ["Phonk", "Brazilian Funk"])
        self.assertEqual(it["moods"], ["intense"])
        self.assertEqual((it["energy_min"], it["energy_max"]), (0.6, 1.0))      # 1.4 clamped to 1.0, then swapped
        self.assertEqual(it["sound_descriptions"], ["music to read Blue Lock to"])
        self.assertEqual(len(it["seed_artists"]), 3)
        self.assertNotIn("/", it["title"])
        self.assertEqual(it["source"], "model")

    def test_garbage_becomes_keyword_recipe(self):
        for bad in (None, [], "text", 3):
            it = pb.repair_intent(bad, "chill lofi drill", GENRES)
            self.assertEqual(it["source"], "keywords")
            self.assertIn("Lo-Fi", it["genres"])
            self.assertIn("Drill", it["genres"])
            self.assertEqual(it["sound_descriptions"], ["chill lofi drill"])

    def test_first_json_survives_think_and_fences(self):
        self.assertEqual(pb._first_json('<think>hmm</think>```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(pb._first_json('Sure! {"a": 2} done'), {"a": 2})
        self.assertIsNone(pb._first_json("no json here"))


class MakeIntent(unittest.TestCase):
    REPLY = {"interpretation": "Blue Lock is a football anime: intense, competitive", "title": "Blue Lock Focus",
             "genres": ["Phonk", "Brazilian Funk"], "moods": ["intense", "energetic"], "energy_min": 0.7, "energy_max": 1.0,
             "sound_descriptions": ["aggressive phonk with distorted 808 bass"], "unknown_names": []}

    def test_wikipedia_background_reaches_the_model_and_only_names_are_sent(self):
        sent = []
        wiki = lambda names: (sent.extend(names), {"Blue Lock": "Blue Lock: a Japanese football manga"})[1]
        chat = fake_chat(self.REPLY)
        it = pb.make_intent("music to read Blue Lock to", GENRES, cfg(), chat=chat, wiki=wiki)
        self.assertEqual(sent, ["Blue Lock"])
        self.assertIn("football manga", chat.calls[0]["user"])
        self.assertEqual(it["genres"], ["Phonk", "Brazilian Funk"])
        self.assertIn("Blue Lock", it["context"])
        self.assertEqual(len(chat.calls), 1)

    def test_knowledge_off_never_looks_up(self):
        wiki = mock.Mock(return_value={})
        pb.make_intent("music to read Blue Lock to", GENRES, cfg(knowledge="off"), chat=fake_chat(self.REPLY), wiki=wiki)
        wiki.assert_not_called()

    def test_model_unknown_names_get_a_second_pass(self):
        first = dict(self.REPLY, unknown_names=["blue lock"], genres=[])
        chat = fake_chat(lambda n, user: first if n == 1 else self.REPLY)
        wiki = mock.Mock(return_value={"blue lock": "Blue Lock: football manga"})
        it = pb.make_intent("music to read blue lock to", GENRES, cfg(), chat=chat, wiki=wiki)
        self.assertEqual(len(chat.calls), 2)
        self.assertIn("football manga", chat.calls[1]["user"])
        self.assertEqual(it["genres"], ["Phonk", "Brazilian Funk"])

    def test_big_model_route_falls_back_to_everyday_model(self):
        chat = fake_chat(lambda n, user: None if n == 1 else self.REPLY)
        noted = mock.patch("sonomill.worker.free.mark")      # with a Worker set up, "BIG" went into the server's worker-loaded.json
        noted.start()
        self.addCleanup(noted.stop)
        it = pb.make_intent("music to read Blue Lock to", GENRES, cfg(knowledge="big_model", big_model="BIG", model="SMALL"),
                            chat=chat, wiki=mock.Mock())
        self.assertEqual([c["model"] for c in chat.calls], ["BIG", "SMALL"])
        self.assertEqual(it["source"], "model")

    def test_model_down_uses_keywords(self):
        it = pb.make_intent("phonk for the gym", GENRES, cfg(knowledge="off"), chat=fake_chat(None))
        self.assertEqual(it["source"], "keywords")
        self.assertEqual(it["genres"], ["Phonk", "Gym"])

    def test_generic_words_are_not_genres(self):
        it = pb.keyword_intent("music to read Blue Lock to", GENRES + ["Music", "Songs"])
        self.assertEqual(it["genres"], [])


# ------------------------------------------------------------------------------------------------------------ finding
LIB = [song(1, "MXZI", "Montagem Coma", ["Phonk", "Brazilian Funk"]),
       song(2, "MXZI", "Montagem Tomada", ["Phonk"]),
       song(3, "MXZI", "Montagem Rave", ["Phonk"]),
       song(4, "DJ Fu", "Baile", ["Brazilian Funk"]),
       song(5, "Calm Guy", "Rain Piano", ["Classical"]),
       song(6, "Kordhell", "Murder in my Mind", ["Phonk"]),
       song(7, "Kordhell", "Murder in my Mind (Official Video)", ["Phonk"]),
       song(8, "Pop Idol", "Sparkle", ["J-Pop"])]
INTENT = {"interpretation": "", "title": "Hype", "genres": ["Phonk", "Brazilian Funk"], "moods": [], "energy_min": 0.6,
          "energy_max": 1.0, "seed_artists": [], "sound_descriptions": ["aggressive phonk"], "avoid_genres": ["Classical"],
          "unknown_names": []}


def am_rows(*pairs):
    return [{"item_id": i, "author": a, "title": t, "similarity": 0.5, "energy": e} for i, a, t, e in pairs]


class PromptIsGenreNeutral(unittest.TestCase):
    """TODO-04 (9 Dec 2026): a 4B model copies the system prompt's examples, so the fixed text must name no genre.
    The only genres it may carry are the library's own list, filled in at run time."""
    def test_fixed_prompt_names_no_genre(self):
        text = pb._system_prompt([]).lower()
        for word in ("phonk", "funk", "808", "cowbell", "drill", "trap", "gym", "anime", "hip hop", "lo-fi"):
            self.assertNotIn(word, text, word)


class Finding(unittest.TestCase):
    def test_caps_artists_dedupes_and_maps_other_library_ids(self):
        rows = am_rows(("s1", "MXZI", "Montagem Coma", 0.9), ("s2", "MXZI", "Montagem Tomada", 0.9),
                       ("s3", "MXZI", "Montagem Rave", 0.9), ("OTHERLIB-99", "Kordhell", "Murder in my Mind", 0.95),
                       ("s5", "Calm Guy", "Rain Piano", 0.1))
        got, notes = pb.find_tracks(LIB, dict(INTENT), "x", cfg(per_artist=2, length=4), client=FakeAM({"phonk": rows}))
        ids = [s["id"] for s in got]
        self.assertLessEqual(sum(1 for s in got if s["artist"] == "MXZI"), 2)
        self.assertIn("s6", ids)                                   # matched by artist + title from another library's id
        self.assertEqual(sum(1 for s in got if s["artist"] == "Kordhell"), 1)    # the (Official Video) copy is the same song
        self.assertNotIn("s5", ids)                                # avoided genre, low energy
        self.assertNotIn("s8", ids)                                # no signal at all
        self.assertEqual(notes, [])

    def test_energy_out_of_range_ranks_lower(self):
        rows = am_rows(("s4", "DJ Fu", "Baile", 0.1), ("s6", "Kordhell", "Murder in my Mind", 0.9))
        sc = pb.score_songs(LIB, dict(INTENT, genres=[], avoid_genres=[]), pb.sound_hits(INTENT, FakeAM({"phonk": rows}), 10))
        order = [s["id"] for _x, s, _w in sc]
        self.assertLess(order.index("s6"), order.index("s4"))

    def test_audiomuse_down_falls_back_to_tags_with_a_note(self):
        got, notes = pb.find_tracks(LIB, dict(INTENT), "x", cfg(), client=FakeAM(down=True))
        self.assertTrue(got)
        self.assertTrue(all("Phonk" in s["genres"] or "Brazilian Funk" in s["genres"] for s in got))
        self.assertTrue(any("not available" in n for n in notes))

    def test_never_empty(self):
        it = dict(INTENT, genres=[], avoid_genres=[], sound_descriptions=["zzz"])
        got, notes = pb.find_tracks(LIB, it, "qwertyuiop", cfg(length=5), client=FakeAM())
        self.assertEqual(len(got), 5)
        self.assertTrue(any("random" in n for n in notes))

    def test_relaxed_retry_searches_the_request_words(self):
        am = FakeAM({"blue lock": am_rows(("s4", "DJ Fu", "Baile", 0.5))})
        it = dict(INTENT, genres=[], avoid_genres=[], sound_descriptions=["zzz"])
        got, notes = pb.find_tracks(LIB, it, "music to read blue lock to", cfg(length=10), client=am)
        self.assertIn("music to read blue lock to", am.queries)
        self.assertIn("s4", [s["id"] for s in got])

    def test_rerank_reorders_but_never_adds(self):
        chosen = LIB[:4]
        chat = fake_chat({"order": [3, 99, 3, "x", 1]})
        out = pb.rerank(chosen, dict(INTENT), "x", cfg(), chat=chat)
        self.assertEqual([s["id"] for s in out], ["s3", "s1", "s2", "s4"])
        self.assertEqual(pb.rerank(chosen, dict(INTENT), "x", cfg(), chat=fake_chat(None)), chosen)


# ------------------------------------------------------------------------------------------------------------- scope
class Scope(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pbox-")
        self.con = sqlite3.connect(os.path.join(self.tmp, "nd.db"))
        c = self.con
        c.executescript("""
            create table library(id integer, name text, path text);
            create table user_library(user_id text, library_id integer);
            create table media_file(id text, title text, artist text, album text, tags text, genre text, year int,
                                    library_id int, missing int default 0);
            create table annotation(user_id text, item_id text, item_type text, starred int);
            create table playlist(id text, name text, owner_id text);
            create table playlist_tracks(id int, playlist_id text, media_file_id text);
            insert into library values (1,'Music','/music'),(2,'u2','/listeners/u2');
            insert into user_library values ('ND1',1),('ND2',2);
            insert into media_file values ('a','One','Art','', '{"genre":[{"value":"Phonk"}]}','',2020,1,0),
                                          ('b','Two','Art','', '{}','Funk',2020,1,0),
                                          ('c','Gone','Art','', '{}','',2020,1,1),
                                          ('d','Theirs','Other','', '{}','',2020,2,0),
                                          ('e','Boxed','Art','', '{}','',2020,1,0);
            insert into annotation values ('ND1','a','media_file',1),('ND2','b','media_file',1);
            insert into playlist values ('p1','Road','ND1'),('p2','[Box] Old','ND1');
            insert into playlist_tracks values (1,'p1','b'),(2,'p2','e');
        """)
        from sonomill.core import users
        self._p = mock.patch.object(users, "nd_user_id", side_effect=lambda uid, con=None: {"u1": "ND1", "u2": "ND2"}.get(uid))
        self._p.start()

    def tearDown(self):
        self._p.stop()
        self.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_server_scope_is_the_listeners_libraries_without_missing_files(self):
        ids = {s["id"] for s in pb.load_scope("u1", "server", self.con)}
        self.assertEqual(ids, {"a", "b", "e"})
        self.assertEqual({s["id"] for s in pb.load_scope("u2", "server", self.con)}, {"d"})

    def test_mine_is_likes_and_own_playlists_but_not_box_lists(self):
        self.assertEqual({s["id"] for s in pb.load_scope("u1", "mine", self.con)}, {"a", "b"})

    def test_genres_from_tags_and_column(self):
        g = {s["id"]: s["genres"] for s in pb.load_scope("u1", "server", self.con)}
        self.assertEqual(g["a"], ["Phonk"])
        self.assertEqual(g["b"], ["Funk"])
        self.assertEqual(pb.vocab(pb.load_scope("u1", "server", self.con)), ["Funk", "Phonk"])

    def test_plan_end_to_end_writes_nothing(self):
        reply = {"interpretation": "i", "title": "T", "genres": ["Phonk"], "moods": [], "energy_min": 0, "energy_max": 1,
                 "sound_descriptions": ["phonk"]}
        res = pb.plan("phonk please", "u1", "server", 5, cfg=cfg(knowledge="off"), con=self.con,
                      client=FakeAM(down=True), chat=fake_chat(reply))
        self.assertEqual(res["songs"][0]["id"], "a")
        self.assertEqual(res["uid"], "u1")
        with self.assertRaises(ValueError):
            pb.plan("  ", "u1", "server", 5, cfg=cfg(), con=self.con)


# ------------------------------------------------------------------------------------------------------------- write
class FakeND:
    user = "service"

    def __init__(self, lists):
        self.lists, self.calls = lists, []

    def playlists(self):
        return [dict(p) for p in self.lists]

    def call(self, ep, **kw):
        self.calls.append((ep, kw))
        if ep == "createPlaylist" and "name" in kw:
            p = {"id": "new1", "name": kw["name"], "owner": "service", "songs": kw["songId"]}
            self.lists.append(p)
            return {"playlist": {"id": "new1"}}
        if ep == "createPlaylist":
            for p in self.lists:
                if p["id"] == kw["playlistId"]:
                    p["songs"] = kw["songId"]
        return {}

    def songs(self, pid):
        return next(p["songs"] for p in self.lists if p["id"] == pid)


class Write(unittest.TestCase):
    RES = {"uid": "u2", "request": "r", "scope": "server", "intent": {"title": "Hype"},
           "songs": [{"id": "x"}, {"id": "y"}]}

    def setUp(self):
        from sonomill.core import users
        self.ps = [mock.patch.object(users, "nd_user_id", return_value="ND2"),
                   mock.patch.object(users, "nd_user_name", return_value="bob"),
                   mock.patch.object(pb, "_history")]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()

    def test_new_list_is_handed_to_the_listener(self):
        nd = FakeND([{"id": "o", "name": "[Box] Hype", "owner": "alice", "songs": ["z"]}])
        api = mock.Mock()
        api.playlist.return_value = {"ownerId": "SERVICE"}
        out = pb.write_playlist(dict(self.RES), nd=nd, api=api)
        self.assertEqual(out, {"name": "[Box] Hype", "id": "new1", "replaced": False, "count": 2})
        api.set_owner.assert_called_once_with("new1", "ND2", public=False)
        self.assertEqual(nd.lists[0]["songs"], ["z"])              # alice's list with the same name is untouched

    def test_same_name_of_the_same_listener_is_replaced_in_place(self):
        nd = FakeND([{"id": "mine", "name": "[Box] Hype", "owner": "bob", "songs": ["old"]}])
        api = mock.Mock()
        out = pb.write_playlist(dict(self.RES), nd=nd, api=api)
        self.assertTrue(out["replaced"])
        self.assertEqual(nd.songs("mine"), ["x", "y"])
        api.set_owner.assert_not_called()

    def test_refuses_empty(self):
        with self.assertRaises(ValueError):
            pb.write_playlist(dict(self.RES, songs=[]), nd=FakeND([]), api=mock.Mock())


# ---------------------------------------------------------------------------------------------------------- settings
class Settings(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pbcfg-"))
        self.cfg = self.tmp / "config.json"
        self._p = mock.patch.object(pb, "CONFIG_FILE", self.cfg)
        self._p.start()
        self._e = mock.patch.dict(os.environ, {}, clear=False)
        self._e.start()
        os.environ.pop("SONO_PLAYLIST_BOX_ENABLED", None)

    def tearDown(self):
        self._p.stop()
        self._e.stop()
        pb._cache.update(t=-1e9, v=None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_defaults_off_then_config_then_env(self):
        self.assertFalse(pb.settings(refresh=True)["enabled"])
        self.cfg.write_text(json.dumps({"playlist_box": {"enabled": "on", "length": 500, "knowledge": "nope", "x": 1}}))
        s = pb.settings(refresh=True)
        self.assertTrue(s["enabled"])
        self.assertEqual(s["length"], 100)
        self.assertEqual(s["knowledge"], "wikipedia")
        os.environ["SONO_PLAYLIST_BOX_ENABLED"] = "0"
        self.assertFalse(pb.settings(refresh=True)["enabled"])

    def test_bad_file_gives_defaults(self):
        self.cfg.write_text("{not json")
        self.assertEqual(pb.settings(refresh=True)["model"], pb.DEFAULTS["model"])


# --------------------------------------------------------------------------------------------------------- AudioMuse
class _Stub(http.server.BaseHTTPRequestHandler):
    answers = {}

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        code, out = self.answers.get(self.path, (404, {}))
        if self.path == "/api/clap/search":
            out = dict(out, auth=self.headers.get("Authorization"), q=body.get("query"), limit=body.get("limit"))
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST


class AudioMuseClient(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_search_sends_token_and_returns_rows(self):
        _Stub.answers = {"/api/clap/search": (200, {"results": [{"item_id": "1", "title": "t"}, {"title": "no id"}]})}
        c = amc.Client(self.url, token="T0K")
        rows = c.search("  dark   phonk ", 7)
        self.assertEqual([r["item_id"] for r in rows], ["1"])
        self.assertEqual(c._req("POST", "/api/clap/search", {"query": "a b", "limit": 3})["auth"], "Bearer T0K")

    def test_not_ready_and_not_running_are_unavailable(self):
        _Stub.answers = {"/api/clap/search": (503, {"error": "CLAP cache not loaded"})}
        with self.assertRaises(amc.Unavailable):
            amc.Client(self.url, token="").search("dark phonk")
        with self.assertRaises(amc.Unavailable):
            amc.Client("http://127.0.0.1:9", token="", timeout=2).search("dark phonk")
        self.assertFalse(amc.scan_status(amc.Client("http://127.0.0.1:9", token="", timeout=2))["up"])

    def test_scan_status(self):
        _Stub.answers = {"/api/last_task": (200, {"status": "PROGRESS", "progress": 42, "details": {"status_message": "album 3"}})}
        st = amc.scan_status(amc.Client(self.url, token=""))
        self.assertEqual((st["up"], st["status"], st["progress"], st["note"]), (True, "PROGRESS", 42, "album 3"))

    def test_feature_parsing(self):
        self.assertEqual(amc.parse_pairs("danceable:0.5, aggressive:x,relaxed:0.25"), {"danceable": 0.5, "relaxed": 0.25})
        self.assertIsNone(amc.energy_of({}))
        hi = amc.energy_of({"other_features": "aggressive:0.9,danceable:0.8,relaxed:0.1"})
        lo = amc.energy_of({"other_features": "aggressive:0.1,danceable:0.2,relaxed:0.9"})
        self.assertGreater(hi, 0.7)
        self.assertLess(lo, 0.3)
        self.assertEqual(amc.energy_of({"energy": 0.4}), 0.4)

    def test_token_read_from_env_file(self):
        tmp = Path(tempfile.mkdtemp(prefix="amenv-"))
        try:
            (tmp / ".env").write_text("X=1\nAPI_TOKEN=abc\n")
            self.assertEqual(amc._token(tmp / ".env"), "abc")
            self.assertIsNone(amc._token(tmp / "missing"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Setup(unittest.TestCase):
    def test_keeps_existing_values_and_fills_secrets(self):
        env = audiomuse_setup.plan({"API_TOKEN": "keep", "NAVIDROME_USER": "svc", "NAVIDROME_PASSWORD": "pw"}, ("other", "x"))
        self.assertEqual(env["API_TOKEN"], "keep")
        self.assertEqual(env["NAVIDROME_USER"], "svc")
        self.assertGreaterEqual(len(env["JWT_SECRET"]), 32)
        self.assertEqual(env["LYRICS_ENABLED"], "false")
        fresh = audiomuse_setup.plan({}, ("svc", "pw"))
        self.assertEqual((fresh["NAVIDROME_USER"], fresh["NAVIDROME_PASSWORD"]), ("svc", "pw"))
        self.assertNotEqual(fresh["API_TOKEN"], audiomuse_setup.plan({}, ("svc", "pw"))["API_TOKEN"])

    def test_dry_run_prints_no_secret(self):
        import io
        from contextlib import redirect_stdout
        import sonomill.accounts.navidrome  # noqa: F401  (loaded first, so there is something to patch when this test runs alone)
        fake = mock.Mock(service_login=mock.Mock(return_value=("svcuser", "S3CRETPW")), admin_login=mock.Mock())
        tmp = Path(tempfile.mkdtemp(prefix="amset-"))
        try:
            with mock.patch("sonomill.accounts.navidrome", fake), mock.patch.object(audiomuse_setup, "ENV", tmp / ".env"):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    audiomuse_setup.main([])
            out = buf.getvalue()
            self.assertNotIn("S3CRETPW", out)
            self.assertNotIn("svcuser", out)
            self.assertFalse((tmp / ".env").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------------------------------------------------- panel
class Panel(unittest.TestCase):
    def setUp(self):
        import importlib
        self.tmp = Path(tempfile.mkdtemp(prefix="pbpanel-"))
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({"music": "D:/x", "playlist_box": {"enabled": True}}))
        self.ps = [mock.patch.object(pb, "CONFIG_FILE", self.cfg)]
        for p in self.ps:
            p.start()
        pb._cache.update(t=-1e9, v=None)
        import common
        self.panel = importlib.import_module("panels.playlistbox") if (ROOT / "dashboard" / "panels" / "__init__.py").exists() \
            else self._load()
        c = sys.modules["common"]
        c.__dict__.pop("_playlistbox_board", None)
        self.ctx = mock.Mock()
        self.lp = mock.patch.object(self.panel, "_listeners", return_value=[{"uid": "u1", "name": "Me", "owner": True}])
        self.lp.start()

    def _load(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("pb_panel_test", ROOT / "dashboard" / "panels" / "playlistbox.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def tearDown(self):
        self.lp.stop()
        for p in self.ps:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _wait(self, jid):
        for _ in range(100):
            code, j = self.panel.act("job", {"job": jid}, self.ctx)
            if j["state"] != "running":
                return j
            time.sleep(0.02)
        self.fail("job did not finish")

    def test_validation(self):
        self.assertEqual(self.panel.act("plan", {"request": "x", "uid": "u1"}, self.ctx)[0], 400)
        self.assertEqual(self.panel.act("plan", {"request": "good words", "uid": "nobody"}, self.ctx)[0], 400)
        self.assertEqual(self.panel.act("nope", {}, self.ctx)[0], 404)
        self.assertEqual(self.panel.act("job", {"job": "missing"}, self.ctx)[0], 404)
        self.assertEqual(self.panel.act("save", {"job": "missing"}, self.ctx)[0], 400)

    def test_plan_then_save_with_unticked_songs(self):
        res = {"request": "r", "uid": "u1", "scope": "server", "notes": [], "took": 0.1,
               "intent": {"title": "T", "interpretation": "i", "genres": [], "moods": [], "energy_min": 0, "energy_max": 1,
                          "sound_descriptions": ["s"], "source": "model", "context": {}},
               "songs": [{"id": "a", "artist": "A", "title": "1", "album": ""}, {"id": "b", "artist": "B", "title": "2", "album": ""}]}
        with mock.patch.object(pb, "plan", return_value=res), \
                mock.patch.object(pb, "write_playlist", side_effect=lambda r: {"name": "[Box] T", "count": len(r["songs"])}) as w:
            code, out = self.panel.act("plan", {"request": "phonk for me", "uid": "u1", "scope": "mine"}, self.ctx)
            self.assertEqual(code, 202)
            j = self._wait(out["job"])
            self.assertEqual(j["state"], "done")
            self.assertEqual(j["result"]["name"], "[Box] T")
            code, saved = self.panel.act("save", {"job": out["job"], "drop": ["a"]}, self.ctx)
            self.assertEqual((code, saved["count"]), (200, 1))
            self.assertEqual([s["id"] for s in w.call_args[0][0]["songs"]], ["b"])
            self.assertEqual(self.panel.act("save", {"job": out["job"]}, self.ctx)[1], saved)    # a second click writes nothing
            self.assertEqual(w.call_count, 1)

    def test_failure_is_reported(self):
        with mock.patch.object(pb, "plan", side_effect=RuntimeError("boom")):
            code, out = self.panel.act("plan", {"request": "phonk for me", "uid": "u1"}, self.ctx)
            j = self._wait(out["job"])
        self.assertEqual(j["state"], "failed")
        self.assertIn("boom", j["error"])

    def test_off_refuses_and_switch_writes_config_keeping_other_keys(self):
        code, s = self.panel.act("switch", {"enabled": False, "knowledge": "big_model"}, self.ctx)
        self.assertEqual((code, s), (200, {"enabled": False, "knowledge": "big_model"}))
        saved = json.loads(self.cfg.read_text())
        self.assertEqual(saved["music"], "D:/x")
        self.assertEqual(saved["playlist_box"], {"enabled": False, "knowledge": "big_model"})
        self.assertEqual(self.panel.act("plan", {"request": "phonk for me", "uid": "u1"}, self.ctx)[0], 400)
        self.assertEqual(self.panel.act("switch", {"knowledge": "psychic"}, self.ctx)[0], 400)


# ---------------------------------------------------------------------------------------------- jobs and listener page
RES = {"request": "r", "uid": "u1", "scope": "server", "notes": [], "took": 0.1,
       "intent": {"title": "T", "interpretation": "i", "genres": [], "moods": [], "energy_min": 0, "energy_max": 1,
                  "sound_descriptions": ["s"], "source": "model", "context": {"Blue Lock": "long text"}},
       "songs": [{"id": "a", "artist": "A", "title": "1", "album": ""}]}


def _wait_board(board, jid, uid=None):
    for _ in range(200):
        j = board.get(jid, uid)
        if j and j["state"] != "running":
            return j
        time.sleep(0.01)
    raise AssertionError("job did not finish")


class Jobs(unittest.TestCase):
    def test_a_listener_only_sees_and_saves_their_own_search(self):
        w = mock.Mock(return_value={"name": "[Box] T", "count": 1})
        b = pb.JobBoard(planner=lambda req, uid, scope, n, log: dict(RES, uid=uid), writer=w)
        jid = b.start("phonk for me", "u1")
        j = _wait_board(b, jid, "u1")
        self.assertEqual(j["result"]["background"], ["Blue Lock"])          # names only, not the Wikipedia text
        self.assertNotIn("long text", json.dumps(j))
        self.assertIsNone(b.get(jid, "u2"))
        with self.assertRaises(ValueError):
            b.save(jid, "u2")
        w.assert_not_called()
        self.assertEqual(b.save(jid, "u1")["count"], 1)
        self.assertEqual(b.recent("u2"), [])

    def test_one_running_search_per_listener(self):
        gate = threading.Event()
        b = pb.JobBoard(planner=lambda *a, **k: (gate.wait(2), RES)[1])
        b.start("phonk for me", "u1")
        with self.assertRaises(ValueError):
            b.start("another one", "u1")
        b.start("someone else", "u2")
        gate.set()
        for bad in ("", "xy", "x" * 401):
            with self.assertRaises(ValueError):
                b.start(bad, "u3")


class ListenerPage(unittest.TestCase):
    class Err(Exception):
        def __init__(self, code, msg):
            super().__init__(msg)
            self.code = code

    def setUp(self):
        sys.path.insert(0, str(ROOT))
        import importlib
        self.bw = importlib.import_module("sonoweb.boxweb")
        self.bw._BOARD = pb.JobBoard(planner=lambda req, uid, scope, n, log: dict(RES, uid=uid),
                                     writer=lambda r: {"name": "[Box] T", "count": len(r["songs"])})
        self.ps = [mock.patch.object(pb, "settings", return_value=dict(pb.DEFAULTS, enabled=True)),
                   mock.patch.object(pb, "history", return_value=[]),
                   mock.patch.object(self.bw, "_sound", return_value={"up": True})]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()
        self.bw._BOARD = None

    def handler(self, uid):
        h = mock.Mock()
        if uid:
            h._session.return_value = {"user": {"uid": uid}}
        else:
            h._session.side_effect = self.Err(401, "Please sign in.")
        return h

    def test_uid_comes_from_the_session_not_the_request(self):
        r = self.bw.route_post(self.handler("u2"), "/api/box/plan", {"request": "phonk please", "uid": "u1"}, self.Err)
        j = _wait_board(self.bw._BOARD, r["job"])
        self.assertEqual(j["uid"], "u2")
        with self.assertRaises(self.Err) as e:
            self.bw.route_post(self.handler("u1"), "/api/box/job", {"job": r["job"]}, self.Err)
        self.assertEqual(e.exception.code, 404)
        with self.assertRaises(self.Err):
            self.bw.route_post(self.handler("u1"), "/api/box/save", {"job": r["job"]}, self.Err)
        self.assertEqual(self.bw.route_post(self.handler("u2"), "/api/box/save", {"job": r["job"]}, self.Err)["count"], 1)

    def test_signed_out_and_switched_off(self):
        with self.assertRaises(self.Err) as e:
            self.bw.route_get(self.handler(None), "/api/box", self.Err)
        self.assertEqual(e.exception.code, 401)
        self.assertTrue(self.bw.route_get(self.handler("u1"), "/api/box", self.Err)["enabled"])
        pb.settings.return_value = dict(pb.DEFAULTS, enabled=False)
        self.assertEqual(self.bw.route_get(self.handler("u1"), "/api/box", self.Err), {"enabled": False})
        with self.assertRaises(self.Err) as e:
            self.bw.route_post(self.handler("u1"), "/api/box/plan", {"request": "phonk please"}, self.Err)
        self.assertEqual(e.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
