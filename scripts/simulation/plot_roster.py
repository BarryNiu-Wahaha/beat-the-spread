"""Plot the two marginal diagnostics using only the public v4 aggregate scores."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D


FEATURES = {
    "leader_on": "Recent shot leader on court",
    "late_pressure": "Late-game pressure",
    "quarter": "Quarter",
    "previous_duration": "Previous possession length",
    "clock_detail": "Finer clock in final 45s",
}
PANELS = [
    ("historical", "2011–12 historical test", "#155491", "o"),
    ("transfer", "Oct–Dec 2022 transfer check", "#ad4d16", "D"),
]


def plot(inputs, output):
    data = []
    for panel, label, color, marker in PANELS:
        scores = json.loads((inputs / f"{panel}-audit.json").read_text())
        if scores["panel"] != panel or set(scores["remove_one"]) != set(FEATURES):
            raise ValueError("Wrong evaluation panel or feature names")
        data.append((scores["remove_one"], label, color, marker))

    ink = "#152d40"
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.8), sharey=True)
    fig.subplots_adjust(left=.255, right=.97, bottom=.21, top=.69, wspace=.16)
    fig.text(.04, .92, "Which part of the next possession gets easier to predict?",
             color=ink, size=18, weight="bold")
    fig.text(.04, .86, "Change in Brier score × 10,000 when each feature is included. "
             "Values left of zero favor the feature.", color="#374e63", size=11.3)
    legend = [Line2D([], [], label=label, color=color, marker=marker, linewidth=2, markersize=6)
              for _, label, color, marker in data]
    fig.legend(handles=legend, loc="center left", bbox_to_anchor=(.032, .805),
               frameon=False, ncol=2, labelcolor=ink, fontsize=10.7)
    for ax, target, heading, ticks in zip(
            axes, ("points", "duration"), ("Points scored", "Seconds used"),
            ([-2, -1, 0, 1], [-15, -10, -5, 0]), strict=True):
        ax.set_title(heading, loc="left", pad=11, size=12, weight="bold", color=ink)
        for i in range(len(FEATURES)):
            if i % 2 == 0:
                ax.axhspan(i-.5, i+.5, color="#eff4f8", zorder=0)
        ax.set_yticks(range(len(FEATURES)), list(FEATURES.values()))
        ax.set_xticks(ticks)
        ax.set_ylim(len(FEATURES)-.5, -.5)
        ax.axvline(0, color="#677d8f", lw=1.1, ls="--", zorder=1)
        ax.tick_params(axis="both", length=0, pad=9, labelsize=10.5, colors=ink)
        ax.spines[:].set_visible(False)
        for offset, (effects, _, color, marker) in zip((-.14, .14), data, strict=True):
            for i, name in enumerate(FEATURES):
                mean, lo, hi = [v * 10000 for v in effects[name][target]]
                ax.plot([lo, hi], [i + offset] * 2, color=color, lw=2, solid_capstyle="round")
                ax.scatter(mean, i + offset, color=color, marker=marker, s=39, zorder=3,
                           edgecolor="white", linewidth=.65)
        ax.margins(x=.075)
    fig.text(.04, .085, "Lines show 95% intervals from 5,000 paired resamples of games. "
             "Each panel has its own scale.", color="#374e63", size=10.4)
    fig.text(.04, .04, "Exploratory breakdown of the locked model. All other features stay in place.",
             color="#374e63", size=10.4)
    fig.savefig(output, dpi=160, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    plot(**vars(parser.parse_args()))
