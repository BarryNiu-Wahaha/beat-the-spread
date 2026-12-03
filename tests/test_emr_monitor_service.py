"""Forecast ownership checks without starting EMR or a web server."""

from threading import Event
import time
import unittest

from scripts.game_monitor.emr_monitor_service import MonitorCoordinator


class MonitorCoordinatorTests(unittest.TestCase):
    def test_late_result_cannot_replace_newer_possession(self):
        first_started = Event()
        release_first = Event()

        def run(request):
            if request["state_index"] == 1:
                first_started.set()
                release_first.wait(2)
            return {"state_index": request["state_index"], "baseline": {"runs": 10}}

        coordinator = MonitorCoordinator(run)
        try:
            coordinator.submit({"state_index": 1, "request_id": "one"})
            self.assertTrue(first_started.wait(1))
            coordinator.submit({"state_index": 2, "request_id": "two"})
            self.assertEqual(coordinator.snapshot()["status"], "pending")
            release_first.set()
            for _ in range(100):
                if coordinator.snapshot()["status"] == "ready":
                    break
                time.sleep(.01)
            result = coordinator.snapshot()
            self.assertEqual(result["state_index"], 2)
            self.assertEqual(result["result"]["state_index"], 2)
        finally:
            release_first.set()
            coordinator.close()

    def test_duplicate_request_id_keeps_its_first_revision(self):
        started = Event()
        release = Event()
        calls = []

        def run(request):
            calls.append(request["request_id"])
            started.set()
            release.wait(2)
            return {"baseline": {"runs": 10}}

        coordinator = MonitorCoordinator(run)
        try:
            first = coordinator.submit({"state_index": 1, "request_id": "same"})
            self.assertTrue(started.wait(1))
            second = coordinator.submit({"state_index": 1, "request_id": "same"})
            self.assertEqual(first["revision"], second["revision"])
            self.assertEqual(second["request_id"], "same")
            self.assertEqual(calls, ["same"])
        finally:
            release.set()
            coordinator.close()


if __name__ == "__main__":
    unittest.main()
