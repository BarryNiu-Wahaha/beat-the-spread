"""Retrieve the three nearest historical state buckets within team and period."""

from collections import defaultdict
from heapq import nsmallest
from bisect import bisect_right
from random import Random
from math import sqrt

try:
    from scripts.simulation.emr_simulation_engine import CompactModel, _keys
except ModuleNotFoundError:
    from emr_simulation_engine import CompactModel, _keys


class KnnStateModel(CompactModel):
    def __init__(self, rows, k=3, standardize=False):
        super().__init__(rows)
        if k < 1:
            raise ValueError("K must be positive")
        self.k = k
        self.cells = defaultdict(list)
        self.neighbors = {}
        self.cache_rng = Random(0)
        moments = defaultdict(lambda: [0, 0, 0, 0, 0])
        for key in self.groups:
            if key[0] != "team":
                continue
            if self.baseline_ess[key] >= 30:
                self.cells[key[1:3]].append(key)
            if standardize:
                n = sum(row["sample_count"] for row in self.groups[key])
                stats = moments[key[1:3]]
                for i, x in enumerate((1,key[3],key[4],key[3]**2,key[4]**2)):
                    stats[i] += n*x
        self.scales = {}
        for group,(n,st,sm,qt,qm) in moments.items():
            self.scales[group] = tuple(sqrt(max(0,q/n-(s/n)**2)) or 1.0
                                       for s,q in ((st,qt),(sm,qm)))

    def candidates(self, team, period, clock, margin, start_type):
        query = _keys(team, period, clock, margin, start_type)[0]
        if query not in self.neighbors:
            cells = self.cells.get(query[1:3], [])
            if not cells:
                return super().candidates(team, period, clock, margin, start_type)
            ts, ms = self.scales.get(query[1:3], (1,1))
            def distance(key):
                # Subtracting two z-scores cancels their common training mean.
                return (((key[3] - query[3]) / ts) ** 2 + ((key[4] - query[4]) / ms) ** 2
                        + 4 * (key[5] != query[5]))
            nearest = nsmallest(self.k, cells, key=lambda key: (distance(key), key))
            self.neighbors[query] = [(key, 1 / (1 + distance(key))) for key in nearest]
        return ("knn", *query[1:]), self.neighbors[query]

    def draw(self, rng, key, pool, weights):
        if key[0] != "knn":
            return super().draw(rng, key, pool, weights)
        cache_key = key, tuple(sorted(weights.items()))
        if cache_key not in self.cache:
            cumulative = []
            total = squares = 0.0
            for cell, similarity in pool:
                cell_cache_key = cell, cache_key[1]
                if cell_cache_key not in self.cache:
                    # Populate the engine's empirical CDF without consuming a simulation draw.
                    super().draw(self.cache_rng, cell, self.groups[cell], weights)
                _, mass, ess = self.cache[cell_cache_key]
                weighted = similarity * mass
                total += weighted
                squares += weighted * weighted / ess
                cumulative.append(total)
            self.cache[cache_key] = cumulative, total, total * total / squares
        cumulative, total, ess = self.cache[cache_key]
        index = min(bisect_right(cumulative, rng.random() * total), len(pool) - 1)
        cell = pool[index][0]
        row, _ = super().draw(rng, cell, self.groups[cell], weights)
        return row, ess
