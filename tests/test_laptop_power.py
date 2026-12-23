"""Power panel distinguishes an unreachable helper from an HTTP response."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

from panels import laptop_power  # noqa: E402


class LaptopPowerTest(unittest.TestCase):
    def test_missing_http_status_reports_unreachable_agent(self):
        with mock.patch("sonomill.worker.client._req", return_value=(None, {"error": "TimeoutError"})):
            data, problem = laptop_power._fetch()
        self.assertIsNone(data)
        self.assertEqual(problem, "no answer")


if __name__ == "__main__":
    unittest.main()
