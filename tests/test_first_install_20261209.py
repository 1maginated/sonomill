"""First-install rough edges (9 Dec 2026): what the G3a clean-machine test showed a brand-new user, after its 4 fixes.

1. The main playlist was "FULL PLAYLIST V2" everywhere. It is now config "main_playlist" (default "Main Playlist"); an
   install that already has a library/FULL PLAYLIST V2 folder keeps that name without any change.
2. New YouTube downloads kept the raw video title as Title and the channel as Artist. They now get the same split the
   rest of Sonomill uses (songid.split_title), with the original title and channel kept in SONOMILL_* frames.
3. System > Health called "LM Studio port 1234 closed" a problem although every AI extra is off on a new install.
4. The listener Home tab named sync.ps1 (a Windows-only script) on Docker installs.
5. The playlist-link question spoke of a "95% guard".
6. The Admin tab said "whole tailnet trusted" on an install without Tailscale.
7. The pipx home ~/sonomill was the folder the Docker steps clone into.
8. Listener page sign-ins were lost on every restart.
"""
import ast, json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "dashboard"))
from tests.repofiles import files  # noqa: E402  (live installs: only tracked files count)

import sonopaths  # noqa: E402

try:
    import mutagen  # noqa: F401
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

LEGACY = "FULL PLAYLIST V2"


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-first-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


# ------------------------------------------------------------------------------------------------ 1. main playlist name
class MainPlaylistName(Temp):
    def test_new_install_gets_a_neutral_name(self):
        self.assertEqual(sonopaths.main_playlist_name({}, self.tmp), "Main Playlist")

    def test_existing_folder_keeps_its_name_without_config(self):
        (self.tmp / LEGACY).mkdir()
        self.assertEqual(sonopaths.main_playlist_name({}, self.tmp), LEGACY)

    def test_config_wins(self):
        (self.tmp / LEGACY).mkdir()
        self.assertEqual(sonopaths.main_playlist_name({"main_playlist": "  My Songs "}, self.tmp), "My Songs")

    def test_unsafe_names_fall_back(self):
        for bad in ("../x", "a/b", "a\\b", "..", ".", "x" * 200, "_store", "con:"):
            self.assertEqual(sonopaths.main_playlist_name({"main_playlist": bad}, self.tmp), "Main Playlist", bad)

    def test_module_constants(self):
        self.assertTrue(sonopaths.MAIN_NAME)
        self.assertEqual(sonopaths.MAIN_DIR, sonopaths.LIB / sonopaths.MAIN_NAME)
        self.assertEqual(sonopaths.MAIN_M3U, sonopaths.LIB / (sonopaths.MAIN_NAME + ".m3u8"))

    def test_no_code_spells_the_old_name(self):
        """String constants (not comments or docstrings) in shipped Python must use sonopaths.MAIN_NAME."""
        hits = []
        for p in files(REPO, "*.py", recursive=True):
            rel = p.relative_to(REPO).as_posix()
            if rel.startswith(("tests/", "build/", ".git/", "docs/", "site/")) or "/." in "/" + rel:
                continue
            if rel == "sonopaths.py":
                continue
            try:
                tree = ast.parse(p.read_text(encoding="utf-8-sig"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            docs = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
                    first = node.body[0]
                    if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant):
                        docs.add(id(first.value))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and LEGACY in node.value \
                        and id(node) not in docs:
                    hits.append("%s:%d" % (rel, node.lineno))
        self.assertEqual(hits, [])

    def test_web_pages_do_not_spell_the_old_name(self):
        for rel in ("dashboard/static/app/js/pages/listeners.js",):
            self.assertFalse(LEGACY in (REPO / rel).read_text(encoding="utf-8"), rel)

    def test_powershell_scripts_read_the_setting(self):
        for rel in ("sync.ps1", "playlist.ps1"):
            txt = (REPO / rel).read_text(encoding="utf-8-sig")
            self.assertIn("main_playlist", txt, rel)


# ------------------------------------------------------------------------------------------------ 2. clean tags
def _mp3(path, title, artist):
    from mutagen.id3 import ID3, TIT2, TPE1, TALB
    frame = b"\xff\xfb\x90\x00" + b"\x00" * 413
    Path(path).write_bytes(frame * 20)
    t = ID3()
    t.add(TIT2(encoding=3, text=[title]))
    t.add(TPE1(encoding=3, text=[artist]))
    t.add(TALB(encoding=3, text=[title]))
    t.save(str(path), v2_version=4)


def _frames(path):
    from mutagen.id3 import ID3
    t = ID3(str(path))
    g = lambda k: str(t.getall(k)[0].text[0]) if t.getall(k) else None
    return {"title": g("TIT2"), "artist": g("TPE1"), "album": g("TALB"), "orig": g("TXXX:SONOMILL_ORIGINAL_TITLE"),
            "uploader": g("TXXX:SONOMILL_UPLOADER"), "UPLOADER": g("TXXX:UPLOADER")}


@unittest.skipUnless(HAVE_MUTAGEN, "mutagen not installed")
class CleanTags(Temp):
    def test_artist_dash_title_video(self):
        from sonomill.tags import tagclean
        p = self.tmp / "abcdefghijk.mp3"
        _mp3(p, "Kordhell - Murder In My Mind (Official Music Video)", "Phonk Uploads")
        self.assertTrue(tagclean.clean_youtube_tags(p))
        f = _frames(p)
        self.assertEqual((f["artist"], f["title"], f["album"]), ("Kordhell", "Murder In My Mind", "Murder In My Mind"))
        self.assertEqual(f["orig"], "Kordhell - Murder In My Mind (Official Music Video)")
        self.assertEqual(f["uploader"], "Phonk Uploads")
        self.assertIsNone(f["UPLOADER"], "artist-tagger.py owns UPLOADER; writing it would stop its later pass")

    def test_topic_channel_names_the_artist(self):
        from sonomill.tags import tagclean
        p = self.tmp / "abcdefghijl.mp3"
        _mp3(p, "Blinding Lights", "The Weeknd - Topic")
        tagclean.clean_youtube_tags(p)
        f = _frames(p)
        self.assertEqual((f["artist"], f["title"]), ("The Weeknd", "Blinding Lights"))

    def test_runs_once(self):
        from sonomill.tags import tagclean
        p = self.tmp / "abcdefghijm.mp3"
        _mp3(p, "A - B", "Chan")
        self.assertTrue(tagclean.clean_youtube_tags(p))
        self.assertFalse(tagclean.clean_youtube_tags(p), "a second pass changes nothing")
        self.assertEqual(_frames(p)["orig"], "A - B")

    def test_dry_run_and_undo(self):
        from sonomill.tags import tagclean
        p = self.tmp / "abcdefghijp.mp3"
        _mp3(p, "Kordhell - Murder In My Mind (Official Video)", "Phonk Uploads")
        tagclean.main(["--dry-run", str(p)])
        self.assertEqual(_frames(p)["artist"], "Phonk Uploads", "a dry run writes nothing")
        tagclean.clean_youtube_tags(p)
        self.assertTrue(tagclean.undo(p))
        f = _frames(p)
        self.assertEqual((f["artist"], f["title"], f["orig"]), ("Phonk Uploads", "Kordhell - Murder In My Mind (Official Video)", None))

    def test_switch_off_keeps_raw_tags(self):
        from sonomill.tags import tagclean
        p = self.tmp / "abcdefghijn.mp3"
        _mp3(p, "A - B", "Chan")
        with mock.patch.object(tagclean, "enabled", return_value=False):
            self.assertFalse(tagclean.clean_youtube_tags(p))
        self.assertEqual(_frames(p)["artist"], "Chan")

    def test_artist_evidence_still_sees_the_channel(self):
        from sonomill.tags import tagclean
        p = self.tmp / "abcdefghijo.mp3"
        _mp3(p, "Kordhell - Murder In My Mind", "Phonk Uploads")
        tagclean.clean_youtube_tags(p)
        up, title = tagclean.evidence_fields(p)
        self.assertEqual((up, title), ("Phonk Uploads", "Kordhell - Murder In My Mind"))

    def test_a_song_asked_for_with_its_album(self):
        """30 Dec 2026: Navidrome groups an album by its name and its album artist, so a guest on one song can't split it."""
        from mutagen.id3 import ID3
        from sonomill.fetch import sources
        lib, ids = self.tmp / "library", ("abcdefghijq", "abcdefghijr", "abcdefghijs")
        lib.mkdir()
        made = {ids[0]: ("Payroll", "Camie - Topic"), ids[1]: ("Camie & Nova - Ladder (Official Video)", "Some Channel"),
                ids[2]: ("Alone", "Camie - Topic")}

        def run(cmd, **kw):
            vid = cmd[-1][-11:]
            _mp3(cmd[cmd.index("-o") + 1].replace("%(id)s", vid).replace("%(ext)s", "mp3"), *made[vid])
            return subprocess.CompletedProcess(cmd, 0, "", "")

        def get(vid, album):
            with mock.patch.object(sources.subprocess, "run", run), mock.patch("sonomill.covers.router.apply_new_cover"), \
                    mock.patch.object(sources, "ARCHIVE", self.tmp / "archive.txt"):
                self.assertEqual(sources.YouTubePlaylist("", cookies=False).download(vid, lib, album=album), (True, ""))
            t = ID3(str(lib / (vid + ".mp3")))
            return tuple(str(t[k].text[0]) if k in t else None for k in ("TIT2", "TPE1", "TALB", "TPE2", "TRCK"))
        album = {"title": "Industry Standard", "artist": "Camie"}
        self.assertEqual(get(ids[0], dict(album, track=1)), ("Payroll", "Camie", "Industry Standard", "Camie", "1"))
        self.assertEqual(get(ids[1], dict(album, track=2)), ("Ladder", "Camie & Nova", "Industry Standard", "Camie", "2"))
        self.assertEqual(get(ids[2], None), ("Alone", "Camie", "Alone", None, None))

    def test_switch_off_keeps_the_raw_album_too(self):
        from sonomill.tags import tagclean
        p = self.tmp / "abcdefghijt.mp3"
        _mp3(p, "A - B", "Chan")
        with mock.patch.object(tagclean, "enabled", return_value=False):
            self.assertFalse(tagclean.name_album(p, {"title": "C", "artist": "A", "track": 1}))
        self.assertEqual(_frames(p)["album"], "A - B")
        self.assertFalse(tagclean.name_album(p, None))

    def test_download_cleans_new_files(self):
        src = (REPO / "sonomill" / "fetch" / "sources.py").read_text(encoding="utf-8")
        self.assertIn("tagclean.clean_youtube_tags", src)


# ------------------------------------------------------------------------------------------------ 3. AI health row
class AiHealthRow(Temp):
    def _services(self, cfg):
        import serverdata
        f = self.tmp / "config.json"
        f.write_text(json.dumps(cfg), encoding="utf-8")
        with mock.patch.object(serverdata, "_config_file", return_value=f), \
                mock.patch.object(serverdata, "_ai_target", return_value=("lmstudio", "http://127.0.0.1:1234/v1")), \
                mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("SONO_EXTRAS_")}, clear=True):
            return {name: level for name, _h, _p, level in serverdata.services()}

    def test_no_alert_while_every_ai_extra_is_off(self):
        self.assertIsNone(self._services({})["LM Studio"])

    def test_alert_once_an_extra_is_on(self):
        self.assertEqual(self._services({"extras": {"tagger": True}})["LM Studio"], "warn")

    def test_alert_when_models_are_named(self):
        self.assertEqual(self._services({"local_models": {"tagger": "qwen/qwen3.6-35b-a3b"}})["LM Studio"], "warn")


# ------------------------------------------------------------------------------------------------ 4-6. wording
class Wording(unittest.TestCase):
    def test_home_tab_does_not_name_sync_ps1(self):
        src = (REPO / "sonoweb" / "mydash.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        doc = tree.body[0].value if isinstance(tree.body[0], ast.Expr) else None
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n is not doc]
        self.assertEqual([s for s in strings if "sync.ps1" in s], [])

    def test_sources_panel_does_not_name_sync_ps1(self):
        js = (REPO / "dashboard/static/app/js/pages/listeners.js").read_text(encoding="utf-8")
        visible = [l for l in js.splitlines() if "sync.ps1" in l and not l.strip().startswith("//")]
        self.assertEqual(visible, [])

    def test_no_95_percent_guard(self):
        for rel in ("dashboard/panels/listeners.py", "sonoweb/mydash.py"):
            self.assertFalse("95%% guard" in (REPO / rel).read_text(encoding="utf-8"), rel)

    def test_tailnet_words_only_with_tailscale(self):
        import importlib
        sys.modules.setdefault("common", importlib.import_module("common")) if (REPO / "dashboard" / "common.py").exists() else None
        from panels import listeners as L
        none = L._devices_check([], False, has_tailscale=False)
        self.assertNotIn("tailnet", none["text"])
        self.assertEqual(none["level"], "info")
        some = L._devices_check([], False, has_tailscale=True)
        self.assertIn("tailnet", some["text"])
        js = (REPO / "dashboard/static/app/js/pages/listeners.js").read_text(encoding="utf-8")
        self.assertIn("d.tailscale", js)


# ------------------------------------------------------------------------------------------------ 7. pipx home
class PipxHome(Temp):
    def _home(self):
        from sonomill import home as H
        with mock.patch.dict(os.environ, {"HOME": str(self.tmp), "USERPROFILE": str(self.tmp)}), \
                mock.patch.object(Path, "home", return_value=self.tmp):
            os.environ.pop("SONO_HOME", None)
            return H.default_home()

    @unittest.skipIf(os.name == "nt", "the Windows home is %USERPROFILE%\\Sonomill")
    def test_new_home_is_not_the_clone_folder(self):
        self.assertEqual(self._home(), self.tmp / "sonomill-home")

    @unittest.skipIf(os.name == "nt", "the Windows home is %USERPROFILE%\\Sonomill")
    def test_an_existing_install_keeps_its_home(self):
        old = self.tmp / "sonomill"
        old.mkdir()
        (old / ".sonomill-manifest.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self._home(), old)

    def test_setup_refuses_a_git_checkout(self):
        from sonomill import home as H
        clone = self.tmp / "sonomill"
        (clone / ".git").mkdir(parents=True)
        (clone / "docker-compose.yml").write_text("name: sonomill\n", encoding="utf-8")
        with self.assertRaises(SystemExit) as e:
            H.install(clone, payload=REPO, log=lambda *a: None)
        self.assertIn("git", str(e.exception))
        self.assertFalse((clone / "sonopaths.py").exists())


# ------------------------------------------------------------------------------------------------ 8. sessions survive
class SessionsSurviveRestart(Temp):
    def setUp(self):
        super().setUp()
        from sonoweb import server
        self.server = server
        self._saved = (server.SESSION_FILE, dict(server.SESSIONS))
        server.SESSIONS.clear()
        server.SESSION_FILE = self.tmp / "sonoweb-sessions.json"
        self.user = {"id": "nd1", "username": "ana", "name": "Ana", "is_admin": False, "salt": "s", "token": "t"}

    def tearDown(self):
        self.server.SESSION_FILE = self._saved[0]
        self.server.SESSIONS.clear()
        self.server.SESSIONS.update(self._saved[1])
        super().tearDown()

    def test_a_session_comes_back_after_restart(self):
        sid = self.server.new_session(self.user)
        self.server.SESSIONS.clear()                     # the process ended
        self.server.load_sessions()
        s = self.server.get_session(sid)
        self.assertIsNotNone(s)
        self.assertEqual(s["user"]["username"], "ana")

    def test_the_file_never_holds_the_cookie(self):
        sid = self.server.new_session(self.user)
        self.assertNotIn(sid, self.server.SESSION_FILE.read_text(encoding="utf-8"))
        if os.name != "nt":
            self.assertEqual(self.server.SESSION_FILE.stat().st_mode & 0o077, 0)

    def test_sign_out_is_remembered(self):
        sid = self.server.new_session(self.user)
        self.server.drop_session(sid)
        self.server.SESSIONS.clear()
        self.server.load_sessions()
        self.assertIsNone(self.server.get_session(sid))

    def test_expired_sessions_are_not_loaded(self):
        sid = self.server.new_session(self.user)
        data = json.loads(self.server.SESSION_FILE.read_text(encoding="utf-8"))
        for v in data["sessions"].values():
            v["t"] = time.time() - 400 * 86400
        self.server.SESSION_FILE.write_text(json.dumps(data), encoding="utf-8")
        self.server.SESSIONS.clear()
        self.server.load_sessions()
        self.assertIsNone(self.server.get_session(sid))

    def test_a_broken_file_starts_empty(self):
        self.server.SESSION_FILE.write_text("{not json", encoding="utf-8")
        self.server.load_sessions()
        self.assertEqual(self.server.SESSIONS, {})

    def test_no_file_until_serving(self):
        self.server.SESSION_FILE = None
        self.server.new_session(self.user)
        self.assertEqual(list(self.tmp.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
