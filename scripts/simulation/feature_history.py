"""Join verified EMR features to historical starts and fit train-only profile corrections."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_data import KEY, complete_replays
from scripts.simulation.context_knn import BINS, cell_key, outcome_codes
from scripts.simulation.turnover_context import STEAL, UNMARKED
from scripts.warehouse.possession_features import RATES, WINDOWS
from scripts.warehouse.verify_possession_features import read

PROTOCOL = Path(__file__).resolve().parents[2] / "data/metadata/possession_features_v3_protocol.json"
SPEC = json.loads(PROTOCOL.read_text(encoding="utf-8"))
WINDOWED = {f"{name}_{window}": name for name in RATES for window in WINDOWS}
FAMILIES = {**WINDOWED, "rest": "rest", **{name: name for name in SPEC["live"]}}


def label_turnovers(rows):
    result = rows.copy()
    for boundary in ("start", "end"):
        target = boundary + "_type"
        is_turnover = result[target].eq("turnover")
        credit = result.loc[is_turnover, boundary + "_credit"]
        result.loc[is_turnover, target] = np.where(credit.eq(1), STEAL, UNMARKED)
    return result


def read_history(warehouse, features, seasons, *, cutoff=None):
    """Supply no final scores for training. Use only complete, audited games."""
    import pyarrow.dataset as ds
    training = cutoff is not None
    filt = ds.field("season_id").isin(seasons)
    columns = ["game_id", "season_id", "game_date", "home_team_id", "away_team_id"]
    if not training:
        columns += ["home_final", "away_final"]
    games = read(warehouse / "dim_game", filt, columns)
    games["game_date"] = pd.to_datetime(games.game_date)
    if training:
        games = games.loc[games.game_date < pd.Timestamp(cutoff)]
    elif set(seasons) - set(SPEC["validation"] + [SPEC["test"]]):
        raise ValueError("Scoring outside registered seasons")
    audit = read(warehouse / "game_audit", filt, ["game_id", "status", "possessions"])
    games = games.merge(audit.loc[audit.status.eq("accepted")], on="game_id", validate="one_to_one")
    if games.empty:
        raise ValueError("No eligible games")
    where = filt & ds.field("game_id").isin(games.game_id)
    facts = read(warehouse / "fact_possession", where)
    states = read(features / "possession_context", where)
    rows = facts.merge(states, on=KEY + ["season_id"], validate="one_to_one")
    if len(rows) != len(facts) or len(rows) != len(states):
        raise ValueError("Incomplete possession boundary join")
    counts = rows.groupby("game_id").size().reindex(games.game_id, fill_value=0)
    if not np.array_equal(counts.to_numpy(), games.possessions.to_numpy()):
        raise ValueError("Readback does not match audit")
    rows = rows.merge(games, on=["game_id", "season_id"], validate="many_to_one")
    home = rows.is_home_offense
    rows["defense_team_id"] = np.where(home, rows.away_team_id, rows.home_team_id)
    rows["recent_pace"] = [sum(t) / len(t) if len(t) >= 3 else np.nan for t in rows.recent_seconds]
    if training:
        rows = rows.loc[rows.end_type.ne("period_end") & rows.end_event.ge(rows.start_event)].copy()
        days = (pd.Timestamp(cutoff) - rows.game_date).dt.days
        rows["mass"] = np.select([days < 365.25, days < 730.5, days < 1095.75],
                                 [1., .5, .25], default=.02)
    else:
        rows = complete_replays(rows, read(warehouse / "fact_technical_ft", where))
        if rows.game_id.nunique() != len(games):
            raise ValueError("An accepted game failed score or clock reconciliation")
    return rows.sort_values(["game_id", "seq"]).reset_index(drop=True)


def team_inputs(forms, matchups):
    """Team features per game and direction. No outcomes of the current game."""
    base = matchups[["game_id", "offense_team_id", "defense_team_id"]].drop_duplicates()
    own = forms.rename(columns={"team_id": "offense_team_id"})
    opp = forms.rename(columns={"team_id": "defense_team_id"})
    frame = base.merge(own, on=["game_id", "offense_team_id"], validate="one_to_one")
    frame = frame.merge(opp, on=["game_id", "defense_team_id"], suffixes=("", "_opp"),
                        validate="one_to_one")
    if len(frame) != len(base):
        raise ValueError("Missing team features")
    for suffix in ("", "_opp"):
        prior = frame["prior_date" + suffix]
        if (prior.notna() & prior.ge(frame.game_date)).any():
            raise ValueError("Pregame summary includes same-day or future data")
    for window in WINDOWS:
        frame[f"def_rating_{window}"] = frame[f"def_rating_{window}_opp"]
        name = f"pace_{window}"
        frame[name] = (frame[name] + frame[name + "_opp"]) / 2
    # Group back-to-backs separately from other rest disadvantages.
    rest, other = frame.rest_days, frame.rest_days_opp
    frame["rest"] = np.select(
        [rest.isna() | other.isna(), rest.eq(0) & other.gt(0), other.eq(0) & rest.gt(0),
         rest.lt(other), rest.gt(other)], [-1, 0, 1, 2, 3], default=4)
    return frame.set_index(["game_id", "offense_team_id"])[[*WINDOWED, "rest"]]


def bin_values(values, cuts):
    return np.where(np.isfinite(values), np.searchsorted(cuts, values, side="right"), -1).astype(int)


def encode(rows, forms, cuts=None):
    """Numerical thresholds are fit once per training fold. -1 means a neutral profile."""
    fit = cuts is None
    cuts = {} if fit else cuts
    inputs = team_inputs(forms, rows)
    ids = inputs.index.get_indexer(pd.MultiIndex.from_frame(rows[["game_id", "offense_team_id"]]))
    if (ids < 0).any():
        raise ValueError("Unknown team game")
    encoded = {}
    for name in [*WINDOWED, "recent_pace"]:
        values = (inputs[name] if name in WINDOWED else rows[name]).to_numpy(dtype=float)
        if fit:
            cuts[name] = np.nanquantile(values, [1 / 3, 2 / 3]).tolist()
        bins = bin_values(values, cuts[name])
        encoded[name] = bins[ids] if name in WINDOWED else bins
    encoded["rest"] = inputs.rest.to_numpy(dtype=int)[ids]
    encoded["team_fouls"] = np.minimum(rows.team_fouls.to_numpy(), 4)
    for name in ("bonus", "after_timeout"):
        encoded[name] = rows[name].to_numpy(dtype=int)
    return encoded, cuts


def fit_effects(rows, encoded):
    """Compare observed and expected outcomes within the same historical start cells."""
    keys = [cell_key(*parts) for parts in zip(rows.period_no, rows.start_seconds_remaining,
                                              rows.start_margin_offense, rows.start_type)]
    cells, labels = pd.factorize(pd.Series(keys))
    target = outcome_codes(rows.offense_points.to_numpy(), rows.duration_seconds.to_numpy())
    mass = rows.mass.to_numpy()
    counts = np.bincount(cells * BINS + target, weights=mass, minlength=len(labels)*BINS)
    counts = counts.reshape(len(labels), BINS)
    by_cell = counts / counts.sum(axis=1, keepdims=True)
    prior = SPEC["prior_mass"] * counts.sum(axis=0) / counts.sum()
    effects = {}
    for name, bins in encoded.items():
        ratios = {}
        for level in np.unique(bins):
            if level < 0:
                continue
            mask = bins == level
            observed = np.bincount(target[mask], weights=mass[mask], minlength=BINS)
            exposure = np.bincount(cells[mask], weights=mass[mask], minlength=len(labels))
            expected = exposure @ by_cell
            ratio = np.divide(observed + prior, expected + prior, out=np.ones(BINS), where=expected + prior > 0)
            ratios[int(level)] = np.clip(ratio, *SPEC["ratio_bounds"])
        effects[name] = ratios
    return effects
