"""Split turnover starts by recorded steals and evaluate on validation games only."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from scripts.simulation.context_artifact import LOCK
from scripts.simulation.context_data import read_split
from scripts.simulation.context_knn import ContextIndex, cell_key, outcome_codes
from scripts.simulation.endgame_context import close_starts, estimate_factors, score_validation
from scripts.simulation.evaluate_context import validate_lock

EVENT_KEY = ["game_id", "period_no", "eventnum"]
STEAL = "turnover_steal"
UNMARKED = "turnover_no_steal_credit"


def read_turnovers(path, rows):
    source = ds.dataset(path, format="parquet", partitioning="hive")
    where = ds.field("source_season").isin([int(s) for s in rows.season_id.unique()])
    where &= ds.field("game_id").isin(rows.game_id.unique())
    where &= ds.field("eventmsgtype") == 5
    return source.to_table(filter=where).to_pandas().rename(columns={"period": "period_no"})


def mark_turnovers(rows, events, *, training):
    """Match an observed start or a sampled historical end to exactly one boundary."""
    source = events.drop_duplicates()
    if source.duplicated(EVENT_KEY).any() or not source.eventmsgtype.eq(5).all():
        raise ValueError("Conflicting or non-turnover source event")
    result = rows.copy()
    audit = dict(input_events=len(events), exact_copies_removed=len(events) - len(source))
    # An end label is allowed only on historical outcomes. Future simulated starts
    # take that label from the sampled row, never from the target game's next play.
    for side in (("start", "end") if training else ("start",)):
        start = side == "start"
        mask = rows[side + "_type"].eq("turnover")
        selected = rows.loc[mask].rename(columns={side + "_event": "eventnum"})
        joined = selected.merge(source, on=EVENT_KEY, how="left", validate="one_to_one", sort=False)
        clock = joined.start_seconds_remaining if start else joined.start_seconds_remaining - joined.duration_seconds
        timestamp = joined.pctimestring.str.extract(r"^(\d{1,2}):([0-5]\d)$").astype(float)
        if not (timestamp[0] * 60 + timestamp[1]).eq(clock).all():
            raise ValueError("Missing turnover event or inconsistent clock")

        # A team turnover can have no player1_team_id. Mirror the warehouse's
        # single-sided description fallback, otherwise reject the unresolved team.
        lost_by = joined.defense_team_id if start else joined.offense_team_id
        home_lost = lost_by.eq(joined.home_team_id)
        player_team = pd.to_numeric(joined.player1_team_id)
        home = joined.homedescription.fillna("")
        away = joined.visitordescription.fillna("")
        fallback = (home.ne("") ^ away.ne("")) & home.ne("").eq(home_lost)
        if not (player_team.eq(lost_by) | (player_team.isna() & fallback)).all():
            raise ValueError("Inconsistent turnover team")
        home_steal = home.str.contains(r"\bSTEAL\b", case=False)
        away_steal = away.str.contains(r"\bSTEAL\b", case=False)
        if ((home_steal & home_lost) | (away_steal & ~home_lost)
                | joined.neutraldescription.fillna("").str.contains(r"\bSTEAL\b", case=False)
                | (home.eq("") & away.eq(""))).any():
            raise ValueError("Missing description or ambiguous steal credit")
        tagged = home_steal | away_steal
        result.loc[mask, side + "_type"] = np.where(tagged, STEAL, UNMARKED)
        audit[side] = dict(matched=len(joined), team_fallback=int(player_team.isna().sum()),
                           steal_credit=int(tagged.sum()))
    return result, audit


def predict(index, validation, spec):
    """Score the 25 joint outcomes using only fields known at the start."""
    probabilities = []
    for row in validation.itertuples():
        key = cell_key(row.period_no, row.start_seconds_remaining, row.start_margin_offense, row.start_type)
        ratios = index.ratios(spec["features"], row.offense_team_id, row.defense_team_id, row.is_home_offense)
        probabilities.append(index.probabilities(key, row.start_seconds_remaining, spec["k"], ratios))
    p = np.stack(probabilities)
    target = outcome_codes(validation.offense_points.to_numpy(), validation.duration_seconds.to_numpy())
    return 1 + np.square(p).sum(axis=1) - 2 * p[np.arange(len(p)), target]


def compare(rows, candidate="split"):
    games = rows.groupby("game_id")[["frozen", candidate]].mean()
    changes = (games[candidate] - games.frozen).to_numpy()
    draws = np.random.default_rng(42).choice(changes, size=(5000, len(games)))
    interval = np.quantile(draws.mean(axis=1), [.025, .975])
    return dict(starts=len(rows), games=len(games), median_seconds=rows.duration_seconds.median(),
                mean_points=rows.offense_points.mean(), frozen_brier=games.frozen.mean(),
                candidate_brier=games[candidate].mean(), change=changes.mean(), descriptive_95pct=interval.tolist())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warehouse", required=True)
    parser.add_argument("--events", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    training, _ = read_split(args.warehouse, "train")
    validate_lock(lock, training)
    validation, _ = read_split(args.warehouse, "validation")
    if sorted(validation.game_id.unique()) != lock["validation_game_ids"]:
        raise ValueError("Validation membership changed")
    enriched, train_audit = mark_turnovers(training, read_turnovers(args.events, training), training=True)
    labeled, val_audit = mark_turnovers(validation, read_turnovers(args.events, validation), training=False)
    positive = validation.start_seconds_remaining.gt(0)
    panel = labeled.loc[positive].copy()
    spec = lock["selected"]
    panel["frozen"] = predict(ContextIndex(training), validation.loc[positive], spec)
    index = ContextIndex(enriched)
    panel["split"] = predict(index, panel, spec)
    # Reuse the split model outside the final-minute gate. On eligible starts,
    # score the combined sampler and verify its unadjusted score against the split.
    late = score_validation(index, panel, spec, estimate_factors(training))
    if set(late.index) != set(close_starts(panel).index):
        raise ValueError("Final-minute membership changed")
    np.testing.assert_allclose(panel.loc[late.index, "split"], late.frozen_joint_brier, rtol=0, atol=1e-12)
    panel["combined"] = panel.split.copy()
    panel.loc[late.index, "combined"] = late.signed_joint_brier
    turnovers = panel.start_type.isin([STEAL, UNMARKED])
    scores = dict(all_starts=compare(panel), other_starts=compare(panel.loc[~turnovers]),
                  turnovers=compare(panel.loc[turnovers]), steal=compare(panel.loc[panel.start_type.eq(STEAL)]),
                  no_steal_credit=compare(panel.loc[panel.start_type.eq(UNMARKED)]))
    if abs(scores["all_starts"]["frozen_brier"] - lock["selected"]["joint_brier"]) > 1e-12:
        raise ValueError("Frozen validation score changed")
    results = dict(split="validation", training_sha256=lock["training_sha256"],
                   training_join=train_audit, validation_join=val_audit,
                   turnover_split_only=scores, combined_all_starts=compare(panel, "combined"),
                   combined_close_starts=compare(panel.loc[late.index], "combined"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(results, output, indent=2, allow_nan=False)
        output.write("\n")
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
