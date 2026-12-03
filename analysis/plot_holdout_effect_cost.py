"""Render the locked holdout's observed success, spend, and paired contrasts."""

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import PercentFormatter


METHOD_STYLE = {
    "targeted_review": ("Targeted review", "#0F766E", "D"),
    "extra_rerun": ("Extra reruns", "#2554A4", "o"),
    "random_review": ("Random review", "#B45309", "s"),
    "fixed": ("Fixed configuration", "#5E6474", "P"),
    "full_quality": ("Full-quality scoring", "#6B4896", "^"),
}


def plot_report(report, output, *, fixture=False):
    fig, (rates, paired) = plt.subplots(1, 2, figsize=(11, 5.5), width_ratios=(1, 1.16))
    try:
        fig.subplots_adjust(left=0.085, right=0.97, top=0.82, bottom=0.29, wspace=0.56)
        fig.suptitle("Holdout success and search cost", x=0.085, y=0.95, ha="left",
                     fontsize=19, fontweight="bold", color="#172335")
        headline = f"{report['holdout_tasks']} tasks  |  {report['valid_unique_evaluations']}/{report['planned_unique_evaluations']} unique evaluations scored"
        if fixture:
            headline = f"ILLUSTRATIVE DATA  |  {headline}"
        elif not report["complete_grid"]:
            headline = f"INCOMPLETE COVERAGE  |  {headline}"
        fig.text(0.085, 0.887, headline, fontsize=10, color="#48556A")

        rates.set(title="Observed success by spend", xlabel="Settled search cost (CNY, summed across bases)",
                  ylabel="Holdout success (bases weighted equally)", ylim=(0, 105))
        rates.yaxis.set_major_formatter(PercentFormatter())
        rates.grid(axis="y", alpha=0.2)
        methods = report["methods"]
        ordered = sorted(methods, key=lambda name: (list(METHOD_STYLE).index(name) if name in METHOD_STYLE else len(METHOD_STYLE), name))
        for method in ordered:
            row = methods[method]
            if row["success_rate"] is None:
                continue
            label, color, marker = METHOD_STYLE.get(method, (method.replace("_", " "), "#64748B", "x"))
            valid = sum(base["valid"] for base in row["by_base"].values())
            planned = sum(base["planned"] for base in row["by_base"].values())
            rates.scatter(row["search_cny_micros"] / 1_000_000, row["success_rate"] * 100,
                          s=68, c=color, marker=marker, label=f"{label} ({valid}/{planned})", zorder=3)
        if rates.collections:
            rates.legend(loc="upper left", bbox_to_anchor=(0, -0.2), ncols=2, fontsize=8, frameon=False)
        else:
            rates.text(0.5, 0.5, "No observed method-level rates", transform=rates.transAxes, ha="center")

        comparisons = report["comparisons"]
        for index, contrast in enumerate(comparisons):
            effect = contrast["difference_pp"]
            interval = contrast["paired_family_bootstrap_95_pp"]
            if contrast["incomplete_tasks"]:
                lo, hi = contrast["full_grid_missing_data_bounds_pp"]
                paired.hlines(index + 0.14, lo, hi, color="#7F8C9D", linestyles="dashed", linewidth=1.2)
            if interval is not None:
                paired.hlines(index, *interval, color="#0F766E", linewidth=1.8)
            if effect is not None:
                paired.scatter(effect, index, s=46, color="#0F766E", zorder=3)
            else:
                paired.text(0.98, index, "No complete pairs", transform=paired.get_yaxis_transform(),
                            ha="right", va="center", color="#48556A", fontsize=8)
        labels = [
            f"vs {METHOD_STYLE.get(row['control'], (row['control'],))[0].lower()}\n{row['paired_tasks']}/{report['holdout_tasks']} tasks, {row['paired_families']} families"
            for row in comparisons
        ]
        paired.set(title="Paired effects of targeted review", xlabel="Success rate difference (percentage points)")
        paired.set_yticks(range(len(labels)), labels)
        paired.set_ylim(len(labels) - 0.6, -0.5)
        paired.axvline(0, linewidth=0.8, color="#8091A4")
        paired.grid(axis="x", alpha=0.2)
        paired.legend(handles=[
            Line2D([0], [0], color="#0F766E", label="95% task-family bootstrap interval"),
            Line2D([0], [0], color="#7F8C9D", linestyle="--", label="Missing-data bounds when applicable"),
        ], loc="upper left", bbox_to_anchor=(0.0, -0.2), frameon=False, fontsize=8)
        for axis in (rates, paired):
            axis.spines[["top", "right"]].set_visible(False)
            axis.tick_params(labelsize=9)
            axis.title.set_fontweight("bold")
        fig.text(0.085, 0.055, "Search cost excludes holdout evaluation. Counts indicate scored / planned observations.",
                 fontsize=9, color="#48556A")

        file_format = output.suffix.removeprefix(".").lower()
        if file_format not in {"png", "svg", "pdf"}:
            raise ValueError("Specify a .png, .svg or .pdf output")
        with output.open("xb") as destination:
            fig.savefig(destination, format=file_format, dpi=180)
    finally:
        plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fixture", action="store_true", help="Mark synthetic input prominently")
    args = parser.parse_args()
    plot_report(json.loads(args.report.read_bytes()), args.output, fixture=args.fixture)
