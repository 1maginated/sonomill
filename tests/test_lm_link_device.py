"""22 Dec 2026: LM Link only ever looked for the original server's laptop by name, so a Worker's language model could never be
used on another install. No LM Studio here: the text of `lms` is canned."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sonomill.models import lmgate as G  # noqa: E402


def link(*rows):
    return "LM Link: on\n\nDevices:\n" + "".join("- %s\n    Status: %s\n    Identifier: %s\n" % r for r in rows)


LS = """LLM                        PARAMS   ARCH    SIZE     DEVICE
qwen/qwen3.5-9b (1 variant)  9B     qwen    6 GB     Gaming PC
google/gemma-4-e4b           4B     gemma   4 GB     Local
"""


class LinkDevice(unittest.TestCase):
    def setUp(self):
        G._name.update(t=0.0, v=None)
        self.addCleanup(G._name.update, t=0.0, v=None)
        self.status, self.ls = link(("Gaming PC", "Connected", "abc123")), LS
        for p in (mock.patch.object(G, "_lms", lambda *a, **k: self.status if a[0] == "link" else self.ls),
                  mock.patch.object(G.socket, "gethostname", return_value="Server"),
                  mock.patch.dict(G._sp.CFG, {"lm_link_device": ""})):
            p.start()
            self.addCleanup(p.stop)

    def test_the_connected_computer_is_the_worker_whatever_its_name(self):
        self.assertEqual((G.device_name(), G.laptop_id()), ("Gaming PC", "abc123"))
        self.assertEqual(G.on_laptop_disk("qwen/qwen3.5-9b"), (True, ""))
        ok, why = G.on_laptop_disk("google/gemma-4-e4b")
        self.assertFalse(ok)
        self.assertIn("Local", why)

    def test_two_entries_of_one_name_use_the_connected_one(self):
        self.status = link(("den", "Disconnected", "a1"), ("den", "Connected", "b2"), ("server", "Connected", "c3"))
        self.assertEqual((G.device_name(), G.laptop_id()), ("den", "b2"))

    def test_two_computers_need_the_setting(self):
        self.status = link(("den", "Connected", "a1"), ("loft", "Connected", "b2"))
        self.assertIsNone(G.laptop_id(), "never a guess")
        G._name.update(t=0.0, v=None)
        with mock.patch.dict(G._sp.CFG, {"lm_link_device": "loft"}):
            self.assertEqual(G.laptop_id(), "b2")

    def test_a_worker_that_is_off_is_not_connected(self):
        self.status = link(("den", "Disconnected", "a1"))
        self.assertEqual((G.device_name(), G.laptop_id()), ("den", None))

    def test_the_model_list_names_both_places(self):
        self.assertEqual(G.parse_ls(LS, "Gaming PC"), {"qwen/qwen3.5-9b": {"Gaming PC"}, "google/gemma-4-e4b": {"Local"}})


if __name__ == "__main__":
    unittest.main()
