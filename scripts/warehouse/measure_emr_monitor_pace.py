"""Measure whether fresh EMR forecasts finish before the next 1x replay start.

Run later, only after the EMR service and versioned model are available. This
script sends real requests; importing it or running its unit test does not.
"""

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import time

try:
    from scripts.warehouse.emr_monitor_client import (get_forecast, post_forecast,
                                                      update_forecast)
except ModuleNotFoundError:
    from emr_monitor_client import get_forecast, post_forecast, update_forecast


def run_deadline_replay(states, make_request, send, poll,
                        clock=time.monotonic, sleep=time.sleep,
                        poll_interval=.1, expected_paths=10000,
                        on_observation=None):
    """Submit every start, checking each result against the next start time."""
    if len(states) < 2 or poll_interval <= 0 or expected_paths < 1:
        raise ValueError("Need two starts, a positive poll interval, and a path count")
    origin = clock()
    first_feed = states[0]["feed_elapsed"]
    session = {}
    observations = []
    last_status = None
    for position, state in enumerate(states):
        scheduled = origin + state["feed_elapsed"] - first_feed
        while clock() < scheduled:
            sleep(min(poll_interval, scheduled - clock()))
        request = make_request(state)
        submitted_at = clock()
        status = update_forecast(session, request, send, poll)
        if position == len(states) - 1:
            last_status = status["status"]
            break
        deadline = origin + states[position + 1]["feed_elapsed"] - first_feed
        while status["status"] == "pending" and clock() < deadline:
            sleep(min(poll_interval, deadline - clock()))
            if clock() >= deadline:
                break
            status = update_forecast(session, request, send, poll)
        result = status.get("result") or {}
        baseline = result.get("baseline") or {}
        scenario = result.get("scenario") or {}
        complete = (status["status"] == "ready" and clock() < deadline
                    and baseline.get("runs") == expected_paths
                    and ("weights" not in request or scenario.get("runs") == expected_paths))
        observation = dict(state_index=request["state_index"],
                                 interval_seconds=deadline - scheduled,
                                 request_lag_seconds=submitted_at - scheduled,
                                 status=status["status"],
                                 observed_elapsed_seconds=clock() - submitted_at,
                                 baseline_paths=baseline.get("runs", 0),
                                 scenario_paths=scenario.get("runs", 0),
                                 on_time=complete)
        observations.append(observation)
        if on_observation is not None:
            on_observation(observation)
    evaluable = len(observations)
    on_time = sum(row["on_time"] for row in observations)
    required = math.ceil(.8 * evaluable)
    return dict(evaluable_starts=evaluable, on_time_starts=on_time,
                required_on_time=required, passes_80_percent=on_time >= required,
                expected_paths_per_side=expected_paths, last_start_status=last_status,
                starts=observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path(".local/emr-monitor-replay"))
    parser.add_argument("--output", type=Path,
                        default=Path(".local/emr-monitor-replay/pace-report.json"))
    parser.add_argument("--expected-paths", type=int, default=10000)
    parser.add_argument("--poll-interval", type=float, default=.1)
    parser.add_argument("--progress", type=Path,
                        default=Path(".local/emr-monitor-replay/pace-progress.jsonl"))
    scenario_group = parser.add_mutually_exclusive_group(required=True)
    scenario_group.add_argument("--scenario-file", type=Path)
    scenario_group.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    url = os.environ.get("GAME_MONITOR_SERVICE_URL")
    token = os.environ.get("GAME_MONITOR_API_TOKEN")
    if not url or (not url.startswith("s3://") and not token):
        raise ValueError("Set GAME_MONITOR_SERVICE_URL and, for HTTP, GAME_MONITOR_API_TOKEN")
    try:
        from scripts.warehouse.game_dashboard import EMR_MODEL_VERSION, build_forecast_request
        from scripts.warehouse.game_simulation import replay_states
        from scripts.warehouse.prepare_game_monitor import load_replay_snapshot
    except ModuleNotFoundError:
        from game_dashboard import EMR_MODEL_VERSION, build_forecast_request
        from game_simulation import replay_states
        from prepare_game_monitor import load_replay_snapshot

    game, replay = load_replay_snapshot(args.cache)
    states = replay_states(game, replay)[:-1]
    scenario = None if args.baseline_only else json.loads(
        args.scenario_file.read_text(encoding="utf-8"))
    if scenario is not None:
        scenario["activation_index"] = states[0]["index"]
    args.progress.parent.mkdir(parents=True, exist_ok=True)
    with args.progress.open("w", encoding="utf-8") as progress:
        def save_progress(row):
            progress.write(json.dumps(row) + "\n")
            progress.flush()

        report = run_deadline_replay(
            states, lambda state: build_forecast_request(game, state, scenario,
                                                         EMR_MODEL_VERSION, replay),
            lambda request: post_forecast(url, token, request),
            lambda: get_forecast(url, token),
            poll_interval=args.poll_interval, expected_paths=args.expected_paths,
            on_observation=save_progress)
    report.update(game_id=game["game_id"], model_version=EMR_MODEL_VERSION,
                  generated_at=datetime.now(timezone.utc).isoformat(),
                  scenario_active=scenario is not None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in
                      ("evaluable_starts", "on_time_starts", "required_on_time",
                       "passes_80_percent", "expected_paths_per_side", "last_start_status")},
                     indent=2))


if __name__ == "__main__":
    main()
