r"""curator_apply.plan(): no two brain lists end up with the same name (23 Nov 2026).

The 23 Nov run renamed "Phonk & Brazilian Funk, ~108 BPM" to "Phonk & Hardstyle, ~112 BPM" while another brain list with that
name was kept for its 3-day minimum, so AmpSonic showed two lists with one name. plan() only; Navidrome is never opened.
    python -m unittest tests.test_curator_names -v
"""
import os, sys, time, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.discovery import curator_apply as ca  # noqa: E402

HARD, FUNK = "Phonk & Hardstyle, ~112 BPM", "Phonk & Brazilian Funk, ~108 BPM"
SONGS = [{"id": "v%02d" % n} for n in range(30)]


def run_plan(age_a_days, slate):
    now = time.time()
    reg = {"lists": {}, "owned": {"A": {"key": "k-a", "name": HARD, "created": now - age_a_days * 86400},
                                  "B": {"key": "k-b", "name": FUNK, "created": now - 86400}}}
    existing = [("A", HARD), ("B", FUNK)]
    with mock.patch.object(ca, "nd_ids", return_value={s["id"]: "nd-" + s["id"] for s in SONGS}), \
         mock.patch.object(ca.brainreg, "pinned_entries", return_value=[]), mock.patch.object(ca.brainreg, "CAP", 30):
        return ca.plan({"slate": slate}, reg, existing, 5)


class Names(unittest.TestCase):
    def test_rename_onto_a_kept_brain_list_name_is_refused(self):
        acts, notes = run_plan(1, [{"key": "k-b", "name": HARD, "rank": 1, "song_rows": SONGS}])
        self.assertEqual([a["op"] for a in acts], ["refresh"])
        self.assertTrue(any("kept the old name of %s" % FUNK in n for n in notes), notes)

    def test_rename_allowed_once_the_other_list_is_retired(self):
        acts, _notes = run_plan(4, [{"key": "k-b", "name": HARD, "rank": 1, "song_rows": SONGS}])
        self.assertEqual([(a["op"], a.get("id")) for a in acts], [("retire", "A"), ("refresh", "B"), ("rename", "B")])

    def test_new_key_with_a_brain_list_name_refreshes_that_list(self):
        # 24 Nov 2026: a new slate key whose name matches a brain list that left the slate takes over that list (same id)
        acts, notes = run_plan(1, [{"key": "k-new", "name": FUNK, "rank": 1, "song_rows": SONGS}])
        self.assertFalse(any(a["op"] == "create" for a in acts))
        self.assertEqual([(a["op"], a["id"], a["key"], a.get("rekey")) for a in acts], [("refresh", "B", "k-new", True)])
        self.assertTrue(any("kept %s under its new slate key" % FUNK in n for n in notes), notes)

    def test_new_list_cannot_take_the_name_of_a_brain_list_still_on_the_slate(self):
        slate = [{"key": "k-b", "name": FUNK, "rank": 1, "song_rows": SONGS},
                 {"key": "k-new", "name": FUNK, "rank": 2, "song_rows": SONGS}]
        acts, notes = run_plan(1, slate)
        self.assertFalse(any(a["op"] == "create" for a in acts))
        self.assertEqual([(a["op"], a["id"]) for a in acts], [("refresh", "B")])
        self.assertTrue(any("another playlist already has that name" in n for n in notes), notes)

    def test_two_renames_cannot_land_on_one_name(self):
        slate = [{"key": "k-a", "name": "Night Drive", "rank": 1, "song_rows": SONGS},
                 {"key": "k-b", "name": "Night Drive", "rank": 2, "song_rows": SONGS}]
        acts, _notes = run_plan(1, slate)
        self.assertEqual([a["id"] for a in acts if a["op"] == "rename"], ["A"])


if __name__ == "__main__":
    unittest.main()
