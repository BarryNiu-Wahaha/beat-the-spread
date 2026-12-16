"""Chronological v4 features. The league history stays fixed within an evaluation season."""
from bisect import bisect_right
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from scripts.simulation.context_data import complete_replays
from scripts.simulation.context_knn import BINS, outcome_codes
from scripts.simulation.feature_history import bin_values
from scripts.warehouse.export_rotation_events import REPLAY
from scripts.warehouse.verify_possession_features import read


PROTOCOL = Path(__file__).resolve().parents[2] / "data/metadata/roster_forecast_v4_protocol.json"
PLAN = json.loads(PROTOCOL.read_text(encoding="utf-8"))
LOCK = PROTOCOL.with_name("roster_forecast_v4_lock.json")
DYNAMIC = ("quarter", "previous_duration", "game_pace", "late_pressure", "clock_detail")
LIVE = ("shot_load", "minute_load", "leader_on", "def_shot_load", "def_minute_load",
        "def_leader_on", "usage_gap")
PREGAME = ("shot_concentration", "continuity", "def_continuity")
RETENTION = {"retention": "continuity", "shot_retention": "shot_overlap",
             "minute_retention": "minute_overlap"}


def fingerprint(obj):
    return sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def eligible(frame):
    return frame.loc[frame.end_type.ne("period_end") & frame.end_event.ge(frame.start_event)].copy()


def prior_seasons(season):
    valid = [*PLAN["selection_seasons"], PLAN["test_season"], PLAN["transfer_season"]]
    if season not in valid:
        raise ValueError("Season outside registered panels")
    return range(season - PLAN["train_seasons"], season)


def training_rows(inputs, season):
    cutoff = pd.Timestamp(year=season - 20000, month=10, day=1)
    prior = prior_seasons(season)
    rows = pd.concat([pd.read_parquet(inputs / f"{s}.parquet") for s in prior], ignore_index=True)
    if (rows.game_id.eq(REPLAY).any() or not rows.season_id.isin(prior).all()
            or rows.game_date.max() >= cutoff or {"home_final", "away_final"} & set(rows.columns)):
        raise ValueError("Invalid reference history")
    rows = eligible(rows).sort_values(["game_id", "seq"]).reset_index(drop=True)
    days = (cutoff - rows.game_date).dt.days
    rows["mass"] = np.select([days < 365.25, days < 730.5, days < 1095.75], [1., .5, .25], default=.02)
    return rows


def evaluation_rows(inputs, warehouse, season, training):
    prior_seasons(season)
    rows = pd.read_parquet(inputs / f"{season}.parquet")
    if season == PLAN["transfer_season"]:
        rows = rows.loc[rows.game_date.lt(pd.Timestamp(PLAN["transfer_end_exclusive"]))].copy()
    if (not rows.season_id.eq(season).all() or REPLAY in set(rows.game_id)
            or rows.game_date.min() <= training.game_date.max()
            or set(rows.game_id) & set(training.game_id)):
        raise ValueError("Invalid evaluation dates or membership")
    where = (ds.field("season_id") == season) & ds.field("game_id").isin(rows.game_id.unique())
    scores = read(warehouse / "dim_game", where, ["game_id", "home_final", "away_final"])
    tech = read(warehouse / "fact_technical_ft", where)
    games = rows.merge(scores, on="game_id", validate="many_to_one")
    replay = complete_replays(games, tech)
    if len(replay) != len(rows):
        raise ValueError("Failure reconciling scores or period clocks")
    return replay.sort_values(["game_date", "game_id", "seq"]).reset_index(drop=True), tech


def state_levels(period, clock, margin, seq, previous):
    """Only game-clock time, possession count and prior outcomes travel down simulated paths."""
    elapsed = 720 * min(period, 4) + 300 * max(period - 4, 0) - clock
    pace = bisect_right((13.0, 15.0, 17.0), elapsed / seq) if seq >= 12 else -1
    duration = bisect_right((8, 14, 20), previous) if previous >= 0 else -1
    pressure = -1
    if period >= 4 and 0 < clock <= 90 and abs(margin) <= 8:
        pressure = (3 if clock > 45 else 0) + int(margin > 0) - int(margin < 0) + 1
    detail = bisect_right((3, 7, 12, 18, 24, 30, 36, 42), clock) if 0 < clock <= 45 else -1
    return (min(period, 5) - 1, duration, pace, pressure, detail)


def encode(rows, cuts=None):
    fit = cuts is None
    cuts = {} if fit else cuts
    labels = {}
    for name in LIVE + PREGAME:
        values = rows.shot_load - rows.def_shot_load if name == "usage_gap" else rows[name]
        values = values.to_numpy(dtype=float)
        if name.endswith("leader_on"):
            labels[name] = np.where(np.isfinite(values), values, -1).astype(int)
            continue
        if fit:
            cuts[name] = np.nanquantile(values, [1/3, 2/3]).tolist()
        labels[name] = bin_values(values, cuts[name])
    cols = ["period_no", "start_seconds_remaining", "start_margin_offense", "seq", "previous_seconds"]
    parts = [state_levels(*args) for args in rows[cols].itertuples(index=False, name=None)]
    labels.update(zip(DYNAMIC, np.asarray(parts, dtype=int).T, strict=True))
    if set(labels) != set(PLAN["effects"]):
        raise ValueError("Unexpected feature labels")
    return labels, cuts


def smooth(counts, league, prior):
    """Posterior ratio relative to the frozen, weighted league distribution."""
    mass = PLAN["prior_mass"]
    expected = (counts.sum() + mass) * league
    return np.divide(counts + mass * league * prior, expected, out=np.ones(BINS), where=expected > 0)


def game_histograms(frame):
    codes = outcome_codes(frame.offense_points.to_numpy(), frame.duration_seconds.to_numpy())
    labels, keys = pd.factorize(pd.MultiIndex.from_frame(frame[["game_id", "offense_team_id"]]))
    counts = np.bincount(labels * BINS + codes, minlength=len(keys) * BINS).reshape(-1, BINS)
    return dict(zip(keys, counts, strict=True))


def team_adjustments(training, games, index, pregame, variants):
    """Record a matchup before adding any of that game's outcomes to future team history."""
    names = [name for name in variants if name != "frozen"]
    if not names:
        return {}
    if set(names) - set(PLAN["team_variants"]):
        raise ValueError("Unknown team profile")
    league = np.bincount(index.codes, weights=index.mass, minlength=BINS)
    league /= league.sum()
    counts = game_histograms(pd.concat([training, eligible(games)], ignore_index=True))
    fields = ["game_id", "game_date", "home_team_id", "away_team_id"]
    history = training[fields].drop_duplicates().sort_values(["game_date", "game_id"])
    panel = games[fields].drop_duplicates().sort_values(["game_date", "game_id"])
    rolling = defaultdict(list)
    current = defaultdict(lambda: np.zeros(BINS))
    last_day = {}
    result = {name: {} for name in names}

    def observe(gid, day, home, away, in_season):
        for offense, defense in ((home, away), (away, home)):
            vector = counts[gid, offense]
            for key in (("offense", offense), ("defense", defense)):
                rolling[key].append(vector)
                if in_season:
                    current[key] += vector
            last_day[offense] = day

    for values in history.itertuples(index=False, name=None):
        observe(*values, False)
    for gid, day, home, away in panel.itertuples(index=False, name=None):
        for offense, defense in ((home, away), (away, home)):
            weights = {name: np.ones(BINS) for name in names}
            for key in (("offense", offense), ("defense", defense)):
                team = key[1]
                if team in last_day and last_day[team] >= day:
                    raise ValueError("Same-day or future team data")
                frozen = index.profiles.get(key, np.ones(BINS))
                for name in names:
                    if name in ("last10", "last20"):
                        recent = sum(rolling[key][-int(name[4:]):], start=np.zeros(BINS))
                        ratio = smooth(recent, league, 1.)
                    else:
                        prior = frozen
                        if name == "season":
                            prior = 1.
                        if name in RETENTION:
                            strength = pregame[gid, team][RETENTION[name]]
                            if np.isfinite(strength):
                                prior = 1. + strength * (frozen - 1.)
                        ratio = smooth(current[key], league, prior)
                    weights[name] *= ratio / frozen
            for name in names:
                result[name][gid, offense] = weights[name]
        observe(gid, day, home, away, True)
    return result
