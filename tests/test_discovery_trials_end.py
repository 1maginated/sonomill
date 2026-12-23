"""23 Dec 2026: on every install but the first server, the weekly Discovery check only reported, because its --apply hung on a file
nothing in the app makes. A pick stayed on trial for good and the listener's Keep / Not for me never did anything."""
import json, unittest
from pathlib import Path
from unittest import mock

import _fixtures as F
from sonomill.ops import scheduler

STEPS = ("judge", "judge-listeners")


class WeeklyCheck(F.TempCase):
    def extra(self, name):
        """The arguments the scheduler adds to this step in the shipped schedule, in a home folder of its own."""
        jobs = json.loads(Path(F.REPO, "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
        step = next(s for j in jobs if j["name"] == "discovery-weekly" for s in j["steps"] if s["name"] == name)
        with mock.patch.object(scheduler, "HERE", Path(self.tmp)):
            return step["args"] + [a for c, more in step.get("args_if", {}).items() if scheduler.condition(c) for a in more]

    def test_a_new_install_settles_the_trials(self):
        for name in STEPS:
            self.assertEqual(self.extra(name), ["judge", "--apply"], name)

    def test_the_first_servers_flag_changes_nothing(self):
        d = Path(self.tmp) / "digest" / "discovery"
        d.mkdir(parents=True)
        (d / "judge-apply.flag").touch()
        self.assertEqual(self.extra("judge"), ["judge", "--apply"])

    def test_report_only_for_who_wants_it(self):
        d = Path(self.tmp) / "digest" / "discovery"
        d.mkdir(parents=True)
        (d / "judge-report-only.flag").touch()
        for name in STEPS:
            self.assertEqual(self.extra(name), ["judge"], name)


if __name__ == "__main__":
    unittest.main()
