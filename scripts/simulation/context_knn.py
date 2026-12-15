"""Match possession starts, then weight joint outcomes using pre-cutoff profiles.

Implements candidates/draw for the existing Monte Carlo run_paths loop. Bind a
separate ContextModel per matchup. The shared index caches neighbor lookups.
"""
from bisect import bisect_right
from itertools import combinations
from math import isfinite

import numpy as np

from scripts.simulation.emr_simulation_engine import FEATURES, _margin_bin

CLOCK_EDGES = (5, 10, 17, 25, 46, 91, 181, 361, 541)
DURATION_EDGES = (7, 13, 19, 25)
PROFILE_COLUMNS = {"venue": "is_home_offense", "offense": "offense_team_id",
                   "defense": "defense_team_id"}
PROFILE_SETS = [group for n in range(4) for group in combinations(PROFILE_COLUMNS, n)]
BINS = 25  # 0, 1, 2, 3, 4+ points crossed with five elapsed-clock bins


def outcome_codes(points, duration):
    return 5 * np.minimum(points, 4) + np.searchsorted(DURATION_EDGES, duration, side="right")


def cell_key(period, clock, margin, start):
    phase = 0 if period < 4 else 1 if period == 4 else 2
    return phase, bisect_right(CLOCK_EDGES, clock), _margin_bin(margin), start


def profiles(data, codes, mass):
    """Shrink sparse outcome frequencies toward the recency-weighted league mix."""
    league = np.bincount(codes, weights=mass, minlength=BINS)
    league = league / league.sum()
    result = {}
    for feature, column in PROFILE_COLUMNS.items():
        for value, ids in data.groupby(column).indices.items():
            counts = np.bincount(codes[ids], weights=mass[ids], minlength=BINS)
            smoothed = (counts + 2000 * league) / (counts.sum() + 2000)
            result[feature, value] = np.divide(smoothed, league, out=np.ones(BINS), where=league > 0)
    return result


class ContextIndex:
    def __init__(self, training, *, saved=None):
        from scripts.simulation.context_data import OUTCOMES

        self.mass = training.mass.to_numpy(dtype=float)
        if not len(training) or not np.all(np.isfinite(self.mass) & (self.mass > 0)):
            raise ValueError("Training mass must be positive")
        self.duration = training.duration_seconds.to_numpy()
        self.codes = outcome_codes(training.offense_points.to_numpy(), self.duration)
        self.outcomes = training[OUTCOMES].to_dict("records")
        self.tags = {name: training[col].to_numpy() > 0 for name, col in FEATURES.items()}
        if saved is None:
            self.profiles = profiles(training, self.codes, self.mass)
            keys = (cell_key(*args) for args in zip(training.period_no, training.start_seconds_remaining,
                                                   training.start_margin_offense, training.start_type))
        else:
            labels, self.profiles = saved
            keys = (labels[i] for i in training.cell)
        cells = {}
        for i, key in enumerate(keys):
            cells.setdefault(key, []).append(i)
        self.cells = {}
        self.support = {}
        for key, positions in cells.items():
            ids = np.asarray(positions)
            w = self.mass[ids]
            ess = w.sum() ** 2 / np.square(w).sum()
            if ess >= 30:
                self.cells[key] = ids
                self.support[key] = ess
        if not self.cells:
            raise ValueError("No context cell meets the baseline support threshold")
        self.neighbors = {}
        self.histograms = {}
        self.max_duration = int(self.duration.max())

    def nearest(self, query, k):
        if (query, k) not in self.neighbors:
            phase, time, margin, start = query
            def distance(cell):
                # Match what is known at the start. A made FT is a previous event.
                return (4 * (cell[0] != phase) + (cell[1] - time) ** 2
                        + .5 * (cell[2] - margin) ** 2 + 9 * (cell[3] != start))

            ranked = sorted(self.cells, key=lambda c: (distance(c), c))[:k]
            # Saturate support so a large, distant group cannot swamp an exact match.
            self.neighbors[query, k] = [
                (cell, self.support[cell] / (self.support[cell] + 100) / (1 + distance(cell)) ** 2)
                for cell in ranked]
        return self.neighbors[query, k]

    def ratios(self, names, team, opponent, home):
        values = {"venue": home, "offense": team, "defense": opponent}
        factors = np.ones(BINS)
        for name in names:
            factors *= self.profiles.get((name, values[name]), 1.0)
        return factors

    def histogram(self, cell, clock):
        """Analytic probabilities including the path engine's period-end censoring."""
        clock = min(clock, self.max_duration)
        if (cell, clock) not in self.histograms:
            ids = self.cells[cell]
            w = self.mass[ids]
            codes = self.codes[ids]
            over = self.duration[ids] > clock
            # Retain original bin for the context multiplier even on censored draws.
            hist = np.bincount(codes, weights=w, minlength=BINS) / w.sum()
            lost = np.bincount(codes[over], weights=w[over], minlength=BINS) / w.sum()
            self.histograms[cell, clock] = hist, lost
        return self.histograms[cell, clock]

    def probabilities(self, query, clock, k, ratios):
        """One or many sets of profile weights, scored without Monte Carlo noise."""
        hist = np.zeros(BINS)
        lost = np.zeros(BINS)
        for cell, similarity in self.nearest(query, k):
            full, censored = self.histogram(cell, clock)
            hist += similarity * full
            lost += similarity * censored
        mass = ratios * (hist - lost)
        mass[..., bisect_right(DURATION_EDGES, clock)] += (ratios * lost).sum(axis=-1)
        return mass / mass.sum(axis=-1, keepdims=True)


class ContextModel:
    """A matchup-specific sampler. Each cell keeps its original paired outcomes."""
    def __init__(self, index, home, away, features=(), k=3):
        if k < 1 or home == away or set(features) - PROFILE_COLUMNS.keys():
            raise ValueError("Invalid matchup, features or k")
        self.index, self.k = index, k
        self.ratios = {home: index.ratios(features, home, away, True),
                       away: index.ratios(features, away, home, False)}
        self.queries = {}
        self.cell_cache = {}
        self.cache = {}

    def candidates(self, team, period, clock, margin, start_type):
        key = ("context", team, cell_key(period, clock, margin, start_type))
        if key not in self.queries:
            self.queries[key] = self.index.nearest(key[2], self.k)
        return key, self.queries[key]

    def describe_start(self, state):
        """Describe only the observed query. Later states depend on individual draws."""
        team = state["offense_team_id"]
        margin = state["home_score"] - state["away_score"]
        if team != state["home_team_id"]:
            margin = -margin
        _, cells = self.candidates(team, state["period"], state["clock"], margin, state["start_type"])
        return dict(start_type=state["start_type"], groups=len(cells),
                    closest_type=cells[0][0][-1],
                    matching_groups=sum(cell[-1] == state["start_type"] for cell, _ in cells),
                    historical_rows=sum(len(self.index.cells[cell]) for cell, _ in cells))

    def _weighted_cell(self, cell, team, settings):
        cache_key = cell, team, settings
        if cache_key not in self.cell_cache:
            data = self.index
            ids = data.cells[cell]
            base = data.mass[ids]
            mass = base * self.ratios[team][data.codes[ids]]
            for name, factor in settings:
                if name == "pace":
                    mass *= factor ** np.clip((12. - data.duration[ids]) / 12., -3, 3)
                else:
                    mass[data.tags[name][ids]] *= factor
            mass /= base.sum()
            self.cell_cache[cache_key] = (ids, mass.cumsum(), np.square(mass).sum())
        return self.cell_cache[cache_key]

    def draw(self, rng, key, pool, weights):
        settings = tuple(sorted(weights.items()))
        cache_key = key, settings
        if cache_key not in self.cache:
            cumulative, groups = [], []
            total = squares = 0.
            for cell, similarity in pool:
                ids, cdf, sq = self._weighted_cell(cell, key[1], settings)
                if cdf[-1] == 0:
                    continue
                total += similarity * cdf[-1]
                squares += similarity ** 2 * sq
                cumulative.append(total)
                groups.append((ids, cdf))
            if not isfinite(total) or total <= 0 or squares <= 0:
                raise ValueError("No positive historical mass after adjustment")
            self.cache[cache_key] = cumulative, groups, total ** 2 / squares
        cumulative, groups, ess = self.cache[cache_key]
        ids, cdf = groups[bisect_right(cumulative, rng.random() * cumulative[-1])]
        i = bisect_right(cdf, rng.random() * cdf[-1])
        return self.index.outcomes[ids[i]], ess
