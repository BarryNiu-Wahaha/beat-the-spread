"""Dashboard request ownership without network or Streamlit."""

import unittest
from unittest.mock import Mock, patch
from io import BytesIO
import json

from scripts.game_monitor.emr_monitor_client import get_forecast, post_forecast, update_forecast


def request(index, weights=None):
    return dict(game_id="demo", model_version="emr_conditional_v1",
                state_index=index, state={"index": index}, team_id=1,
                weights=weights)


class ForecastClientTests(unittest.TestCase):
    def test_s3_bridge_uses_request_and_response_objects(self):
        storage = {}
        client = Mock()

        def put_object(**kwargs):
            storage[kwargs["Key"]] = kwargs["Body"]

        def get_object(**kwargs):
            return {"Body": BytesIO(storage[kwargs["Key"]])}

        client.put_object.side_effect = put_object
        client.get_object.side_effect = get_object
        payload = {**request(2), "request_id": "demo-request"}
        with patch("boto3.Session") as session:
            session.return_value.client.return_value = client
            posted = post_forecast("s3://demo-bucket/monitor", "", payload)
            self.assertEqual(posted["revision"], "demo-request")
            self.assertEqual(json.loads(storage["monitor/requests/latest.json"]), payload)
            storage["monitor/responses/latest.json"] = json.dumps(
                {"status": "ready", "request_id": "demo-request"}).encode()
            self.assertEqual(get_forecast("s3://demo-bucket/monitor", "")["status"],
                             "ready")

    def test_one_request_per_state_and_adjustment(self):
        sent = []
        service = {"status": "pending", "revision": 1, "state_index": 0,
                   "game_id": "demo", "model_version": "emr_conditional_v1"}

        def send(value):
            sent.append(value)
            service.update(revision=len(sent), state_index=value["state_index"],
                           request_id=value["request_id"])
            return dict(service)

        session = {}
        self.assertEqual(update_forecast(session, request(0), send,
                                         lambda: dict(service))["status"], "pending")
        update_forecast(session, request(0), send, lambda: dict(service))
        self.assertEqual(len(sent), 1)
        update_forecast(session, request(1), send, lambda: dict(service))
        self.assertEqual(len(sent), 2)
        update_forecast(session, request(1, {"3pt": 1.5}), send,
                        lambda: dict(service))
        self.assertEqual(len(sent), 3)

    def test_old_or_mismatched_result_is_never_current(self):
        session = {}
        current = request(4)
        response = dict(status="pending", revision=7, state_index=4,
                        game_id="demo", model_version="emr_conditional_v1")
        def send(value):
            response["request_id"] = value["request_id"]
            return response

        update_forecast(session, current, send, lambda: response)
        old = {**response, "status": "ready", "state_index": 3,
               "result": {"baseline": {"runs": 10000}}}
        self.assertEqual(update_forecast(session, current, lambda _: None,
                                         lambda: old)["status"], "pending")
        wrong_model = {**old, "state_index": 4, "model_version": "old"}
        self.assertEqual(update_forecast(session, current, lambda _: None,
                                         lambda: wrong_model)["status"], "pending")
        ready = {**response, "status": "ready",
                 "result": {"baseline": {"runs": 10000}}}
        self.assertEqual(update_forecast(session, current, lambda _: None,
                                         lambda: ready)["result"]["baseline"]["runs"], 10000)

    def test_failed_request_is_visible_without_reusing_old_forecast(self):
        session = {}
        response = dict(status="pending", revision=2, state_index=5,
                        game_id="demo", model_version="emr_conditional_v1")
        def send(value):
            response["request_id"] = value["request_id"]
            return response

        update_forecast(session, request(5), send, lambda: response)
        failed = {**response, "status": "failed", "error": "Spark job failed"}
        shown = update_forecast(session, request(5), lambda _: None, lambda: failed)
        self.assertEqual(shown["status"], "failed")
        self.assertNotIn("result", shown)

    def test_timed_out_post_retries_with_same_idempotency_key(self):
        sent = []
        response = dict(status="pending", revision=8, state_index=2,
                        game_id="demo", model_version="emr_conditional_v1")

        def send(value):
            sent.append(value)
            if len(sent) == 1:
                raise ConnectionError("Timed out after server accepted request")
            response["request_id"] = value["request_id"]
            return response

        session = {}
        self.assertEqual(update_forecast(session, request(2), send,
                                         lambda: response)["status"], "failed")
        self.assertEqual(update_forecast(session, request(2), send,
                                         lambda: response)["status"], "pending")
        self.assertEqual(sent[0]["request_id"], sent[1]["request_id"])


if __name__ == "__main__":
    unittest.main()
