"""Check the locked distribution against the sampler on development games only."""
import argparse
from pathlib import Path

import numpy as np

from scripts.simulation.evaluate_roster import verify_lock
from scripts.simulation.feature_model import with_observation
from scripts.simulation.roster_checkpoints import checkpoints
from scripts.simulation.roster_history import PLAN
from scripts.simulation.roster_model import RosterModel
from scripts.simulation.select_roster_features import Scores


def verify(inputs, warehouse, events):
    lock = verify_lock(inputs)
    season = PLAN["selection_seasons"][-1]
    team = lock["team"]
    fold = Scores(inputs, warehouse, season, [team], lock["features"])
    expected = fold.distribution(team, lock["features"])
    reference = fold.distribution("frozen", [])
    game_rows = fold.rows
    probes = np.unique(np.r_[
        np.linspace(0, len(game_rows) - 1, 60, dtype=int),
        game_rows.index[game_rows.after_timeout.eq(1)][:10],
        game_rows.index[game_rows.period_no.ge(4) & game_rows.start_seconds_remaining.le(60)
                        & game_rows.start_margin_offense.abs().le(2)][:12]])
    max_error = 0.
    for i in probes:
        r = game_rows.iloc[i]
        observation = dict(start_credit=r.start_credit, after_timeout=r.after_timeout)
        state = with_observation(dict(start_type=r.start_type, period=r.period_no,
                                      previous_seconds=r.previous_seconds, leader_on=fold.labels["leader_on"][i]),
                                 observation)
        teams = (r.home_team_id, r.away_team_id)
        adjustments = {t: fold.teams[team][r.game_id, t] for t in teams}
        for target, factors, effects in [(expected[i], adjustments, fold.effects),
                                         (reference[i], {t: 1. for t in teams}, {})]:
            model = RosterModel(fold.index, *teams, fold.rules, factors, effects)
            model.reset(state)
            clock = r.start_seconds_remaining
            key, pool = model.candidates(r.offense_team_id, r.period_no, clock,
                                         r.start_margin_offense, state["start_type"])
            actual, _ = model.active.predict(key, pool, clock, adjusted=True)
            np.testing.assert_allclose(actual, target, rtol=0, atol=1e-12)
            max_error = max(max_error, float(np.max(np.abs(target - actual))))
    tasks, skipped = checkpoints(fold, events, team)
    gid, starts, adjustment, _, _ = tasks[0]
    state = starts[0][2]
    home, away = state["home_team_id"], state["away_team_id"]
    model = RosterModel(fold.index, home, away, fold.rules, adjustment, fold.effects)
    paths = model.simulate(state, {}, home, "development", range(5))
    reordered = model.simulate(state, {}, home, "development", reversed(range(5)))
    if paths != reordered[::-1]:
        raise ValueError("A simulated path depends on the preceding path")
    print("Development season", season, "queries", len(probes), "max absolute error", max_error,
          "matched path IDs", len(paths), "checkpoint games", len(tasks), "skips", skipped)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "warehouse", "events"):
        parser.add_argument("--" + name, type=Path, required=True)
    verify(**vars(parser.parse_args()))
