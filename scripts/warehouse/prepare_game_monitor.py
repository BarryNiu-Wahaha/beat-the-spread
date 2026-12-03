"""Prepare a read-only, dated game monitor snapshot from the verified warehouse."""

import argparse
from datetime import date, datetime
import json
import os
from pathlib import Path
import random

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.fs as fs
import pyarrow.parquet as pq

try:
    from scripts.warehouse.game_simulation import MODEL_VERSION
except ModuleNotFoundError:
    from game_simulation import MODEL_VERSION


SOURCE = "s3://draftkings-datalake/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg"
GAME_ID = "0022201224"
FACT_COLUMNS = (
    "game_id", "period_no", "start_event", "end_event", "offense_team_id",
    "start_seconds_remaining", "start_margin_offense", "start_type", "end_type",
    "offense_points", "duration_seconds", "fg2_attempts", "fg3_attempts",
    "offensive_ft_attempts", "turnovers", "is_home_offense", "rule_version",
    "season_id",
)


def datasets(source):
    """Return a table reader for either a local fixture or an S3 batch."""
    if source.startswith("s3://"):
        filesystem = fs.S3FileSystem(region="us-east-1")
        root = source[5:].rstrip("/")
    else:
        filesystem = None
        root = str(Path(source).resolve())

    def table(name, columns=None, filter=None):
        dataset = ds.dataset(root + "/" + name, filesystem=filesystem,
                             format="parquet", partitioning="hive")
        return dataset.to_table(columns=columns, filter=filter)

    def batches(name, columns=None):
        dataset = ds.dataset(root + "/" + name, filesystem=filesystem,
                             format="parquet", partitioning="hive")
        return dataset.scanner(columns=columns, batch_size=32768).to_batches()

    return table, batches


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _write_json(path, value):
    path.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")


def historical_game_weight(target, source):
    """Demo prior: recent games and games involving replay teams get more weight."""
    days = (_date(target["game_date"]) - _date(source["game_date"])).days
    if days <= 0:
        raise ValueError("Historical game must predate replay game")
    recency = max(0.1, 2 ** (-days / (365.25 * 3)))
    target_teams = {int(target["home_team_id"]), int(target["away_team_id"])}
    source_teams = {int(source["home_team_id"]), int(source["away_team_id"])}
    team_factor = 1.5 ** len(target_teams & source_teams)
    return round(recency * team_factor, 8)


def prepare_replay_snapshot(source: str, destination: Path, game_id: str = GAME_ID) -> dict:
    """Save only one verified replay for the EMR-triggered dashboard mode."""
    table, _ = datasets(source)
    games = table("dim_game").to_pylist()
    audits = table("game_audit").to_pylist()
    game_rows = [row for row in games if row["game_id"] == game_id]
    audit_rows = [row for row in audits if row["game_id"] == game_id]
    if len(game_rows) != 1 or len(audit_rows) != 1:
        raise ValueError("Selected game is missing or duplicated in the warehouse")
    game, audit = game_rows[0], audit_rows[0]
    if audit["status"] != "accepted" or int(audit["possessions"]) < 1:
        raise ValueError("Replay game must have accepted audit status and possessions")
    facts = table("fact_possession", columns=list(FACT_COLUMNS),
                  filter=((ds.field("season_id") == int(game["season_id"]))
                          & (ds.field("game_id") == game_id)))
    replay = sorted(facts.to_pylist(),
                    key=lambda row: (row["period_no"], row["start_event"]))
    if len(replay) != int(audit["possessions"]):
        raise ValueError("Replay possession count differs from audit")
    if len({(r["period_no"], r["start_event"]) for r in replay}) != len(replay):
        raise ValueError("Duplicate replay possession start")
    home, away = int(game["home_team_id"]), int(game["away_team_id"])
    scores = {home: 0, away: 0}
    previous_period, previous_clock, previous_end = 0, 10**9, 10**9
    for row in replay:
        period = int(row["period_no"])
        clock = int(row["start_seconds_remaining"])
        duration = int(row["duration_seconds"])
        team = int(row["offense_team_id"])
        if int(row["end_event"]) < int(row["start_event"]):
            raise ValueError("Replay possession event boundary runs backwards")
        if team not in scores or clock < 0 or duration < 0 or duration > clock or int(row["offense_points"]) < 0:
            raise ValueError("Invalid replay possession score, team, or clock")
        if period < previous_period or (period == previous_period and clock > previous_clock):
            raise ValueError("Replay possessions are not in game-clock order")
        if period == previous_period and clock > previous_end:
            raise ValueError("Replay possession clock overlap")
        previous_period, previous_clock, previous_end = period, clock, clock - duration
        scores[team] += int(row["offense_points"])
    if (scores[home], scores[away]) != (int(game["home_final"]), int(game["away_final"])):
        raise ValueError("Replay possession score differs from game final")
    teams = {int(row["team_id"]): row for row in table("dim_team").to_pylist()}
    game["game_date"] = _date(game["game_date"]).isoformat()
    game["home_name"] = teams.get(home, {}).get("full_name") or str(home)
    game["away_name"] = teams.get(away, {}).get("full_name") or str(away)
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    manifest = dict(mode="emr_replay_only", source=source, game_id=game_id,
                    game_date=game["game_date"], audit_status=audit["status"],
                    replay_possessions=len(replay),
                    rule_version=sorted({row["rule_version"] for row in replay}))
    _write_json(destination / "game.json", game)
    _write_json(destination / "replay.json", replay)
    _write_json(destination / "manifest.json", manifest)
    return manifest


def load_replay_snapshot(directory: Path) -> tuple[dict, list[dict]]:
    """Load a replay-only cache without historical samples or forecasts."""
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    game = json.loads((directory / "game.json").read_text(encoding="utf-8"))
    replay = json.loads((directory / "replay.json").read_text(encoding="utf-8"))
    if (manifest.get("mode") != "emr_replay_only"
            or manifest.get("audit_status") != "accepted"
            or manifest.get("game_id") != game.get("game_id")
            or manifest.get("replay_possessions") != len(replay)):
        raise ValueError("Incomplete or inconsistent EMR replay cache")
    return game, replay


def prepare_snapshot(source: str, destination: Path, game_id: str = GAME_ID,
                     sample_cap: int = 100000) -> dict:
    """Validate one accepted replay and retain a bounded pregame sample pool."""
    if sample_cap < 1:
        raise ValueError("sample_cap must be positive")
    table, batches = datasets(source)
    games = table("dim_game").to_pylist()
    audits = table("game_audit").to_pylist()
    game_rows = [row for row in games if row["game_id"] == game_id]
    audit_rows = [row for row in audits if row["game_id"] == game_id]
    if len(game_rows) != 1 or len(audit_rows) != 1:
        raise ValueError("Selected game is missing or duplicated in the verified batch")
    game = game_rows[0]
    audit = audit_rows[0]
    if audit["status"] != "accepted":
        raise ValueError("Selected game must have accepted audit status")
    if int(audit["possessions"]) < 1:
        raise ValueError("Accepted game has no possessions")
    facts = table("fact_possession", columns=list(FACT_COLUMNS),
                  filter=(ds.field("season_id") == int(game["season_id"])))
    replay = sorted((row for row in facts.to_pylist() if row["game_id"] == game_id),
                    key=lambda row: (row["period_no"], row["start_event"]))
    if len(replay) != int(audit["possessions"]):
        raise ValueError("Possession count differs from accepted audit")
    if len({(r["period_no"], r["start_event"]) for r in replay}) != len(replay):
        raise ValueError("Duplicate possession start")
    home = int(game["home_team_id"])
    away = int(game["away_team_id"])
    scores = {home: 0, away: 0}
    last_period, last_clock, last_end_clock = 0, 10**9, 10**9
    for row in replay:
        period = int(row["period_no"])
        clock = int(row["start_seconds_remaining"])
        duration = int(row["duration_seconds"])
        points = int(row["offense_points"])
        team = int(row["offense_team_id"])
        if int(row["end_event"]) < int(row["start_event"]):
            raise ValueError("Possession event boundary runs backwards")
        if team not in scores or points < 0 or duration < 0 or clock < 0 or duration > clock:
            raise ValueError("Invalid possession score, team, or clock")
        if period < last_period or (period == last_period and clock > last_clock):
            raise ValueError("Possessions are not in game-clock order")
        if period == last_period and clock > last_end_clock:
            raise ValueError("Possession clock overlap")
        if period != last_period:
            last_clock = 10**9
        last_period, last_clock, last_end_clock = period, clock, clock - duration
        scores[team] += points
    if (scores[home], scores[away]) != (int(game["home_final"]), int(game["away_final"])):
        raise ValueError("Possession score differs from game final")

    teams = {int(row["team_id"]): row for row in table("dim_team").to_pylist()}
    game["game_date"] = _date(game["game_date"]).isoformat()
    game["home_name"] = teams.get(home, {}).get("full_name") or str(home)
    game["away_name"] = teams.get(away, {}).get("full_name") or str(away)
    cutoff = _date(game["game_date"])
    eligible_games = {row["game_id"]: row for row in games
                      if _date(row["game_date"]) < cutoff}
    game_weights = {key: historical_game_weight(game, row)
                    for key, row in eligible_games.items()}
    eligible = set(eligible_games)
    eligible &= {row["game_id"] for row in audits if row["status"] == "accepted"}
    rng = random.Random(20261202)
    samples = []
    eligible_count = 0
    excluded_invalid = 0
    for batch in batches("fact_possession", columns=list(FACT_COLUMNS)):
        for row in batch.to_pylist():
            if row["game_id"] not in eligible:
                continue
            source_game = eligible_games[row["game_id"]]
            if (int(row["end_event"]) < int(row["start_event"])
                    or int(row["duration_seconds"]) < 0
                    or int(row["duration_seconds"]) > int(row["start_seconds_remaining"])
                    or int(row["offense_points"]) < 0
                    or int(row["offense_team_id"]) not in
                    (int(source_game["home_team_id"]), int(source_game["away_team_id"]))):
                excluded_invalid += 1
                continue
            eligible_count += 1
            row["base_weight"] = game_weights[row["game_id"]]
            if len(samples) < sample_cap:
                samples.append(row)
            else:
                index = rng.randrange(eligible_count)
                if index < sample_cap:
                    samples[index] = row
    if not samples:
        raise ValueError("No accepted pregame possessions available for forecasts")
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    _write_json(destination / "game.json", game)
    _write_json(destination / "replay.json", replay)
    pq.write_table(pa.Table.from_pylist(samples), destination / "samples.parquet")
    manifest = dict(source=source, game_id=game_id, game_date=game["game_date"],
                    model_version=MODEL_VERSION,
                    game_weight_rule="3-year recency half-life; 1.5x per shared team; 0.1 recency floor",
                    audit_status=audit["status"], rule_version=sorted({r["rule_version"] for r in replay}),
                    replay_possessions=len(replay), eligible_possessions=eligible_count,
                    retained_samples=len(samples), sample_cap=sample_cap,
                    excluded_invalid_samples=excluded_invalid)
    _write_json(destination / "manifest.json", manifest)
    return manifest


def load_snapshot(directory: Path) -> tuple[dict, list[dict], list[dict]]:
    """Load a prepared snapshot and reject incomplete cache contents."""
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    game = json.loads((directory / "game.json").read_text(encoding="utf-8"))
    replay = json.loads((directory / "replay.json").read_text(encoding="utf-8"))
    samples = pq.read_table(directory / "samples.parquet").to_pylist()
    if (manifest["audit_status"] != "accepted" or game["game_id"] != manifest["game_id"]
            or len(replay) != manifest["replay_possessions"]
            or len(samples) != manifest["retained_samples"]):
        raise ValueError("Incomplete or inconsistent game monitor cache")
    return game, replay, samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=SOURCE)
    parser.add_argument("--game-id", default=GAME_ID)
    parser.add_argument("--destination", type=Path, default=Path(".local/game-monitor"))
    parser.add_argument("--aws-profile", help="Existing AWS CLI profile for S3 reads")
    parser.add_argument("--sample-cap", type=int, default=100000)
    parser.add_argument("--baseline-runs", type=int, default=250)
    parser.add_argument("--replay-only", action="store_true",
                        help="For EMR mode: save only the observed game, without samples or forecasts")
    args = parser.parse_args()
    if args.aws_profile:
        os.environ["AWS_PROFILE"] = args.aws_profile
    if args.replay_only:
        print(json.dumps(prepare_replay_snapshot(args.source, args.destination,
                                                 args.game_id), indent=2))
        return
    manifest = prepare_snapshot(args.source, args.destination, args.game_id, args.sample_cap)
    try:
        from scripts.warehouse.game_simulation import precompute_baselines
    except ModuleNotFoundError:
        from game_simulation import precompute_baselines
    game, replay, samples = load_snapshot(args.destination)
    baselines = precompute_baselines(game, replay, samples, runs=args.baseline_runs)
    _write_json(args.destination / "baselines.json", baselines)
    manifest["baseline_runs"] = args.baseline_runs
    _write_json(args.destination / "manifest.json", manifest)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
