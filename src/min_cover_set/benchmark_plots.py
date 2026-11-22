"""Plot completion and solution quality from benchmark comparison runs.csv files."""

import argparse
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median, quantiles

from .benchmark_comparison import ALL


LABELS = {
    "greedy": "Greedy", "randomized_greedy": "Randomized Greedy",
    "brute_force": "Brute Force", "dynamic_programming": "DP",
    "branch_and_bound": "B&B (element)", "binary_branch_and_bound": "B&B (binary)",
}
COLORS = dict(zip(ALL, ("#0072b2", "#e69f00", "#d55e00", "#cc79a7", "#009e73", "#563d7c")))
COMPLETED = ("optimal", "feasible")


def _median_iqr(values):
    center = median(values)
    low, _, high = quantiles(values, n=4, method="inclusive") if len(values) > 1 else [center] * 3
    return center, center - low, high - center


def _completed_values(runs, field):
    return [float(r[field]) for r in runs
            if r.get("status", "feasible") in COMPLETED and r.get(field)]


def _projection_plot(plt, groups, output):
    families = sorted({rows[0]["family"] for rows in groups.values()})
    sizes = sorted({(int(r["n"]), int(r["m"])) for rows in groups.values() for r in rows})
    clustered = defaultdict(list)
    for (_, algorithm), runs in groups.items():
        row = runs[0]
        clustered[row["family"], (int(row["n"]), int(row["m"])), algorithm].append(runs)
    fig, axes = plt.subplots(len(families), 2, figsize=(11, 3.1 * len(families)), squeeze=False)
    for index, family in enumerate(families):
        for ax, field, label in zip(axes[index], ("time_ms", "optimality_gap_pct"),
                                    ("Median runtime (ms)", "Gap to exact optimum (%)")):
            for offset, algorithm in enumerate(ALL):
                for i, size in enumerate(sizes):
                    samples = [_completed_values(r, field) for r in clustered[family, size, algorithm]]
                    values = [median(v) for v in samples if v]
                    if values:
                        center, low, high = _median_iqr(values)
                        ax.errorbar(i + (offset - 2.5) * 0.09, center, yerr=[[low], [high]],
                                    color=COLORS[algorithm], fmt="o", capsize=3,
                                    label=LABELS[algorithm] if i == 0 else None)
            if field == "time_ms":
                ax.set_yscale("log")
            ax.set_title(f"{family}: {label}")
            ax.set_xticks(range(len(sizes)), [f"{n} x {m}" for n, m in sizes])
            ax.grid(axis="y", alpha=0.25)
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False)
    fig.suptitle("OR-Library projections: median and interquartile range across instances")
    fig.tight_layout(rect=(0, 0.08, 1, 0.97))
    _save(plt, fig, output / "projection_comparison.png")


def _status_plot(plt, groups, cases, output):
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

    status_colors = ("#d9dee1", "#167464", "#e9a23b", "#879bbd", "#b94d51", "#dcc561")
    statuses = {"timeout": 2, "resource_limit": 3, "error": 4}
    fig, ax = plt.subplots(figsize=(max(9, len(cases) * 0.85), 4.8))
    matrix = []
    for y, algo in enumerate(ALL):
        matrix.append([])
        for x, instance in enumerate(cases):
            rows = [r for r in groups[instance, algo] if r["status"] != "not_run"]
            success = sum(r["status"] in COMPLETED for r in rows)
            if not rows:
                code, label = 0, "-"
            elif success == len(rows):
                code, label = 1, f"{success}/{len(rows)}"
            elif success or len({r["status"] for r in rows}) > 1:
                code, label = 5, f"{success}/{len(rows)}"
            else:
                code, label = statuses[rows[0]["status"]], f"0/{len(rows)}"
            matrix[-1].append(code)
            ax.text(x, y, label, ha="center", va="center",
                    color="white" if code in (1, 4) else "#20252b")
    ax.imshow(matrix, cmap=ListedColormap(status_colors), vmin=0, vmax=5, aspect="auto")
    ax.set_xticks(range(len(cases)), cases, rotation=45, ha="right")
    ax.set_yticks(range(len(ALL)), [LABELS[a] for a in ALL])
    ax.set_title("Original OR-Library instances: completed trials / attempted trials")
    legend = ("Not run", "Completed", "Timeout", "Resource limit", "Error", "Mixed")
    ax.legend(handles=[Patch(color=c, label=t) for c, t in zip(status_colors, legend)],
              loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=3, frameon=False)
    fig.tight_layout()
    _save(plt, fig, output / "full_completion.png")


def _gap_plot(plt, groups, output):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), sharex=True)
    for ax, field, title in zip(axes, ("optimality_gap_pct", "gap_to_best_known_pct"),
                                ("Published optimum", "Historical best-known bound")):
        for (_, algorithm), rows in groups.items():
            times = _completed_values(rows, "time_ms")
            gaps = _completed_values(rows, field)
            if times and gaps:
                ax.scatter(median(times), median(gaps), color=COLORS[algorithm], alpha=0.76, s=34)
        ax.axhline(0, color="#555555", linestyle=":", linewidth=1)
        ax.set(xscale="log", xlabel="Median completed runtime (ms)", ylabel="Gap (%)", title=title)
    from matplotlib.lines import Line2D
    visible = {a for (_, a), rows in groups.items()
               if _completed_values(rows, "optimality_gap_pct") or _completed_values(rows, "gap_to_best_known_pct")}
    fig.legend(handles=[Line2D([], [], marker="o", linestyle="none", color=COLORS[a], label=LABELS[a])
                        for a in ALL if a in visible],
               loc="lower center", ncol=3, frameon=False)
    fig.suptitle("Original OR-Library instances: time vs. quality (one point per case and method)")
    fig.tight_layout(rect=(0, 0.13, 1, 0.93))
    _save(plt, fig, output / "full_tradeoff.png")


def _save(plt, fig, path):
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_comparison(runs_path, output):
    with Path(runs_path).open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows or any(row.get("algorithm") not in ALL for row in rows):
        raise ValueError("expected nonempty comparison runs.csv")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    groups = defaultdict(list)
    for row in rows:
        groups[row["instance"], row["algorithm"]].append(row)
    cases = list(dict.fromkeys(r["instance"] for r in rows))
    if "status" in rows[0]:
        _status_plot(plt, groups, cases, output)
        if any(row.get("optimality_gap_pct") or row.get("gap_to_best_known_pct") for row in rows):
            _gap_plot(plt, groups, output)
    else:
        _projection_plot(plt, groups, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, help="comparison runs.csv")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        plot_comparison(args.runs, args.output)
    except ImportError:
        parser.error('plotting requires matplotlib: install with python -m pip install -e ".[notebook]"')
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
