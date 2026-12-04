"""Run and compare bounded solver trials for the coverage planner."""

import math

from .benchmark_comparison import ALL, EXACT, _bounded_run
from .model import SetCoverInstance


_LABELS = {
    "greedy": "Greedy",
    "randomized_greedy": "Randomized Greedy",
    "brute_force": "Brute Force",
    "dynamic_programming": "Dynamic Programming",
    "branch_and_bound": "Branch & Bound",
    "binary_branch_and_bound": "Binary Branch & Bound",
}
_DP_STATE_LIMIT = 100_000
SOLVER_TIMEOUT_SECONDS = 3.0


def solver_options() -> list[dict]:
    return [{"id": name, "label": _LABELS[name], "exact": name in EXACT} for name in ALL]


def solve_for_web(
    instance: SetCoverInstance | None,
    algorithms: list[str] | tuple[str, ...],
    *,
    timeout: float = SOLVER_TIMEOUT_SECONDS,
) -> list[dict]:
    """Run one bounded trial per method, preserving method order and subset IDs."""
    if not isinstance(algorithms, (list, tuple)) or not algorithms or any(
        not isinstance(name, str) or name not in ALL for name in algorithms
    ) or len(algorithms) != len(set(algorithms)):
        raise ValueError("Choose one or more distinct supported algorithms.")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("The solver timeout must be a positive number of seconds.")

    results = []
    for algorithm in algorithms:
        selected = elapsed = covered = percentage = None
        if instance is None:
            status, detail = "infeasible", "Some targets are outside the coverage of all candidates."
        else:
            status, elapsed, selected, detail, _ = _bounded_run(
                instance, algorithm, seed=0, restarts=30, max_dp_states=_DP_STATE_LIMIT, timeout=timeout,
            )
            if status == "timeout":
                detail = f"Stopped at the {timeout:g} s wall-clock limit."
            elif status == "error" and detail.startswith("RecursionError:"):
                status, detail = "resource_limit", "The search reached Python's recursion limit."
            if selected is not None:
                targets = {target for name in selected for target in instance.subsets[name]}
                covered = len(targets & instance.universe)
                percentage = 100 * covered / len(instance.universe) if instance.universe else 100.0

        results.append({
            "algorithm": algorithm,
            "label": _LABELS[algorithm],
            "status": status,
            "selected": [str(name) for name in selected] if selected is not None else [],
            "cardinality": len(selected) if selected is not None else None,
            "time_ms": elapsed,
            "covered_targets": covered,
            "coverage_pct": percentage,
            "extra_sites": None,
            "detail": detail,
        })
    return results


def compare_solutions(results: list[dict]) -> dict:
    """Summarize valid covers and add each cover's difference from the smallest."""
    completed = [result for result in results if result["cardinality"] is not None]
    smallest = min((result["cardinality"] for result in completed), default=None)
    best = [result for result in completed if result["cardinality"] == smallest]
    fastest = min(completed, key=lambda result: result["time_ms"], default=None)
    baseline = None
    if best:
        baseline = "optimal" if any(result["status"] == "optimal" for result in best) else "best_found"
        for result in completed:
            result["extra_sites"] = result["cardinality"] - smallest
    return {
        "attempted": len(results), "completed": len(completed),
        "best_cardinality": smallest, "baseline_kind": baseline,
        "best_algorithms": [result["algorithm"] for result in best],
        "fastest_algorithm": fastest["algorithm"] if fastest else None,
        "fastest_time_ms": fastest["time_ms"] if fastest else None,
    }
