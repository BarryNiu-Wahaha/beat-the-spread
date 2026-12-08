"""Choose one KNN trader multiplier on validation games before scoring the holdout."""

from statistics import mean


def select_weight(protocol, reports):
    if set(reports) != set(protocol["weights"]):
        raise ValueError("Every prespecified validation candidate is required")
    validation = set(protocol["validation_games"])
    if protocol["test_game"]["game_id"] in validation:
        raise ValueError("Holdout overlaps validation")
    scores = {}
    for weight, report in reports.items():
        if set(report["games"]) != validation:
            raise ValueError("Validation reports must cover only the prespecified games")
        side = "baseline" if weight == 1 else "scenario"
        rows = [r for r in report["predictions"] if r["side"] == side]
        keys = {(r["game_id"],r["repeat"]) for r in rows}
        expected = {(gid,repeat) for gid in validation for repeat in range(20)}
        if keys != expected or len(keys) != len(rows):
            raise ValueError("Incomplete validation scores")
        scores[weight] = {m:mean(r[m] for r in rows)
                          for m in ("total_absolute_error","margin_absolute_error","brier")}
    best = min(scores, key=lambda w:(scores[w]["total_absolute_error"],w))
    return best, scores
