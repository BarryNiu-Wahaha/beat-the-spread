"""Small deterministic deadline checks for a future 1x EMR replay trial."""

import unittest

from scripts.game_monitor.measure_emr_monitor_pace import run_deadline_replay


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


class DeadlineTests(unittest.TestCase):
    def test_next_confirmed_start_is_the_deadline(self):
        timer = FakeClock()
        states = [dict(index=0, feed_elapsed=0),
                  dict(index=1, feed_elapsed=1),
                  dict(index=2, feed_elapsed=1.1)]
        active = {"revision": 0, "state_index": -1, "submitted_at": 0.0}

        def make_request(state):
            return dict(game_id="demo", model_version="emr_conditional_v1",
                        state_index=state["index"], state=state, team_id=1,
                        weights={"3pt": 1.5})

        def send(request):
            active.update(revision=active["revision"] + 1,
                          state_index=request["state_index"],
                          request_id=request["request_id"],
                          submitted_at=timer.now())
            return dict(revision=active["revision"],
                        request_id=active["request_id"])

        def poll():
            ready = timer.now() - active["submitted_at"] >= .2
            summary = {"runs": 10000}
            return dict(status="ready" if ready else "pending",
                        revision=active["revision"],
                        request_id=active["request_id"],
                        state_index=active["state_index"], game_id="demo",
                        model_version="emr_conditional_v1",
                        result={"baseline": summary, "scenario": summary} if ready else None)

        report = run_deadline_replay(states, make_request, send, poll,
                                     clock=timer.now, sleep=timer.sleep,
                                     poll_interval=.05)
        self.assertEqual(report["evaluable_starts"], 2)
        self.assertEqual(report["on_time_starts"], 1)
        self.assertEqual(report["required_on_time"], 2)
        self.assertFalse(report["passes_80_percent"])
        self.assertEqual([row["on_time"] for row in report["starts"]], [True, False])


if __name__ == "__main__":
    unittest.main()
