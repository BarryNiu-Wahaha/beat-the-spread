"""Safety checks for starting and verifying a real EMR monitor session."""

import unittest
from unittest.mock import Mock

from scripts.game_monitor.run_emr_monitor import (
    active_monitor_step, build_step, record_check, validate_cluster,
    validate_auto_termination_policy, validate_saved_session, wait_for_result,
)


class RunEmrMonitorTests(unittest.TestCase):
    def test_terminated_cluster_is_rejected_with_aws_reason(self):
        cluster = {
            "Status": {"State": "TERMINATED", "StateChangeReason": {
                "Code": "USER_REQUEST", "Message": "Terminated by user request"}},
            "Applications": [{"Name": "Spark"}],
            "AutoTerminate": False,
        }
        with self.assertRaisesRegex(RuntimeError, "USER_REQUEST.*Terminated by user request"):
            validate_cluster(cluster)

    def test_duplicate_active_monitor_steps_are_rejected(self):
        emr = Mock()
        emr.list_steps.return_value = {"Steps": [
            {"Id": "s-one", "Name": "GameMonitor500"},
            {"Id": "s-two", "Name": "GameMonitor500"},
        ]}
        with self.assertRaisesRegex(RuntimeError, "s-one.*s-two"):
            active_monitor_step(emr, "j-example")

    def test_monitor_step_on_later_page_is_found(self):
        emr = Mock()
        emr.list_steps.side_effect = [
            {"Steps": [{"Id": "s-other", "Name": "Other"}], "Marker": "next"},
            {"Steps": [{"Id": "s-monitor", "Name": "GameMonitor500",
                        "Status": {"State": "RUNNING"}}]},
        ]
        self.assertEqual(active_monitor_step(emr, "j-example")["Id"], "s-monitor")
        self.assertEqual(emr.list_steps.call_args.kwargs["Marker"], "next")

    def test_short_idle_policy_is_rejected_but_25_hours_is_recordable(self):
        with self.assertRaisesRegex(RuntimeError, "idle auto-termination"):
            validate_auto_termination_policy({"AutoTerminationPolicy": {
                "IdleTimeout": 120}}, minimum_seconds=600)
        self.assertEqual(validate_auto_termination_policy({"AutoTerminationPolicy": {
            "IdleTimeout": 90000}}, minimum_seconds=600), 90000)

    def test_step_uses_uploaded_branch_code_and_unique_bridge(self):
        step = build_step("s3://bucket/jobs/source-abc", "s3://bucket/model",
                          "s3://bucket/monitor/session-unique", 500)
        args = step["HadoopJarStep"]["Args"]
        self.assertEqual(step["HadoopJarStep"]["Jar"], "command-runner.jar")
        self.assertEqual(args[:4], [
            "spark-submit", "--py-files", "s3://bucket/jobs/source-abc/emr_simulation_engine.py",
            "s3://bucket/jobs/source-abc/emr_monitor_service.py",
        ])
        self.assertEqual(args[args.index("--s3-bridge") + 1],
                         "s3://bucket/monitor/session-unique")

    def test_smoke_ignores_stale_reply_and_requires_both_path_counts(self):
        replies = iter([
            {"status": "ready", "request_id": "old", "result": {}},
            {"status": "ready", "request_id": "current", "result": {
                "baseline": {"runs": 500}, "scenario": {"runs": 500}}},
        ])
        result = wait_for_result(lambda: next(replies), "current", 500,
                                 lambda: "RUNNING", timeout=3,
                                 sleep=lambda _: None)
        self.assertEqual(result["result"]["scenario"]["runs"], 500)

    def test_smoke_stops_when_step_is_cancelled(self):
        with self.assertRaisesRegex(RuntimeError, "CANCELLED"):
            wait_for_result(lambda: {"status": "pending"}, "current", 500,
                            lambda: "CANCELLED", timeout=3,
                            sleep=lambda _: None)

    def test_recheck_rejects_session_from_another_step(self):
        receipt = dict(cluster_id="j-one", step_id="s-old",
                       jobs="s3://bucket/jobs/source-abc", model="s3://bucket/model",
                       bridge="s3://bucket/monitor/session-old")
        with self.assertRaisesRegex(RuntimeError, "different Step"):
            validate_saved_session(receipt, "j-one", "s-new",
                                   build_step(receipt["jobs"], receipt["model"],
                                              receipt["bridge"], 500)["HadoopJarStep"]["Args"],
                                   receipt["jobs"])

    def test_recheck_keeps_earlier_measurement(self):
        receipt = {"checks": [{"check_kind": "initial", "simulation_seconds": 10.45}]}
        reply = {"elapsed_seconds": 16.3, "result": {
            "baseline": {"runs": 500}, "scenario": {"runs": 500}}}
        record_check(receipt, reply, 18.8, "recheck")
        self.assertEqual(len(receipt["checks"]), 2)
        self.assertEqual(receipt["checks"][0]["simulation_seconds"], 10.45)
        self.assertEqual(receipt["checks"][1]["request_round_trip_seconds"], 18.8)
        self.assertEqual(receipt["checks"][1]["check_kind"], "recheck")


if __name__ == "__main__":
    unittest.main()
