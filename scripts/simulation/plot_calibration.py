"""Draw interval coverage from the published test aggregates. No private data required."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D


def plot(source, output):
    result = json.loads(source.read_text(encoding="utf-8"))
    means = result["means"]
    ink, muted, raw, calibrated = "#11283F", "#526879", "#AB561A", "#006F78"
    levels = [(name, k) for name in ("margin", "total") for k in (50, 80, 90)]
    rows = [[100 * means[arm][f"{name}_coverage{k}"] for arm in ("A", "B")] for name, k in levels]
    improved = sum(abs(b - k) < abs(a - k) for (_, k), (a, b) in zip(levels, rows, strict=True))
    fig = plt.figure(figsize=(11.6, 6.1), facecolor="white")
    fig.text(.035, .932, f"Calibration brought {improved} of {len(rows)} intervals closer to target",
             fontsize=20, color=ink, weight="bold")
    fig.text(.035, .875, f"{result['games']:,} held-out games   /   {result['starts']:,} forecasts   /   "
             "November 2005 – March 2006", fontsize=11.5, color=muted)
    ax = fig.add_axes([.272, .215, .46, .53])
    ax.set_xlim(-10.7, 10.7)
    ax.set_ylim(-.6, 6.1)
    ax.set_yticks([])
    ax.set_xticks([-10, -5, 0, 5, 10], ["−10", "−5", "0", "+5", "+10"])
    ax.tick_params(axis="x", labelsize=10.5, length=0, pad=6, colors=muted)
    for spine in ax.spines.values():
        spine.set_visible(False)
    for x in (-10, -5, 0, 5, 10):
        ax.axvline(x, color="#526879" if x == 0 else "#DDE5EC", lw=1.1, zorder=0)
    for x, label, color, align in [(.035,"Forecast",ink,"left"),(.208,"Target",ink,"center"),
                                   (.502,"Observed coverage minus target",ink,"center"),
                                   (.812,"Raw",raw,"center"),(.917,"Calibrated",calibrated,"center")]:
        fig.text(x, .78, label, ha=align, fontsize=11.4, color=color, weight="bold")
    for i, ((name, k), (a, b)) in enumerate(zip(levels, rows, strict=True)):
        y = 5.5 - i - .5 * (i >= 3)
        loc = .215 + .53 * (y + .6) / 6.7
        if i in (0, 3):
            fig.text(.035, loc, "Home margin" if name == "margin" else "Final total",
                     va="center", color=ink, weight="bold", fontsize=11.5)
        fig.text(.208, loc, f"{k}%", va="center", ha="center", fontsize=12, color=ink)
        ax.plot([a-k, b-k], [y,y], color="#94A8B8", lw=2.4, zorder=1)
        for value, x, color, marker in ((a,.812,raw,"o"), (b,.917,calibrated,"D")):
            ax.scatter(value-k, y, marker=marker, s=79, color=color, edgecolor="white", linewidth=1, zorder=3)
            fig.text(x, loc, f"{value:.1f}%", va="center", ha="center", color=color,
                     fontsize=12.5, weight="bold" if marker == "D" else "regular")
    for y in (.755, .48):
        fig.add_artist(Line2D([.035,.962],[y,y], transform=fig.transFigure, color="#DAE2E9", lw=1))
    ax.set_xlabel("Difference in percentage points", fontsize=11, color=muted, labelpad=6)
    fig.text(.035, .046, "Zero means coverage matched the target. Negative values indicate that too few "
             "final scores fell inside the interval.", fontsize=10.8, color=muted)
    if output.exists():
        raise FileExistsError(output)
    fig.savefig(output, dpi=150, metadata={"Software": "NBA replay study"})
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("docs/report/calibration-v5/test.json"))
    parser.add_argument("--output", type=Path, required=True)
    plot(**vars(parser.parse_args()))
