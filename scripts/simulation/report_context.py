"""Verify a completed holdout panel and render aggregate report assets (no refit)."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_artifact import LOCK
from scripts.simulation.evaluate_context import summarize

NAMES = {"conditional": "Conditional", "standardized_knn_3": "Standardized KNN",
         "context_knn_v2": "Context KNN"}
COLORS = ["#5e7086", "#2861b5", "#087661"]


def verify_lock_bytes(contents, recorded_hash):
    """Allow Git's LF/CRLF conversion while preserving the original run's byte hash."""
    lf = contents.replace(b"\r\n", b"\n")
    if all(sha256(version).hexdigest() != recorded_hash
           for version in (contents, lf, lf.replace(b"\n", b"\r\n"))):
        raise ValueError("Evaluation lock does not match the recorded run")


def verified_panel(directory):
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    verify_lock_bytes(LOCK.read_bytes(), summary["lock_sha256"])
    panel = pd.read_csv(directory / "forecasts.csv", dtype={"game_id": str})
    if (panel.game_id.nunique() != summary["holdout"]["games"]
            or len(panel) != summary["forecasts"]
            or not panel.game_date.ge(lock["test_start"]).all()
            or not panel.game_date.lt("2023-04-10").all()
            or set(panel.game_id) & set(lock["validation_game_ids"])):
        raise ValueError("Unexpected holdout membership")
    if set(panel.engine) != set(NAMES) or set(panel.period) != {1, 2, 3, 4}:
        raise ValueError("Unexpected engine or checkpoint")
    if (panel.groupby("game_id")[["margin_actual", "total_actual", "home_win"]]
            .nunique().gt(1).any().any()):
        raise ValueError("Final labels disagree within a game")
    for label in ("margin", "total"):
        diff = panel[label + "_mean"] - panel[label + "_actual"]
        np.testing.assert_allclose(diff.abs(), panel[label + "_mae"], atol=1e-10)
    np.testing.assert_allclose((panel.win_prob - panel.home_win) ** 2, panel.brier, atol=1e-10)
    np.testing.assert_allclose((panel.margin_crps + panel.total_crps) / 2, panel.joint_crps)
    recheck = summarize(panel, lock["evaluation"])
    for key, value in recheck.items():
        if summary[key] != value:
            raise ValueError(f"Recomputed {key} does not match output")
    return panel, summary


def chart(panel, destination):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    fig, axes = plt.subplots(1, 2, figsize=(12, 5.6))
    fig.subplots_adjust(left=.075, right=.967, bottom=.2, top=.73, wspace=.33)
    ink = "#182b42"
    fig.text(.06, .92, "Forecast quality by game state", fontsize=20, weight="bold", color=ink)
    subtitle = f"{panel.game_id.nunique()} held-out games   /   Four regulation quarter starts   /   {panel.paths.iloc[0]} paths per forecast"
    fig.text(.06, .85, subtitle, color="#526477", fontsize=11)
    for ax in axes:
        ax.spines[:].set_visible(False)
        ax.grid(axis="y", color="#d8e0e8", linewidth=.8)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=7, colors=ink)
    scores, calibration = axes
    scores.set_title("Margin and total CRPS · lower is better", loc="left", color=ink, pad=14)
    scores.set_xticks(range(1, 5), ["Q1", "Q2", "Q3", "Q4"])
    scores.set_ylabel("Mean distribution error (points)", color=ink)
    calibration.set_title("Home win probability", loc="left", color=ink, pad=14)
    calibration.plot([0, 1], [0, 1], "--", color="#8a98aa", linewidth=1.3)
    calibration.set(xlim=(0, 1), ylim=(0, 1))
    calibration.xaxis.set_major_formatter(PercentFormatter(1))
    calibration.yaxis.set_major_formatter(PercentFormatter(1))
    calibration.set_xlabel("Mean forecast in each probability band", color=ink, labelpad=8)
    calibration.set_ylabel("Observed win rate", color=ink)
    for (engine, label), color, marker in zip(NAMES.items(), COLORS, ["s", "^", "o"]):
        frame = panel.loc[panel.engine.eq(engine)]
        series = frame.groupby("period").joint_crps.mean()
        scores.plot(series.index, series.values, marker=marker, lw=2.1, color=color, label=label)
        bands = pd.cut(frame.win_prob, [0, .2, .4, .6, .8, 1], include_lowest=True)
        rates = frame.groupby(bands, observed=True)[["win_prob", "home_win"]].mean()
        calibration.plot(rates.win_prob, rates.home_win, marker=marker, lw=2.1, color=color)
    fig.legend(loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(.5, .015))
    fig.savefig(destination, dpi=130, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    panel, summary = verified_panel(args.run)
    args.output.mkdir(exist_ok=True, parents=True)
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    cols = ["joint_crps", "margin_mae", "total_mae", "brier", "log_loss",
            "margin_coverage80", "total_coverage80"]
    by_quarter = panel.groupby(["engine", "period"])[cols].mean()
    by_quarter.to_csv(args.output / "by-quarter.csv", float_format="%.6f")
    chart(panel, args.output / "holdout.png")
    print(by_quarter.to_string())
    for control, delta in summary["paired_delta_and_95pct"].items():
        print(control, {key: delta[key] for key in ("joint_crps", "brier", "next_brier")})


if __name__ == "__main__":
    main()
