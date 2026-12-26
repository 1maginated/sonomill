r"""Roadmap 84b (24 Dec 2026): paste a YouTube, Spotify, Apple Music or Shazam link in Find and get the song.

The song's id is read from the link and looked up where that is allowed; the address itself is never opened, and Spotify and
Shazam are never contacted. Nothing is requested by pasting: the page shows the song and the listener presses Request.
"""
import json
import sys
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_per_user_look import NODE, run_node  # noqa: E402
from test_sonoweb import Temp, item  # noqa: E402

from sonoweb import reqqueue, songlink, songsearch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SID = "4uLU6hMCjMI75M1A2tKUQC"
VID = "dQw4w9WgXcQ"
APPLE = {"results": [{"wrapperType": "collection", "collectionName": "x"},
                     {"wrapperType": "track", "kind": "song", "trackName": "One More Time", "artistName": "Daft Punk",
                      "collectionName": "Discovery", "trackTimeMillis": 320357}]}
REC = "11111111-2222-3333-4444-555555555555"


def spotify_mb(path, params):
    if path == "url":
        assert params["resource"] == "https://open.spotify.com/track/" + SID
        return {"relations": [{"type": "streaming", "ended": True, "recording": {"id": "old", "title": "Old"}},
                              {"type": "free streaming", "recording": {"id": REC, "title": "One More Time", "length": 320000}}]}
    assert path == "recording/" + REC
    return {"title": "One More Time", "length": 320000, "artist-credit": [{"name": "Daft Punk", "joinphrase": ""}]}


class Parse(unittest.TestCase):
    def check(self, text, service, kind, ident=""):
        p = songlink.parse(text)
        self.assertEqual((p["service"], p["kind"], p["id"]), (service, kind, ident), text)
        return p

    def test_youtube(self):
        for t in ("https://www.youtube.com/watch?v=%s&list=RD%s", "https://youtu.be/%s?si=abc", "https://m.youtube.com/watch?app=x&v=%s",
                  "youtube.com/watch?v=%s", "https://www.youtube.com/embed/%s", "https://www.youtube.com/live/%s?feature=share",
                  "look at this https://youtu.be/%s."):
            self.assertFalse(self.check(t.replace("%s", VID), "youtube", "track", VID)["music"])
        self.assertTrue(self.check("https://music.youtube.com/watch?v=%s&feature=share" % VID, "youtube", "track", VID)["music"])
        self.check("https://www.youtube.com/playlist?list=PL123", "youtube", "playlist")
        self.check("https://www.youtube.com/shorts/" + VID, "youtube", "short")
        self.check("https://www.youtube.com/watch?v=short", "youtube", "other")
        self.check("https://www.youtube.com/@artist", "youtube", "other")

    def test_spotify(self):
        for t in ("https://open.spotify.com/track/%s?si=1", "https://open.spotify.com/intl-de/track/%s", "spotify:track:%s",
                  "open.spotify.com/track/%s", "https://open.spotify.com/embed/track/%s"):
            self.check(t % SID, "spotify", "track", SID)
        self.check("https://open.spotify.com/album/" + SID, "spotify", "album", SID)
        self.check("https://spotify.link/abcDEF", "spotify", "shortlink")

    def test_apple(self):
        p = self.check("https://music.apple.com/tt/album/discovery/697194953?i=697195787", "apple", "track", "697195787")
        self.assertEqual((p["country"], p["slug"]), ("tt", ""))                  # that name is the album's
        p = self.check("https://music.apple.com/us/song/one-more-time/697195787", "apple", "track", "697195787")
        self.assertEqual(p["slug"], "one more time")
        self.check("https://music.apple.com/us/album/discovery/697194953", "apple", "album")
        self.check("https://music.apple.com/us/playlist/hits/pl.abc", "apple", "playlist")
        self.check("https://www.apple.com/iphone/", "other", "other")

    def test_shazam(self):
        p = self.check("https://www.shazam.com/en-gb/song/697195787/one-more-time", "shazam", "track", "697195787")
        self.assertEqual((p["country"], p["slug"]), ("gb", "one more time"))
        p = self.check("I used Shazam to discover One More Time by Daft Punk. https://www.shazam.com/track/5933917/one-more-time",
                       "shazam", "track")
        self.assertEqual(p["slug"], "one more time")

    def test_line_breaks_the_box_dropped(self):
        p = self.check("Bohemian Rhapsody by Queenhttps://open.spotify.com/track/" + SID, "spotify", "track", SID)
        self.assertEqual(p["words"], "Bohemian Rhapsody by Queen")

    def test_a_look_alike_address_is_not_the_service(self):
        for t in ("https://evilyoutube.com/watch?v=" + VID, "https://youtube.com.evil.example/watch?v=" + VID,
                  "https://youtube.com@evil.example/watch?v=" + VID, "http://127.0.0.1/track/" + SID):
            self.assertEqual(songlink.parse(t)["service"], "other", t)

    def test_words_are_not_links(self):
        for t in ("", "daft punk", "youtube", "spotify.com", "AC/DC thunderstruck", "1/2 a song", "me@youtube.com/x"):
            self.assertIsNone(songlink.parse(t), t)

    def test_names_in_shared_words(self):
        for words, title, artist in (("I used Shazam to discover Mr. Brightside by The Killers.", "Mr. Brightside", "The Killers"),
                                     ("Here\u2019s a song for you\u2026 Stand by Me by Ben E. King", "Stand by Me", "Ben E. King")):
            self.assertEqual(songlink.named_in(words), {"title": title, "artist": artist})
        self.assertIsNone(songlink.named_in("Check this out"))


class Find(Temp):
    def setUp(self):
        super().setUp()
        self.asked, self.searched = [], []
        self.apple = APPLE
        self.wikidata = lambda url: {"query": {"search": []}}                       # nothing listed there
        rows = [item("aaaaaaaaaaa", "Daft Punk", "One More Time (Live)", 400), item("bbbbbbbbbbb", "Daft Punk", "One More Time", 320),
                item("ccccccccccc", "Somebody", "Another", 100)]

        def http(url):
            self.asked.append(url)
            if url.startswith("https://www.wikidata.org/"):
                return self.wikidata(url)
            if isinstance(self.apple, Exception):
                raise self.apple
            return self.apple

        def online(q, src, cfg=None, con=None):
            self.searched.append((src, q))
            return rows if src == "ytm" else []
        for p in (mock.patch.object(songlink, "_http_json", http), mock.patch.object(songlink, "_mb", spotify_mb),
                  mock.patch.object(songsearch, "online", online)):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, text):
        with self.assertRaises(songlink.Ask) as c:
            songlink.find(text)
        return str(c.exception)

    def test_spotify_goes_by_musicbrainz_and_never_asks_spotify(self):
        got = songlink.find("https://open.spotify.com/track/" + SID)
        self.assertEqual(got["song"], {"artist": "Daft Punk", "title": "One More Time", "duration": 320})
        self.assertEqual(got["results"][0]["ext_id"], "bbbbbbbbbbb")                # the studio song, not the live one
        self.assertEqual([r["best"] for r in got["results"]], [True, False, False])
        self.assertEqual(self.searched, [("ytm", "Daft Punk One More Time")])
        self.assertEqual(self.asked, [])
        with mock.patch.object(songlink, "_mb", side_effect=AssertionError("asked again")):
            songlink.find("https://open.spotify.com/track/%s?si=other" % SID)       # a found song is remembered

    def test_spotify_link_nobody_listed(self):
        with mock.patch.object(songlink, "_mb", return_value={"_error": "HTTPError", "_missing": True}):
            self.assertIn("Type the song and artist", self.ask("https://open.spotify.com/track/" + SID))
            got = songlink.find("One More Time by Daft Punk https://open.spotify.com/track/" + SID)
            self.assertEqual(got["song"]["artist"], "Daft Punk")                   # the shared words say it
        with mock.patch.object(songlink, "_mb", return_value={"_error": "HTTPError"}):
            self.assertIn("didn't answer", self.ask("https://open.spotify.com/track/" + SID))

    def test_wikidata_is_asked_when_musicbrainz_does_not_have_the_link(self):
        for mb in ({"_error": "HTTPError", "_missing": True}, {"_error": "HTTPError"}):    # not listed; no answer
            self.asked.clear()
            with mock.patch.object(songlink, "_mb", return_value=mb), mock.patch.object(songsearch, "_cache_get", return_value=None):
                self.wikidata = wikidata(item_of([link(SID)], who=["Q1"], long=("+320", "Q11574")), Q1="Daft Punk")
                got = songlink.find("https://open.spotify.com/track/%s?si=abc" % SID)
            self.assertEqual(got["song"], {"artist": "Daft Punk", "title": "One More Time", "duration": 320})
            self.assertTrue(got["results"][0]["best"])
            self.assertEqual({urllib.parse.urlsplit(u).hostname for u in self.asked}, {"www.wikidata.org"})
            self.assertIn("haswbstatement%3AP2207%3D" + SID, self.asked[0])
            self.assertNotIn("abc", " ".join(self.asked))                          # only the song's id goes out

    def test_wikidata_not_answering_leads_to_typing(self):
        def down(url):
            raise OSError("no answer")
        for wd in (down, lambda url: {"error": {"code": "internal_api_error"}}, lambda url: [], lambda url: {"query": None}):
            self.wikidata = wd
            with mock.patch.object(songlink, "_mb", return_value={"_error": "HTTPError", "_missing": True}):
                self.assertIn("Type the song and artist", self.ask("https://open.spotify.com/track/" + SID))

    def test_apple_music(self):
        got = songlink.find("https://music.apple.com/tt/album/discovery/697194953?i=697195787")
        self.assertEqual((got["song"]["title"], got["song"]["duration"]), ("One More Time", 320))
        self.assertEqual(self.asked, ["https://itunes.apple.com/lookup?id=697195787&country=tt"])
        self.apple = {"results": []}
        got = songlink.find("https://music.apple.com/us/song/some-song/123")
        self.assertEqual(got["song"], {"artist": "", "title": "some song", "duration": 0})
        self.assertFalse(any(r["best"] for r in got["results"]))                   # a bare name can't say which one is right
        self.assertIn("Apple Music", self.ask("https://music.apple.com/us/album/x/1?i=2"))

    def test_shazam(self):
        got = songlink.find("https://www.shazam.com/song/697195787/one-more-time")
        self.assertEqual(got["song"]["artist"], "Daft Punk")
        got = songlink.find("https://www.shazam.com/song/697195787/smells-like-teen-spirit")
        self.assertEqual(got["song"]["title"], "smells like teen spirit")          # another song's number: go by the name
        n = len(self.asked)
        got = songlink.find("I used Shazam to discover One More Time by Daft Punk. https://www.shazam.com/track/5933917/x")
        self.assertEqual((got["song"]["artist"], len(self.asked)), ("Daft Punk", n))
        self.apple = OSError("down")
        self.assertEqual(songlink.find("https://www.shazam.com/song/1/one-more-time")["song"]["title"], "one more time")

    def test_youtube_is_that_very_video(self):
        class YT:
            def get_song(self, vid):
                return {"videoDetails": {"videoId": vid, "title": "One More Time", "author": "Daft Punk", "lengthSeconds": "321",
                                         "musicVideoType": "MUSIC_VIDEO_TYPE_ATV"}}
        with mock.patch.object(songsearch, "_ytmusic", YT):
            got = songlink.find("https://music.youtube.com/watch?v=" + VID)
        self.assertEqual([(r["source"], r["ext_id"], r["duration"], r["best"]) for r in got["results"]], [("ytm", VID, 321, True)])
        self.assertEqual(self.searched, [])
        self.assertIsNone(reqqueue.check_item(got["results"][0]))

    def test_youtube_through_ytdlp_live_and_private(self):
        def run(info):
            return mock.patch.object(songsearch, "_ytdlp_json", return_value=info)
        with mock.patch.object(songsearch, "_ytmusic", side_effect=ImportError):
            with run({"title": "Daft Punk - One More Time (Official Video)", "channel": "x", "duration": 321.5}):
                got = songlink.find("https://youtu.be/" + VID)
            self.assertEqual(got["song"], {"artist": "Daft Punk", "title": "One More Time", "duration": 321})
            with run({"title": "Radio", "channel": "x", "live_status": "is_live"}):
                self.assertIn("live stream", self.ask("https://youtu.be/abcdefghijk"))
            with run({}):
                self.assertIn("private or removed", self.ask("https://youtu.be/abcdefghijl"))

    def test_youtube_switched_off(self):
        self.set_cfg(requests={"youtube_music": False})
        self.assertIn("switched off", self.ask("https://youtu.be/" + VID))

    def test_links_that_are_not_one_song_say_what_to_do(self):
        for text, words in (("https://vm.tiktok.com/ZM123/", "Add Song"), ("https://www.tiktok.com/@a/video/1", "Add Song"),
                            ("https://open.spotify.com/playlist/" + SID, "Your source playlists"),
                            ("https://www.youtube.com/playlist?list=PL1", "Your source playlists"),
                            ("https://open.spotify.com/album/" + SID, "whole album"), ("https://spotify.link/abc", "Type the song"),
                            ("https://www.youtube.com/shorts/" + VID, "clip"), ("https://example.com/x", "Links from YouTube")):
            self.assertIn(words, self.ask(text), text)
        self.assertEqual((self.asked, self.searched), ([], []))


OTHER = "0DiWol3AO6WpXZgp0goxAV"


def link(sid, who=None, rank="normal"):
    c = {"mainsnak": {"snaktype": "value", "property": "P2207", "datavalue": {"value": sid, "type": "string"}}, "rank": rank}
    return dict(c, qualifiers={"P175": [{"snaktype": "value", "datavalue": {"value": {"id": who}}}]}) if who else c


def item_of(links, who=(), long=None, titles=("One More Time",), label="One More Time (label)"):
    """A song on Wikidata, as wbgetentities gives it (doc.wikimedia.org/Wikibase, "JSON")."""
    said = lambda v: {"mainsnak": {"snaktype": "value", "datavalue": {"value": v}}, "rank": "normal"}
    claims = {"P2207": links, "P175": [said({"entity-type": "item", "id": q}) for q in who],
              "P1476": [said({"text": t, "language": "en"}) for t in titles]}
    if long:
        claims["P2047"] = [said({"amount": long[0], "unit": "http://www.wikidata.org/entity/" + long[1]})]
    return {"type": "item", "id": "Q100", "claims": claims, "labels": {"en": {"language": "en", "value": label}} if label else {}}


def wikidata(song, **names):
    def answer(url):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        if q["action"] == "query":
            return {"query": {"search": [{"ns": 0, "title": "Q100"}]}}
        if q["ids"] == "Q100":
            return {"entities": {"Q100": song}}
        return {"entities": {i: {"id": i, "labels": {"mul": {"language": "mul", "value": names[i]}}} if i in names
                             else {"id": i, "missing": ""} for i in q["ids"].split("|")}}
    return answer


class Wikidata(unittest.TestCase):
    """Roadmap 84h (25 Dec 2026): the second open list of Spotify links. Its answers are made up here, in the documented shape."""
    def info(self, song, **names):
        with mock.patch.object(songlink, "_http_json", wikidata(song, **names)):
            return songlink.wikidata_info(SID)

    def test_a_duet_names_both(self):
        got = self.info(item_of([link(SID)], who=["Q1", "Q2"], long=("+3.5", "Q7727")), Q1="A", Q2="B")
        self.assertEqual(got, {"artist": "A & B", "title": "One More Time", "duration": 210})

    def test_a_song_many_have_sung_says_whose_only_when_the_link_does(self):
        both = [link(OTHER), link(SID)]
        self.assertEqual(self.info(item_of(both, who=["Q1", "Q2"], long=("+320", "Q11574")), Q1="A", Q2="B"),
                         {"artist": "", "title": "One More Time", "duration": 0})   # which version isn't said, so no guess
        self.assertEqual(self.info(item_of([link(OTHER, "Q1"), link(SID, "Q2")], who=["Q1", "Q2"]), Q1="A", Q2="B")["artist"], "B")
        self.assertEqual(self.info(item_of([link(SID)], who=["Q1", "Q2", "Q3", "Q4"]), Q1="A")["artist"], "")

    def test_only_that_very_link_counts(self):
        self.assertIsNone(self.info(item_of([link(SID.swapcase())], who=["Q1"]), Q1="A"))
        self.assertIsNone(self.info(item_of([link(SID, rank="deprecated")], who=["Q1"]), Q1="A"))

    def test_the_title_is_the_songs_own_else_its_label(self):
        self.assertEqual(self.info(item_of([link(SID)], titles=()))["title"], "One More Time (label)")
        self.assertEqual(self.info(item_of([link(SID)], titles=("a", "b")))["title"], "One More Time (label)")
        self.assertIsNone(self.info(item_of([link(SID)], titles=(), label="")))

    def test_a_length_in_another_unit_is_left_out(self):
        self.assertEqual(self.info(item_of([link(SID)], long=("+3", "Q25235")))["duration"], 0)


class MusicBrainz404(unittest.TestCase):
    def test_a_link_it_does_not_have_is_asked_once(self):
        import tempfile
        from sonomill.fetch import extsources
        n = []

        def get(url, ua, timeout=30):
            n.append(url)
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(extsources, "_http_get", get), \
                mock.patch.object(extsources, "mb_cache_path", lambda: Path(d) / "mb.sqlite"), \
                mock.patch.object(extsources, "_sleep", lambda s: None):
            got = extsources.mb_get("url", {"resource": "https://open.spotify.com/track/" + SID}, {})
        self.assertEqual((got.get("_missing"), len(n)), (True, 1))
        self.assertTrue(got["_error"])


APP = (ROOT / "sonoweb" / "static" / "app.js").read_text(encoding="utf-8")


@unittest.skipUnless(NODE, "node is not installed")
class Page(unittest.TestCase):
    def test_the_page_and_the_server_agree_on_what_a_link_is(self):
        texts = ["daft punk", "AC/DC thunderstruck", "spotify.com", "youtube", "me@youtube.com/x", "https://youtu.be/" + VID,
                 "youtu.be/" + VID, "Queenhttps://open.spotify.com/track/" + SID, "spotify:track:" + SID, "http://x.example/a",
                 "open.spotify.com/track/" + SID, "www.shazam.com/song/1/x", "1/2 a song"]
        rx = "const LINK = " + APP.split("const LINK = ", 1)[1].split(";\n", 1)[0] + ";\n"
        got = run_node(rx + "console.log(JSON.stringify(%s.map((t) => LINK.test(t))));" % json.dumps(texts))
        self.assertEqual(got, [songlink.parse(t) is not None for t in texts])

    @unittest.skipUnless(NODE, "node is not installed")
    def test_a_link_nobody_knows_leads_to_typing_the_name(self):
        # 25 Dec 2026 (roadmap 84h): the real linkSearch() in a small stand-in for the page
        fn = "async function linkSearch(" + APP.split("async function linkSearch(", 1)[1].split("\nfunction serverRow", 1)[0]
        got = run_node("""
          const made = {}, out = {};
          const box = { value: "https://open.spotify.com/track/x", placeholder: "Songs or artists", on: null, focused: 0,
            focus() { this.focused++; }, select() { out.selected = true; }, addEventListener(k, f) { this.on = f; } };
          const res = { innerHTML: "", insertAdjacentHTML(_w, h) { this.innerHTML += h;
            for (const m of h.matchAll(/id="(\\w+)"/g)) made["#" + m[1]] = {}; } };
          const $ = (s) => s === "#q" ? box : s === "#results" ? res : made[s];
          const document = { activeElement: null }, esc = (s) => String(s), searchSeq = 1;
          const ME = { requests: { enabled: true }, user: { listener: true } };
          const api = async () => ({ ask: "We couldn't tell which song that Spotify link is.", get: [], here: [] });
        """ + fn + """
          linkSearch(box.value, 1).then(() => {
            out.page = res.innerHTML; out.kept = box.value;
            made["#linkType"].onclick();
            out.box = box.value; out.focused = box.focused; out.hint = box.placeholder;
            box.on(); out.after = box.placeholder;
            console.log(JSON.stringify(out));
          });""")
        self.assertIn("couldn't tell", got["page"])
        self.assertIn("Type the song's name</button>", got["page"])
        self.assertEqual((got["kept"], got["box"], got["focused"]), ("https://open.spotify.com/track/x", "", 1))
        self.assertEqual((got["hint"], got["after"]), ("Song and artist", "Songs or artists"))


if __name__ == "__main__":
    unittest.main()
