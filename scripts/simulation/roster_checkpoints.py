"""Build matched in-period and quarter-start queries for the frozen v4 study."""
from collections import defaultdict
from hashlib import sha256

import numpy as np
import pyarrow.dataset as ds

from scripts.simulation.feature_model import with_observation
from scripts.simulation.roster_history import PLAN
from scripts.warehouse.verify_possession_features import read


def technical_clocks(events, season, technical, ids):
    """Get event clocks for made technical free throws before each observed boundary."""
    points = technical.loc[technical.game_id.isin(ids) & technical.technical_points.gt(0)].copy()
    result = defaultdict(list)
    if points.empty:
        return result
    where = ((ds.field("source_season") == season) & ds.field("game_id").isin(points.game_id.unique())
             & (ds.field("eventmsgtype") == 3) & (ds.field("eventmsgactiontype") == 16))
    raw = read(events, where, ["game_id", "period", "eventnum", "pctimestring"]).drop_duplicates()
    raw = raw.rename(columns={"period": "period_no", "eventnum": "event_no"})
    joined = points.merge(raw, on=["game_id", "period_no", "event_no"], validate="one_to_one")
    if len(joined) != len(points):
        raise ValueError("Technical free throw clock mismatch")
    for r in joined.itertuples(index=False):
        minute, sec = map(int, r.pctimestring.split(":"))
        result[r.game_id, r.period_no].append((minute * 60 + sec, r.event_no, r.team_id, r.technical_points))
    return result


def query_state(row, game, extras):
    home, away = int(row.home_team_id), int(row.away_team_id)
    score = {home: int(row.home_before_period), away: int(row.away_before_period)}
    if row.start_type != "period_start":
        before = game.loc[game.period_no.eq(row.period_no) & game.seq.lt(row.seq)]
        for team, points in before.groupby("offense_team_id").offense_points.sum().items():
            score[team] += int(points)
        for seconds, event, team, points in extras:
            if (-seconds, event) <= (-row.start_seconds_remaining, row.start_event):
                score[team] += int(points)
    offense = int(row.offense_team_id)
    margin = score[offense] - score[away if offense == home else home]
    if margin != row.start_margin_offense:
        return None
    return dict(home_team_id=home, away_team_id=away, home_score=score[home], away_score=score[away],
                offense_team_id=offense, period=int(row.period_no), clock=int(row.start_seconds_remaining),
                start_type=row.start_type, previous_seconds=int(row.previous_seconds) if np.isfinite(row.previous_seconds) else -1,
                leader_on=int(row.leader_on) if np.isfinite(row.leader_on) else -1)


def checkpoints(fold, events, variant):
    rank = lambda gid: sha256(("roster-v4:" + gid).encode()).hexdigest()
    ids = sorted(fold.keys, key=rank)[:PLAN["path_games"]]
    if len(ids) != PLAN["path_games"]:
        raise ValueError("Insufficient eligible games")
    ledger = technical_clocks(events, fold.season, fold.technical, ids)
    tasks, skipped = [], defaultdict(int)
    for gid, game in fold.rows.loc[fold.rows.game_id.isin(ids)].groupby("game_id"):
        period = game.period_no
        clock = game.start_seconds_remaining
        opening = game.start_type.eq("period_start")
        masks = {"q1_open": period.eq(1) & opening, "q2_mid": period.eq(2) & clock.le(360),
                 "q3_open": period.eq(3) & opening, "q4_late": period.eq(4) & clock.le(180),
                 "timeout": game.after_timeout.eq(1) & ~opening}
        starts = []
        for label, mask in masks.items():
            if not mask.any():
                skipped[label + "_absent"] += 1
                continue
            row = next(game.loc[mask].itertuples(index=False))
            # Score the prefix using every previous possession, including zero-clock rows.
            full_game = fold.games.loc[fold.games.game_id.eq(gid)]
            state = query_state(row, full_game, ledger[gid, row.period_no])
            if state is None:
                skipped[label + "_score_mismatch"] += 1
                continue
            observed = dict(start_credit=int(row.start_credit), after_timeout=int(row.after_timeout))
            starts.append((label, int(row.seq), with_observation(state, observed)))
        if not starts:
            raise ValueError("Missing checkpoint game")
        first = game.iloc[0]
        adjustments = {int(team): fold.teams[variant][gid, team] for team in
                       (first.home_team_id, first.away_team_id)}
        # Keep scoring labels outside of all input state dictionaries.
        tasks.append((gid, starts, adjustments, int(first.home_final), int(first.away_final)))
    return tasks, dict(skipped)
