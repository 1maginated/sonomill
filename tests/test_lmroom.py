r"""lmroom.py tests (23 Nov 2026): a fake `lms` and fake free RAM; no LM Studio model is touched.
    python -m unittest tests.test_lmroom -v
"""
import json, shutil, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.models import lmroom  # noqa: E402

OLD = int((time.time() - 3600) * 1000)


def model(ident, size_gb, **kw):
    m = {"modelKey": ident, "identifier": ident, "sizeBytes": int(size_gb * 2 ** 30), "deviceIdentifier": None, "status": "idle",
         "queued": 0, "lastUsedTime": OLD, "contextLength": 8192, "ttlMs": 3600000, "parallel": 1, "path": "x/%s.gguf" % ident}
    m.update(kw)
    return m


class FakeLms:
    """Keeps a list of loaded models; unloading frees their size from `free`, loading takes it."""

    def __init__(self, models, free):
        self.models, self.free, self.calls = list(models), free, []

    def __call__(self, *args, timeout=0):
        self.calls.append(list(args))
        if args[0] == "ps":
            return 0, json.dumps(self.models)
        if args[0] == "unload":
            m = next(m for m in self.models if m["identifier"] == args[1])
            self.models.remove(m)
            self.free += m["sizeBytes"] / 2 ** 30
            return 0, "Model unloaded"
        if args[0] == "load":
            i = args.index("--identifier")
            ctx = int(args[args.index("--context-length") + 1]) if "--context-length" in args else 4096
            self.models.append(model(args[i + 1], 17, contextLength=ctx))
            self.free -= 17
            return 0, "Model loaded"
        return 1, "unknown"


class LmRoom(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lmroom-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for name, val in (("STATE", self.tmp / "lm-room.json"), ("LOG", self.tmp / "lm-room.log")):
            p = mock.patch.object(lmroom, name, val); p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(lmroom, "_gpu_off", return_value=True); p.start(); self.addCleanup(p.stop)

    def use(self, fake):
        a = mock.patch.object(lmroom, "_lms", fake)
        b = mock.patch.object(lmroom, "free_gb", lambda: fake.free)
        a.start(); b.start(); self.addCleanup(a.stop); self.addCleanup(b.stop)

    def test_enough_ram_touches_nothing(self):
        fake = FakeLms([model("qwen", 17)], free=8.0)
        self.use(fake)
        self.assertIsNone(lmroom.make_room(6.0, by="t"))
        self.assertEqual(fake.calls, [])

    def test_unloads_idle_local_model_and_restore_puts_it_back_as_it_was(self):
        fake = FakeLms([model("qwen", 17)], free=1.0)
        self.use(fake)
        note = lmroom.make_room(6.0, by="t", wait_s=0)
        self.assertIn("unloaded qwen", note)
        self.assertEqual(fake.models, [])
        self.assertEqual(json.loads((self.tmp / "lm-room.json").read_text())[0]["identifier"], "qwen")
        note = lmroom.restore()
        self.assertIn("qwen reloaded (context 8192)", note)
        load = next(c for c in fake.calls if c[0] == "load")
        self.assertEqual(load[:5], ["load", "qwen", "--identifier", "qwen", "-y"])
        for flag, val in (("--context-length", "8192"), ("--ttl", "3600"), ("--parallel", "1"), ("--gpu", "off")):
            self.assertEqual(load[load.index(flag) + 1], val)
        self.assertFalse((self.tmp / "lm-room.json").exists())

    def test_busy_recent_and_laptop_models_are_kept(self):
        fake = FakeLms([model("busy", 17, status="generating"), model("recent", 9, lastUsedTime=int(time.time() * 1000)),
                        model("laptop", 20, deviceIdentifier="abc123"), model("queued", 5, queued=2)], free=1.0)
        self.use(fake)
        note = lmroom.make_room(6.0, by="t", wait_s=0)
        self.assertTrue(note.startswith("nothing unloaded"))
        self.assertFalse(any(c[0] == "unload" for c in fake.calls))
        for ident in ("busy", "recent", "laptop", "queued"):
            self.assertIn(ident, note)

    def test_stops_unloading_once_there_is_room(self):
        fake = FakeLms([model("big", 17), model("small", 4)], free=1.0)
        self.use(fake)
        lmroom.make_room(6.0, by="t", wait_s=0)
        self.assertEqual([c[1] for c in fake.calls if c[0] == "unload"], ["big"])
        self.assertEqual([m["identifier"] for m in fake.models], ["small"])

    def test_restore_skips_a_model_a_job_already_reloaded(self):
        fake = FakeLms([model("qwen", 17)], free=1.0)
        self.use(fake)
        lmroom.make_room(6.0, by="t", wait_s=0)
        fake.models.append(model("qwen", 17))          # a job's API call made LM Studio load it again
        self.assertIn("qwen already loaded", lmroom.restore())
        self.assertFalse(any(c[0] == "load" for c in fake.calls))

    def test_restore_waits_when_ram_is_short(self):
        fake = FakeLms([model("qwen", 17)], free=1.0)
        self.use(fake)
        lmroom.make_room(6.0, by="t", wait_s=0)
        fake.free = 3.0
        self.assertIn("not reloaded", lmroom.restore())
        self.assertTrue((self.tmp / "lm-room.json").exists())       # kept for the next restore

    def test_lm_studio_unreadable_unloads_nothing(self):
        self.use(FakeLms([], free=1.0))
        with mock.patch.object(lmroom, "loaded", return_value=None):
            self.assertIn("not readable", lmroom.make_room(6.0, by="t"))


class DiscoveryHook(unittest.TestCase):
    def test_monday_script_keeps_room_and_restores_once_at_the_end(self):
        text = (ROOT / "run-discovery.ps1").read_text(encoding="utf-8")
        self.assertIn("$env:DISCOVERY_KEEP_ROOM = '1'", text)
        self.assertEqual(text.count("sonomill.models.lmroom restore"), 1)
        self.assertGreater(text.index("sonomill.models.lmroom restore"), text.rindex("Step 'status'"))


if __name__ == "__main__":
    unittest.main()
