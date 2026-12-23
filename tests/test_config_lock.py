"""Cross-process serialization for dashboard/config.json writes."""
import multiprocessing
import tempfile
import time
import unittest
from pathlib import Path


def _increment(path, count):
    from sonomill.core.config_lock import lock_config

    for _ in range(count):
        with lock_config(path):
            value = int(path.read_text(encoding="ascii"))
            time.sleep(0.002)
            path.write_text(str(value + 1), encoding="ascii")


class ConfigLockTest(unittest.TestCase):
    def test_separate_process_writers_serialize(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("0", encoding="ascii")
            context = multiprocessing.get_context("spawn")
            workers = [context.Process(target=_increment, args=(path, 20)) for _ in range(2)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(20)
            try:
                self.assertTrue(all(not worker.is_alive() for worker in workers), "lock wait timed out")
                self.assertEqual([worker.exitcode for worker in workers], [0, 0])
                self.assertEqual(path.read_text(encoding="ascii"), "40")
            finally:
                for worker in workers:
                    if worker.is_alive():
                        worker.terminate()
                        worker.join()


class ReadRetryTest(unittest.TestCase):
    """BUG-11 (7 Dec 2026): a brief PermissionError while another process replaces config.json is retried."""
    def test_transient_permission_error_is_retried(self):
        from unittest import mock
        from sonomill.core import config_lock
        import sonopaths
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"music": "/m"}', encoding="utf-8")
            real_read, real_open, calls = Path.read_text, open, {"n": 0, "o": 0}

            def flaky_read(self, *a, **k):
                calls["n"] += 1
                if calls["n"] < 3:
                    raise PermissionError(13, "in use")
                return real_read(self, *a, **k)

            def flaky_open(f, *a, **k):
                if str(f) == str(path):
                    calls["o"] += 1
                    if calls["o"] < 3:
                        raise PermissionError(13, "in use")
                return real_open(f, *a, **k)

            with mock.patch.object(Path, "read_text", flaky_read):
                self.assertEqual(config_lock.read_text_retry(path, delay=0), '{"music": "/m"}')
            with mock.patch("builtins.open", flaky_open):
                self.assertEqual(sonopaths._read_retry(path, delay=0), '{"music": "/m"}')
            with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "in use")):
                with self.assertRaises(PermissionError):
                    config_lock.read_text_retry(path, tries=2, delay=0)


if __name__ == "__main__":
    unittest.main()
