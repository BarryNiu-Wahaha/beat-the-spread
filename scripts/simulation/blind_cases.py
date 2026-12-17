"""Issue anonymized, prefix-only Q3 prompts and evaluate a completed cohort."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from scripts.game_monitor.blind_decisions import DecisionBook, CONTROL_KEYS, WEIGHTS
from scripts.simulation.calibrate_forecasts import write_json
from scripts.simulation.calibration_replay import history, load_season, locked_map, simulate
from scripts.simulation.calibration_scores import four_arm_trial
from scripts.simulation.context_knn import BINS, outcome_codes
from scripts.simulation.feature_model import fit
from scripts.simulation.path_calibration import central_interval, distribution
from scripts.simulation.roster_history import eligible, fingerprint, smooth
from scripts.warehouse.prepare_calibration import PLAN, digest, reconstruct, schedule
from scripts.warehouse.verify_possession_features import read


def frozen_profiles(index, earlier):
    """All April prompts use only the same through-March team evidence."""
    if not earlier.game_date.lt(PLAN["blind_from"]).all():
        raise ValueError("Reserved games cannot enter the team profiles")
    league = np.bincount(index.codes, weights=index.mass, minlength=BINS)
    league /= league.sum()
    factors = {}
    rows = eligible(earlier)
    for role, column in (("offense", "offense_team_id"), ("defense", "defense_team_id")):
        for team, group in rows.groupby(column):
            codes = outcome_codes(group.offense_points.to_numpy(), group.duration_seconds.to_numpy())
            counts = np.bincount(codes, minlength=BINS)
            prior = index.profiles.get((role, team), np.ones(BINS))
            factors[role, team] = smooth(counts, league, prior) / prior
    return factors


def prefix_tables(warehouse, events):
    """Read only the first half and identifiers of the confirmed next possession."""
    season = PLAN["test"]
    games = schedule(warehouse, season)
    games = games.loc[games.game_date.ge(PLAN["blind_from"])].copy()
    ids = ds.field("game_id").isin(games.game_id.to_list())
    where = (ds.field("season_id") == season) & ids
    half = ds.field("period_no") <= 2
    facts = read(warehouse / "fact_possession", where & half)
    opening = (ds.field("period_no") == 3) & (ds.field("start_type") == "period_start")
    cols = ["game_id", "offense_team_id", "start_seconds_remaining", "start_margin_offense"]
    q3 = read(warehouse / "fact_possession", where & opening, cols).set_index("game_id")
    if not q3.index.is_unique:
        raise ValueError("Duplicate Q3 opening")
    tech = read(warehouse / "fact_technical_ft", where & half, ["game_id", "team_id", "technical_points"])
    totals = tech.groupby(["game_id", "team_id"]).technical_points.sum().to_dict()
    controls = read(events, ids & (ds.field("source_season") == season) & (ds.field("period") <= 2)
                    & ds.field("eventmsgtype").isin([5, 6, 9]))
    games["possessions"] = games.game_id.map(facts.groupby("game_id").size())
    rows, issues = reconstruct(games, facts, controls)
    if (issues or set(q3.index) != set(games.game_id) or len(rows) != len(facts)
            or not q3.start_seconds_remaining.eq(720).all()):
        raise ValueError(f"Incomplete blind prefix: {issues}")
    return games, rows, q3, totals


def prefix_view(rows):
    """The two ten-possession samples are disjoint. Event indicators may overlap."""
    if rows.empty or rows.period_no.gt(2).any():
        raise ValueError("Only first-half possessions are visible")

    def stats(part):
        if len(part) == 0:
            raise ValueError("Empty history window")
        return dict(n=len(part), pace=round(float(part.duration_seconds.mean()), 2),
                    points=int(part.offense_points.sum()),
                    three=int(part.fg3_attempts.gt(0).sum()), two=int(part.fg2_attempts.gt(0).sum()),
                    ft=int(part.offensive_ft_attempts.gt(0).sum()), turnover=int(part.turnovers.gt(0).sum()))

    return dict(half=stats(rows), previous=stats(rows.iloc[-20:-10]), recent=stats(rows.tail(10)))


def baseline_view(paths):
    summary = dict(n=len(paths), home_win=round(float(np.mean(paths[:, 0] > 0)), 4))
    for axis, name in enumerate(("margin", "total")):
        x, _, cdf = distribution(paths[:, axis], np.full(len(paths), 1. / len(paths)))
        lo, hi = central_interval(x, cdf, 80)
        summary[name] = dict(mean=round(float(x.mean()), 2), low=int(lo), high=int(hi))
    return summary


def build(root, warehouse, events):
    dev = root / "dev"
    lock = locked_map(dev)
    if list(CONTROL_KEYS) != PLAN["controls"] or list(WEIGHTS) != PLAN["weight_choices"]:
        raise ValueError("Control mismatch")
    season = PLAN["test"]
    index, rules = fit(history(dev, season))
    profiles = frozen_profiles(index, load_season(root / "test", season))
    games, rows, q3, extras = prefix_tables(warehouse, events)
    print("Confirmed blind prefixes", len(games), flush=True)
    output = root / "blind"
    output.mkdir(exist_ok=False)
    for cohort, fixtures in (("pilot", games.iloc[:PLAN["blind_pilot"]]), ("study", games.iloc[PLAN["blind_pilot"]:])):
        folder = output / cohort
        folder.mkdir()
        cards, keys, baselines = [], [], []
        for i, game in enumerate(fixtures.itertuples(index=False), 1):
            gid = game.game_id
            half = rows.loc[rows.game_id.eq(gid)].sort_values("seq")
            home, away = int(game.home_team_id), int(game.away_team_id)
            offense = int(q3.loc[gid, "offense_team_id"])
            scores, factors, stats = {}, {}, {}
            for side, team, opponent in (("home", home, away), ("away", away, home)):
                possessions = half.loc[half.offense_team_id.eq(team)]
                scores[team] = int(possessions.offense_points.sum() + extras.get((gid, team), 0))
                factors[team] = profiles["offense", team] * profiles["defense", opponent]
                stats[side] = prefix_view(possessions)
            margin = scores[home] - scores[away]
            if (offense not in (home, away) or half.duration_seconds.sum() != 1440
                    or margin != q3.loc[gid, "start_margin_offense"] * (1 if offense == home else -1)):
                raise ValueError("Invalid Q3 boundary")
            state = dict(home_team_id=home, away_team_id=away, home_score=scores[home], away_score=scores[away],
                         period=3, clock=720, offense_team_id=offense, start_type="period_start",
                         after_timeout=0, previous_seconds=-1, leader_on=-1)
            paths = simulate(index, rules, gid, factors, len(half), state, home, {})
            baselines.append(paths)
            cards.append(dict(case=f"{cohort[0].upper()}{i:02d}", home_score=scores[home],
                              away_score=scores[away], offense="home" if offense == home else "away",
                              **stats, forecast=baseline_view(paths)))
            keys.append(dict(game_id=gid, seq=len(half), state=state,
                             factors={str(t): a.tolist() for t, a in factors.items()}))
        deck = dict(cohort=cohort, version=PLAN["version"], lock=fingerprint(lock), cards=cards)
        write_json(folder / "cards.json", deck)
        np.savez_compressed(folder / "paths.npz", paths=baselines)
        write_json(folder / "private.json", dict(deck=fingerprint(deck), cases=keys,
                                                 paths=digest(folder / "paths.npz")))
        print(cohort, len(cards), fingerprint(deck), flush=True)


def verify_prompts(root, cohort, book):
    """Check the issued prompts and baseline paths without any warehouse connection."""
    folder = root / "blind" / cohort
    lock = locked_map(root / "dev")
    manifest = json.loads((folder / "private.json").read_text(encoding="utf-8"))
    if (book.root != manifest["deck"] or fingerprint(lock) != book.deck["lock"]
            or digest(folder / "paths.npz") != manifest["paths"] or book.deck["cohort"] != cohort):
        raise ValueError("Deck, baseline or model differs from the issued trial")
    with np.load(folder / "paths.npz", allow_pickle=False) as data:
        baselines = data["paths"]
    season = PLAN["test"]
    index, rules = fit(history(root / "dev", season))
    ids = [row["game_id"] for row in manifest["cases"]]
    if len(set(ids)) != len(book.cards) or baselines.shape != (len(book.cards), PLAN["paths"], 2):
        raise ValueError("Incomplete or duplicated private cases")
    # Check the private game keys and re-create the issued draws before opening outcomes.
    for row, card, paths in zip(manifest["cases"], book.cards, baselines, strict=True):
        state = row["state"]
        factors = {int(k): np.asarray(v) for k, v in row["factors"].items()}
        if (state["period"] != 3 or state["clock"] != 720 or state["start_type"] != "period_start"
                or state["offense_team_id"] != state[card["offense"] + "_team_id"]
                or any(state[k] != card[k] for k in ("home_score", "away_score"))
                or baseline_view(paths) != card["forecast"]):
            raise ValueError("Private game does not match the public card")
        replay = simulate(index, rules, row["game_id"], factors, row["seq"], state, state["home_team_id"], {})
        if not np.array_equal(replay, paths):
            raise ValueError("Baseline paths differ from the issued trial")
    return lock, manifest, baselines, index, rules


def evaluate(root, cohort, warehouse, output):
    book = DecisionBook(root / "blind" / cohort)
    saved = book.records(require_closed=True)
    if output.exists():
        raise FileExistsError(output)
    # No final-score query occurs until every decision in this cohort is sealed.
    lock, manifest, baselines, index, rules = verify_prompts(root, cohort, book)
    season = PLAN["test"]
    ids = [row["game_id"] for row in manifest["cases"]]
    where = (ds.field("season_id") == season) & ds.field("game_id").isin(ids)
    scores = read(warehouse / "dim_game", where, ["game_id", "home_final", "away_final"])
    scores = scores.set_index("game_id")
    if (not scores.index.is_unique or set(scores.index) != set(ids)
            or scores.home_final.eq(scores.away_final).any()):
        raise ValueError("Expected one final score per recorded game")
    base, adjusted, changed = [], [], []
    for row, paths, entry in zip(manifest["cases"], baselines, saved, strict=True):
        gid = row["game_id"]
        state = row["state"]
        decision = entry["decision"]
        home, away = int(scores.loc[gid, "home_final"]), int(scores.loc[gid, "away_final"])
        case = dict(game_id=gid, seq=row["seq"], checkpoint="q3_open", actual=[home - away, home + away])
        base.append(dict(case, paths=paths))
        active = decision["action"] == "adjust"
        changed.append(active)
        if active:
            factors = {int(k): np.asarray(v) for k, v in row["factors"].items()}
            team = state[decision["team"] + "_team_id"]
            weights = {k: v for k, v in decision["weights"].items() if v != 1}
            paths = simulate(index, rules, gid, factors, row["seq"], state, team, weights)
        adjusted.append(dict(case, paths=paths))
    result = four_arm_trial(base, adjusted, changed, lock["mapping"])
    result.update(source="recorded_decisions", cohort=cohort, deck=book.root, chain=fingerprint(saved[-1]))
    write_json(output, result)
    print(cohort, len(saved), "decisions", sum(changed), "adjustments")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--warehouse", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("build")
    create.add_argument("--events", type=Path, required=True)
    check = commands.add_parser("verify", help="Reproduce baseline paths without reading outcomes")
    check.add_argument("--cohort", choices=("pilot", "study"), required=True)
    grade = commands.add_parser("evaluate")
    grade.add_argument("--cohort", choices=("pilot", "study"), required=True)
    grade.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "verify":
        book = DecisionBook(args.root / "blind" / args.cohort)
        verify_prompts(args.root, args.cohort, book)
        print(args.cohort, len(book.cards), "prompts verified", book.root,
              len(book.records()), "recorded decisions")
    elif args.warehouse is None:
        parser.error("Provide --warehouse for build or evaluate")
    elif args.action == "build":
        build(args.root, args.warehouse, args.events)
    else:
        evaluate(args.root, args.cohort, args.warehouse, args.output)
