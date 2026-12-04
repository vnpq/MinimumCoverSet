"""Expose bundled experiment cases and bounded single runs to the local UI."""

import json
import math
from pathlib import Path

from .benchmark import _load_manifest
from .benchmark_comparison import ALL, EXACT, _bounded_run
from .model import SetCoverInstance


_DATASETS = {
    "examples": ("examples.json", "Illustrative examples"),
    "small_exact": ("small_exact.json", "Synthetic · small"),
    "artificial": ("artificial.json", "Synthetic · scalable"),
    "orlibrary": ("benchmarks.json", "OR-Library · original files"),
}
_LABELS = {
    "greedy": "Greedy",
    "randomized_greedy": "Randomized Greedy",
    "brute_force": "Brute Force",
    "dynamic_programming": "Dynamic Programming",
    "branch_and_bound": "Branch & Bound",
    "binary_branch_and_bound": "Binary Branch & Bound",
}
_DP_STATE_LIMIT = 100_000
_DP_UNIVERSE_LIMIT = 4_096
_SUFFIX_ENTRY_LIMIT = 2_000_000
SOLVER_TIMEOUT_SECONDS = 3.0


def solver_options() -> list[dict]:
    return [{"id": name, "label": _LABELS[name], "exact": name in EXACT} for name in ALL]


def _case_label(specification: dict) -> str:
    name = specification["name"]
    generation = specification.get("generate")
    if generation is not None:
        return (f"{generation['num_elements']} elements · {generation['num_subsets']} sets · "
                f"p={generation['density']:g} · seed {generation['seed']}")
    if specification.get("family") == "illustrative":
        return name.replace("_", " ").capitalize()
    return name


def experiment_options(root: Path) -> list[dict]:
    """List cases from the bundled manifests without constructing their instances."""
    options = []
    for dataset, (filename, label) in _DATASETS.items():
        path = root / "experiments" / filename
        manifest = json.loads(path.read_text(encoding="utf-8"))
        cases = [{"id": spec["name"], "label": _case_label(spec)} for spec in manifest["instances"]]
        options.append({"id": dataset, "label": label, "cases": cases})
    return options


def experiment_instance(root: Path, dataset: str, case: str) -> tuple[SetCoverInstance, dict]:
    """Resolve client IDs only against known dataset manifests and case names."""
    if not isinstance(dataset, str) or dataset not in _DATASETS:
        raise ValueError("Choose a bundled experiment dataset.")
    if not isinstance(case, str) or not case:
        raise ValueError("Choose a case within the selected dataset.")
    filename, _ = _DATASETS[dataset]
    _, entries = _load_manifest(root / "experiments" / filename)
    match = next(((spec, instance, ref) for spec, instance, ref in entries if spec["name"] == case), None)
    if match is None:
        raise ValueError("Choose a case within the selected dataset.")
    spec, instance, reference = match
    n, m = len(instance.universe), len(instance.subsets)
    return instance, {
        "label": _case_label(spec),
        "mode": "experiment",
        "n": n,
        "m": m,
        "density": sum(map(len, instance.subsets.values())) / (n * m) if n and m else 0.0,
        "uncoverable": [],
        "radius": None,
        "unit": "",
        "targets": [],
        "candidates": [],
        "family": spec.get("family", ""),
        "reference": reference,
    }


def _resource_guard(instance: SetCoverInstance, algorithm: str) -> str:
    n = len(instance.universe)
    if algorithm == "dynamic_programming" and n > _DP_UNIVERSE_LIMIT:
        return f"The interactive DP limit is {_DP_UNIVERSE_LIMIT:,} universe elements."
    # Binary Branch & Bound materializes one coverage set per candidate suffix.
    if algorithm == "binary_branch_and_bound" and n * len(instance.subsets) > _SUFFIX_ENTRY_LIMIT:
        return "The interactive Binary Branch & Bound suffix sets may exceed the demo memory budget."
    return ""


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
        selected = elapsed = None
        if instance is None:
            status, detail = "infeasible", "Some targets are outside the coverage of all candidates."
        elif detail := _resource_guard(instance, algorithm):
            status = "resource_limit"
        else:
            status, elapsed, selected, detail, _ = _bounded_run(
                instance, algorithm, seed=0, restarts=30, max_dp_states=_DP_STATE_LIMIT, timeout=timeout,
            )
            if status == "timeout":
                detail = f"Stopped at the {timeout:g} s wall-clock limit."
            elif status == "error" and detail.startswith("RecursionError:"):
                status, detail = "resource_limit", "The search reached Python's recursion limit."

        results.append({
            "algorithm": algorithm,
            "label": _LABELS[algorithm],
            "status": status,
            "selected": [str(name) for name in selected] if selected is not None else [],
            "cardinality": len(selected) if selected is not None else None,
            "time_ms": elapsed,
            "detail": detail,
        })
    return results
