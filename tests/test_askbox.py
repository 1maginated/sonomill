"""Ask box (7 Dec 2026): a read-only dashboard assistant that answers from facts the dashboard already has.
Code gathers the facts, the model only explains them, and it works with no model at all."""
import json, os, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT))
import askbox  # noqa: E402
import common  # noqa: E402

SNAP = {
    "health": {"state": "warn", "bad": 0, "warn": 2, "sentence": "2 things need attention."},
    "events": [
        {"key": "feed:nd-backup", "level": "warn", "source": "serverhealth", "text": "Navidrome skipped its nightly backup", "tier": "data"},
        {"key": "pho", "level": "warn", "source": "immich", "text": "Photo sync offline", "tier": "down"},
        {"key": "imm", "level": "warn", "source": "serverhealth", "text": "Immich container restarted", "tier": "down"},
    ],
    "services": [{"name": "Navidrome", "state": "up", "source": "navidrome"}, {"name": "LM Studio", "state": "down", "source": "serverhealth"}],
    "tasks": [{"id": "t1", "title": "Nightly sync", "state": "done", "source": "tasks"},
              {"id": "t2", "title": "Cover pipeline", "state": "stale", "source": "covers"}],
    "metrics": {"disk_music_free_gb": {"value": 412, "owner": "server_storage"}},
}
PANELS = [{"id": "serverhealth", "title": "Server health"}, {"id": "server_storage", "title": "Storage"},
          {"id": "listening", "title": "Listening"}, {"id": "immich", "title": "Photos"}, {"id": "tasks", "title": "Scheduled tasks"},
          {"id": "pipeline", "title": "Library pipeline"}]
RESULTS = {
    "serverhealth": {"status": "warn", "summary": "CPU 12%, 2 warnings", "blocks": [{"type": "stats", "items": [{"label": "CPU", "value": "12%"}]}]},
    "server_storage": {"status": "ok", "summary": "412 GB free on D:", "blocks": [
        {"type": "table", "cols": ["Drive", "Free", "Size"], "rows": [["D:", "412 GB", "2 TB"], ["C:", "80 GB", "500 GB"]]}]},
    "listening": {"status": "ok", "summary": "311 plays this week", "blocks": [
        {"type": "table", "title": "Top artists", "cols": ["Artist", "Plays"], "rows": [["Nujabes", 40], ["Burial", 22]]},
        {"type": "kv", "items": [["Listeners", 3]]}, {"type": "text", "text": "Skips are down this week."}]},
    "immich": {"status": "warn", "summary": "phone upload paused", "blocks": []},
    "tasks": {"status": "ok", "summary": "14 tasks, none failed", "blocks": []},
    "pipeline": {"status": "ok", "summary": "18 new songs today", "blocks": [{"type": "stats", "items": [{"label": "Quarantine", "value": 2}]}]},
}
RUNS = {"discovery": {"name": "discovery", "t": "2026-12-07T03:00:05", "ok": True, "secs": 812.4, "counts": {"downloaded": 12}, "notes": [], "error": None},
        "Cloud Backup": {"name": "Cloud Backup", "t": "2026-12-07T04:10:00", "ok": False, "secs": 3.0, "counts": {}, "notes": [],
                         "error": "restic: repository locked"}}


def ctx(hidden=(), models=None, runs=RUNS):
    return askbox.Context(snapshot=lambda: json.loads(json.dumps(SNAP)), panels=lambda: PANELS,
                          panel=lambda pid: RESULTS.get(pid), hidden=set(hidden), runs=lambda: runs,
                          models=(lambda: models) if models is not None else (lambda: {"reachable": True, "loaded": ["qwen3.6-35b"]}))


def flat(facts):
    return askbox.render(facts)


class Routing(unittest.TestCase):
    def test_jobs_question_picks_the_jobs_section(self):
        r = askbox.route("Did everything run last night?")
        self.assertIn("jobs", r["sections"])

    def test_disk_question_picks_storage(self):
        self.assertIn("server_storage", askbox.route("How full is the music drive?")["panels"])

    def test_listening_question_picks_listening(self):
        self.assertIn("listening", askbox.route("Who listened most this week?")["panels"])

    def test_model_question_picks_models(self):
        self.assertIn("models", askbox.route("Is LM Studio up and which model is loaded?")["sections"])

    def test_unknown_question_still_gets_the_basics(self):
        r = askbox.route("hello")
        self.assertEqual(r["panels"], set())
        self.assertEqual(r["sections"], set())


class Facts(unittest.TestCase):
    def test_headline_and_alerts_always_present(self):
        text = flat(askbox.build_facts("hello", ctx()))
        self.assertIn("2 things need attention.", text)
        self.assertIn("Navidrome skipped its nightly backup", text)

    def test_stuck_task_is_named(self):
        text = flat(askbox.build_facts("hello", ctx()))
        self.assertIn("Task Cover pipeline: STUCK", text)

    def test_every_card_summary_listed(self):
        text = flat(askbox.build_facts("hello", ctx()))
        self.assertIn("311 plays this week", text)
        self.assertIn("412 GB free on D:", text)

    def test_matched_panel_details_are_flattened(self):
        text = flat(askbox.build_facts("who listened most?", ctx()))
        self.assertIn("Nujabes", text)
        self.assertIn("Listeners: 3", text)
        self.assertIn("Skips are down this week.", text)
        self.assertNotIn("Drive | Free", flat(askbox.build_facts("who listened most?", ctx())))

    def test_table_rows_keep_their_column_names(self):
        text = flat(askbox.build_facts("how much disk space is left", ctx()))
        self.assertIn("Drive: D:", text)
        self.assertIn("Free: 412 GB", text)

    def test_jobs_section_reports_failures_with_error(self):
        text = flat(askbox.build_facts("did the jobs run?", ctx()))
        self.assertIn("Cloud Backup", text)
        self.assertIn("FAILED", text)
        self.assertIn("restic: repository locked", text)
        self.assertIn("downloaded 12", text)

    def test_models_section(self):
        text = flat(askbox.build_facts("which model is loaded?", ctx()))
        self.assertIn("qwen3.6-35b", text)
        text = flat(askbox.build_facts("which model is loaded?", ctx(models={"reachable": False, "loaded": [], "error": "refused"})))
        self.assertIn("not answering", text)

    def test_hidden_panels_never_reach_the_facts(self):
        text = flat(askbox.build_facts("are the photos ok? listening?", ctx(hidden={"immich"})))
        self.assertNotIn("Photo sync offline", text)
        self.assertNotIn("phone upload", text)
        self.assertIn("311 plays", text)

    def test_owner_only_names_are_scrubbed_for_admins(self):
        text = flat(askbox.build_facts("anything wrong?", ctx(hidden={"immich"})))
        self.assertNotIn("Immich", text)
        text = flat(askbox.build_facts("anything wrong?", ctx()))
        self.assertIn("Immich", text)           # the owner's own dashboard is unchanged

    def test_a_broken_source_never_breaks_the_answer(self):
        c = ctx()
        c.runs = lambda: (_ for _ in ()).throw(OSError("no digest"))
        c.panel = lambda pid: (_ for _ in ()).throw(RuntimeError("boom"))
        text = flat(askbox.build_facts("did the jobs run? who listened?", c))
        self.assertIn("2 things need attention.", text)

    def test_size_is_capped(self):
        big = {"status": "ok", "summary": "x", "blocks": [{"type": "table", "cols": ["A"], "rows": [["y" * 200]] * 500}]}
        c = ctx()
        c.panel = lambda pid: big
        self.assertLess(len(flat(askbox.build_facts("who listened?", c))), askbox.MAX_FACTS + 500)

    def test_each_fact_section_has_a_link(self):
        for f in askbox.build_facts("did the jobs run? disk? who listened?", ctx()):
            self.assertTrue(f["href"].startswith("#/"), f)


class Answering(unittest.TestCase):
    def test_without_a_model_it_lists_the_facts(self):
        out = askbox.ask("did the jobs run?", [], ctx(), llm=None)
        self.assertEqual(out["mode"], "facts")
        self.assertIn("Cloud Backup", out["answer"])
        self.assertTrue(out["sources"])

    def test_with_a_model_it_answers_from_the_facts(self):
        seen = {}

        def fake(messages):
            seen["m"] = messages
            return "<think>hmm</think>The Cloud Backup job failed at 04:10: the restic repository was locked."
        out = askbox.ask("did the jobs run?", [], ctx(), llm=fake)
        self.assertEqual(out["mode"], "model")
        self.assertEqual(out["answer"], "The Cloud Backup job failed at 04:10: the restic repository was locked.")
        sys_msg, user = seen["m"][0]["content"], seen["m"][-1]["content"]
        self.assertIn("only", sys_msg.lower())
        self.assertIn("restic: repository locked", user)
        self.assertIn("did the jobs run?", user)

    def test_chat_habits_are_trimmed(self):
        out = askbox.ask("did the jobs run?", [], ctx(),
                         llm=lambda m: "Great question! Cloud Backup failed at 04:10 \u2014 the repository was locked. Let me know if you need more.")
        self.assertEqual(out["answer"], "Cloud Backup failed at 04:10, the repository was locked.")
        self.assertEqual(askbox.tidy("Backups ran 03:00\u201304:00."), "Backups ran 03:00\u201304:00.")

    def test_model_failure_falls_back_to_facts(self):
        def boom(messages):
            raise OSError("connection refused")
        out = askbox.ask("did the jobs run?", [], ctx(), llm=boom)
        self.assertEqual(out["mode"], "facts")
        self.assertIn("model did not answer", out["note"])
        self.assertIn("Cloud Backup", out["answer"])

    def test_empty_model_answer_falls_back(self):
        out = askbox.ask("did the jobs run?", [], ctx(), llm=lambda m: "<think>only thinking</think>")
        self.assertEqual(out["mode"], "facts")

    def test_question_is_checked(self):
        with self.assertRaises(ValueError):
            askbox.ask("   ", [], ctx(), llm=None)
        with self.assertRaises(ValueError):
            askbox.ask("x" * (askbox.MAX_Q + 1), [], ctx(), llm=None)

    def test_history_is_capped_and_trimmed(self):
        seen = {}

        def fake(messages):
            seen["m"] = messages
            return "ok"
        hist = [{"q": "q%d" % i, "a": "a" * 5000} for i in range(10)] + ["junk", {"q": 5}]
        askbox.ask("and now?", hist, ctx(), llm=fake)
        msgs = seen["m"]
        self.assertEqual(len(msgs), 1 + 2 * askbox.MAX_TURNS + 1)
        self.assertTrue(all(len(m["content"]) <= askbox.MAX_HIST_CHARS for m in msgs[1:-1]))
        self.assertEqual(msgs[1]["content"], "q%d" % (10 - askbox.MAX_TURNS))

    def test_one_question_at_a_time(self):
        gate, release = threading.Event(), threading.Event()

        def slow(messages):
            gate.set()
            release.wait(5)
            return "done"
        t = threading.Thread(target=lambda: askbox.ask_once("did the jobs run?", [], ctx(), llm=slow))
        t.start()
        gate.wait(5)
        try:
            with self.assertRaises(askbox.Busy):
                askbox.ask_once("again?", [], ctx(), llm=lambda m: "x")
        finally:
            release.set()
            t.join(5)


class Timeouts(unittest.TestCase):
    def test_admin_tab_stays_under_the_proxy_limit(self):
        self.assertLess(askbox.timeout_for(proxied=True), 60)
        self.assertGreater(askbox.timeout_for(proxied=False), 100)


class Switch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-ask-"))
        self.cfg = self.tmp / "config.json"
        real_open = open

        def fake_open(path, *a, **k):
            if str(path).endswith(os.sep + "config.json") and Path(path).parent.name == "dashboard":
                return real_open(self.cfg, *a, **k)
            return real_open(path, *a, **k)
        self.p = mock.patch("builtins.open", fake_open)
        self.p.start()
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop("SONO_ASSISTANT", None)

    def tearDown(self):
        self.p.stop()
        self.env.stop()

    def test_on_by_default(self):
        self.assertTrue(common.assistant_enabled())
        self.cfg.write_text(json.dumps({"nav": "x"}), encoding="utf-8")
        self.assertTrue(common.assistant_enabled())

    def test_config_can_turn_it_off(self):
        self.cfg.write_text(json.dumps({"assistant": {"enabled": False}}), encoding="utf-8")
        self.assertFalse(common.assistant_enabled())

    def test_env_wins(self):
        self.cfg.write_text(json.dumps({"assistant": {"enabled": True}}), encoding="utf-8")
        os.environ["SONO_ASSISTANT"] = "0"
        self.assertFalse(common.assistant_enabled())

    def test_model_setting(self):
        self.cfg.write_text(json.dumps({"assistant": {"model": " qwen/qwen3.5-4b "}}), encoding="utf-8")
        self.assertEqual(common.assistant_model(), "qwen/qwen3.5-4b")


class OldPromptBoxIsGone(unittest.TestCase):
    def test_engine_and_widget_removed(self):
        for p in ("dashboard/agentcore.py", "dashboard/panels/agent.py", "dashboard/agent-presets.json",
                  "dashboard/static/app/js/widgets/agent.js", "dashboard/static/app/js/widgets/agentpreview.js"):
            self.assertFalse((ROOT / p).exists(), p)

    def test_server_has_no_agent_routes(self):
        src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("/api/agent/", src.replace('"/api/agent/", ', ""))   # the proxy deny entry may stay as a guard
        self.assertNotIn("/api/pair", src.replace('"/api/pair", ', ""))
        self.assertIn("/api/ask", src)

    def test_example_config(self):
        ex = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
        self.assertNotIn("prompt_box", ex)
        self.assertIs(ex["assistant"]["enabled"], True)

    def test_ask_panel_is_not_hidden_from_admins(self):
        src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        hidden = src.split("\nPROXY_HIDDEN = ", 1)[1].split("\n", 1)[0]
        self.assertNotIn('"ask"', hidden)


class AskRoute(unittest.TestCase):
    """dashboard/server.py POST /api/ask: X-Dash needed; an Admin-tab (proxied) caller gets no hidden panel in the facts."""

    def setUp(self):
        import http.client  # noqa: F401
        from http.server import ThreadingHTTPServer
        import server
        server.LOG = server.Path(server.os.devnull)   # not the real dashboard.log of the folder the tests run in
        self.server = server
        self.tmp = Path(tempfile.mkdtemp(prefix="dashask-"))
        (self.tmp / "proxy.token").write_text("T" * 43, encoding="ascii")
        self.patches = [mock.patch.object(server, "PROXY_TOKEN", self.tmp / "proxy.token"),
                        mock.patch.object(server.feedlib, "snapshot", lambda: json.loads(json.dumps(SNAP))),
                        # 14 Dec 2026: no real panel is hidden by name any more (Immich was removed, item 35); the
                        # made-up "immich" panel here stands for any private panel, so the mechanism stays tested
                        mock.patch.object(server, "PROXY_HIDDEN", {"immich"}),
                        mock.patch.object(server, "load_panels", lambda: PANELS),
                        mock.patch.object(server, "run_panel", lambda pid, fresh=False: RESULTS.get(pid)),
                        mock.patch.object(server, "_cached_panel", lambda pid: RESULTS.get(pid)),
                        mock.patch.object(server, "_last_runs", lambda: RUNS),
                        mock.patch.object(server, "_ai_state", lambda: {"off": True, "reachable": False, "loaded": []}),
                        mock.patch.object(server, "_ask_llm", lambda proxied=False: (None, None)),
                        mock.patch.object(common, "assistant_enabled", lambda: True)]
        for p in self.patches:
            p.start()
        server._ptok.update(mt=None, v=None)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown(); self.httpd.server_close()
        for p in self.patches:
            p.stop()

    def post(self, body, headers):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        h = dict({"Host": "127.0.0.1:%d" % self.httpd.server_address[1], "Content-Type": "application/json"}, **headers)
        c.request("POST", "/api/ask", body=json.dumps(body).encode(), headers=h)
        r = c.getresponse(); data = r.read(); c.close()
        return r.status, json.loads(data or b"{}")

    def test_needs_the_dashboard_header(self):
        self.assertEqual(self.post({"q": "anything wrong?"}, {})[0], 403)

    def test_local_owner_gets_every_card(self):
        st, d = self.post({"q": "are the photos ok?"}, {"X-Dash": "1"})
        self.assertEqual(st, 200, d)
        self.assertEqual(d["mode"], "facts")
        self.assertIn("phone upload paused", d["facts"])

    def test_admin_tab_never_sees_hidden_panels(self):
        st, d = self.post({"q": "are the photos ok? anything wrong?"}, {"X-Dash": "1", "X-Sonomill-Proxy": "T" * 43, "X-Sonomill-User": "boss"})
        self.assertEqual(st, 200, d)
        self.assertNotIn("phone upload", json.dumps(d))
        self.assertNotIn("Photo sync offline", json.dumps(d))
        self.assertNotIn("Immich", json.dumps(d))

    def test_bad_question(self):
        self.assertEqual(self.post({"q": ""}, {"X-Dash": "1"})[0], 400)

    def test_switched_off(self):
        with mock.patch.object(common, "assistant_enabled", lambda: False):
            self.assertEqual(self.post({"q": "x"}, {"X-Dash": "1"})[0], 404)


if __name__ == "__main__":
    unittest.main()
