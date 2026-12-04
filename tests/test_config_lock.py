"""Cross-process serialization for dashboard/config.json writes."""
import multiprocessing
import tempfile
import time
import unittest
from pathlib import Path


def _increment(path, count):
    from config_lock import lock_config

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


if __name__ == "__main__":
    unittest.main()
