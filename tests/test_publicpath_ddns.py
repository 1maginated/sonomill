"""9 Dec 2026: a DuckDNS outage while the name still points at this line is not a problem for the owner.

DuckDNS often answers its update call with an HTTP error for half an hour or more. The record only matters when the outside
IP changes; publicpath.py already compares the name with the outside IP (dns_ok). So the direct-link row stays quiet while
the name matches, and still warns when the outside IP is unknown, when the name no longer matches, or after a day of failures.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.ops import publicpath  # noqa: E402


def _status(dns_ok, fail_min):
    return {"configured": True, "service": True, "dns_ok": dns_ok, "https_ok": True, "cert_days": 70, "error": None,
            "port": 40000, "lan": {},
            "ddns_task": {"ok": False, "why": "DuckDNS update failing (WebException:ProtocolError)", "fail_min": fail_min}}


def _row(dns_ok, fail_min):
    front = {"up": True, "redirect": True, "to_port": 40000}
    with mock.patch.object(publicpath, "status", return_value=_status(dns_ok, fail_min)), \
            mock.patch.object(publicpath, "front_probe", return_value=front), \
            mock.patch.object(publicpath, "flag_state", return_value={"age_min": 1}), \
            mock.patch.object(publicpath, "FLAG", mock.Mock(exists=lambda: True)):
        return publicpath.health_row()


class DuckDnsOutage(unittest.TestCase):
    def test_quiet_while_name_matches(self):
        self.assertEqual(_row(True, 45)["level"], "ok")

    def test_warns_when_outside_ip_unknown(self):
        r = _row(None, 45)
        self.assertEqual(r["level"], "warn")
        self.assertIn("DuckDNS update failing", r["text"])

    def test_warns_after_a_day_even_if_name_matches(self):
        r = _row(True, 25 * 60)
        self.assertEqual(r["level"], "warn")
        self.assertIn("DuckDNS update failing", r["text"])

    def test_name_mismatch_is_still_bad(self):
        self.assertEqual(_row(False, 45)["level"], "bad")


if __name__ == "__main__":
    unittest.main()
