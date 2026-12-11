"""Compare exact and heuristic solvers with per-trial limits or exact projections."""

import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import multiprocessing
import os
from pathlib import Path
import random
from statistics import median
import time

from .benchmark import (
    _csv, _environment, _fingerprint, _gap, _load_manifest, _reference, _run_loaded_experiments,
    _write_generated_inputs,
)
from .dynamic_programming import StateLimitExceeded, dynamic_programming_cover
from .min_cover_set import MinimumCoverSet
from .model import SetCoverInstance
from .validation import validate_cover


EXACT = ("brute_force", "dynamic_programming", "branch_and_bound", "binary_branch_and_bound")
DEFAULT_FULL = ("greedy", "randomized_greedy", "branch_and_bound", "binary_branch_and_bound")
ALL = ("greedy", "randomized_greedy", *EXACT)
PROFILES = ((8, 12), (12, 16), (16, 20))
PROJECTION_SEEDS = (11, 22, 33)
MEMORY_SAMPLE_INTERVAL = 0.02


def _new_output(path):
    path = Path(path)
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ValueError(f"choose a new or empty output directory: {path}")
    path.mkdir(parents=True, exist_ok=True)
    return path


def project_instance(instance, n, m, seed):
    """Sample columns, then sample rows from their union, retaining source IDs."""
    if not (1 <= n <= min(16, len(instance.universe))
            and 1 <= m <= min(20, len(instance.subsets))):
        raise ValueError("projection must fit both the source dimensions and exact solver limits")
    rng = random.Random(seed)
    names = tuple(instance.subsets)
    for attempt in range(1, 1001):
        chosen = set(rng.sample(names, m))
        columns = [name for name in names if name in chosen]
        covered = set().union(*(instance.subsets[name] for name in columns))
        if len(covered) >= n:
            rows = set(rng.sample(sorted(covered), n))
            subsets = {name: instance.subsets[name] & rows for name in columns}
            return SetCoverInstance.from_collections(rows, subsets), attempt
    raise ValueError(f"could not sample {n} covered rows with {m} columns in 1000 attempts")


def _source_entries(manifest):
    manifest = Path(manifest)
    _, entries = _load_manifest(manifest)
    for spec, _, _ in entries:
        if "path" not in spec or spec.get("format", "orlib") not in ("auto", "orlib"):
            raise ValueError("comparison requires original unit-cost OR-Library files")
        if spec.get("format", "auto") == "auto" and Path(spec["path"]).suffix.lower() == ".json":
            raise ValueError("comparison requires original unit-cost OR-Library files")
    return entries


def _projection_cases(manifest, profiles, seeds):
    manifest = Path(manifest)
    entries = _source_entries(manifest)
    profiles, seeds = tuple(profiles), tuple(seeds)
    if not profiles or len(set(profiles)) != len(profiles):
        raise ValueError("provide nonempty, distinct size profiles")
    _validate_seeds(seeds)
    derived = []
    for spec, instance, _ in entries:
        source_path = manifest.parent / spec["path"]
        source_sha256 = hashlib.sha256(source_path.read_bytes()).hexdigest()
        for n, m in profiles:
            for seed in seeds:
                label = f"n{n}_m{m}_s{seed}"
                name = f"{spec['name']}-{label}"
                child, attempts = project_instance(instance, n, m, seed)
                specification = {
                    "name": name, "family": spec.get("family", ""),
                    "projection": {
                        "source_instance": spec["name"], "source_filename": source_path.name,
                        "source_sha256": source_sha256, "source_n": len(instance.universe),
                        "source_m": len(instance.subsets), "seed": seed, "draws": attempts,
                        "source_rows_1_based": sorted(row + 1 for row in child.universe),
                        "source_columns": list(child.subsets),
                    },
                }
                derived.append((specification, child, _reference(None)))
    return {
        "description": "Feasible OR-Library projections; not original benchmark instances.",
        "sampling": "Rejection-sample columns with enough covered rows, then sample from their union.",
        "source_manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "instances": [spec for spec, _, _ in derived],
    }, derived


def run_projections(manifest, output, *, profiles=PROFILES, projection_seeds=PROJECTION_SEEDS,
                    seeds=tuple(range(20)), repeats=3, restarts=30, data_output=None):
    """Compare all six algorithms on small subproblems from original files."""
    payload, entries = _projection_cases(manifest, profiles, projection_seeds)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return _run_loaded_experiments(payload, entries, digest, output, exact=True,
                                   seeds=seeds, repeats=repeats, restarts=restarts,
                                   data_output=data_output)


def _write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _validate_seeds(seeds):
    if not seeds or any(type(seed) is not int or seed < 0 for seed in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("provide nonempty, distinct, nonnegative seeds")


def _worker(connection, instance, algorithm, seed, restarts, max_dp_states):
    with connection:
        try:
            solver = MinimumCoverSet(instance)
            start = time.perf_counter_ns()
            if algorithm == "randomized_greedy":
                selected = solver.randomized_greedy(seed=seed, restarts=restarts)
            elif algorithm == "dynamic_programming":
                selected = dynamic_programming_cover(instance, max_states=max_dp_states)
            else:
                selected = getattr(solver, algorithm)()
            elapsed = (time.perf_counter_ns() - start) / 1_000_000
            validate_cover(instance, selected)
            status = "optimal" if algorithm in EXACT else "feasible"
            connection.send((status, elapsed, selected, ""))
        except (StateLimitExceeded, MemoryError) as exc:
            connection.send(("resource_limit", None, None, str(exc) or type(exc).__name__))
        except Exception as exc:
            connection.send(("error", None, None, f"{type(exc).__name__}: {exc}"))


def _wait_for_worker(receive, pid, deadline, max_rss_mib):
    if max_rss_mib is None:
        return receive.poll(max(0, deadline - time.monotonic())), False

    import psutil

    limit_bytes = max_rss_mib * 1024**2
    try:
        process = psutil.Process(pid)
        while (remaining := deadline - time.monotonic()) > 0:
            if process.memory_info().rss > limit_bytes:
                return False, True
            if receive.poll(min(remaining, MEMORY_SAMPLE_INTERVAL)):
                return True, False
    except psutil.NoSuchProcess:
        return receive.poll(max(0, deadline - time.monotonic())), False
    return False, False


def _bounded_run(instance, algorithm, *, seed, restarts, max_dp_states, timeout,
                 max_rss_mib=None):
    ctx = multiprocessing.get_context("spawn")
    receive, send = ctx.Pipe(duplex=False)
    worker = ctx.Process(target=_worker,
                         args=(send, instance, algorithm, seed, restarts, max_dp_states))
    started = time.monotonic()
    try:
        worker.start()
        send.close()
        ready, memory_limit = _wait_for_worker(receive, worker.pid, started + timeout, max_rss_mib)
        if memory_limit:
            result = ("resource_limit", None, None, f"worker RSS exceeded {max_rss_mib} MiB")
        elif not ready:
            result = ("timeout", None, None, "")
        else:
            try:
                result = receive.recv()
            except EOFError:
                result = ("error", None, None, "worker exited without a result")
        wall_ms = (time.monotonic() - started) * 1000
        if wall_ms > timeout * 1000:
            result = ("timeout", None, None, "")
        return (*result, wall_ms)
    finally:
        receive.close()
        send.close()
        if worker.pid is not None:
            worker.join(0)
            if worker.is_alive():
                worker.kill()
                worker.join()
            worker.close()


def _full_summary(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["family"], row["algorithm"]].append(row)
    summary = []
    for (family, algorithm), runs in sorted(groups.items()):
        attempted = [r for r in runs if r["status"] != "not_run"]
        complete = [r for r in attempted if r["status"] in ("optimal", "feasible")]
        solved_cases = {r["instance"] for r in complete}
        attempted_cases = {r["instance"] for r in attempted}
        summary.append({
            "family": family, "algorithm": algorithm,
            "cases_attempted": len(attempted_cases), "cases_completed": len(solved_cases),
            "runs_attempted": len(attempted), "runs_completed": len(complete),
            **{status: sum(r["status"] == status for r in runs)
               for status in ("optimal", "feasible", "timeout", "resource_limit", "error", "not_run")},
            "time_ms_median_completed": median(r["time_ms"] for r in complete) if complete else None,
        })
    return summary


def _paired_vs_greedy(rows):
    completed = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row["status"] in ("optimal", "feasible"):
            completed[row["instance"]][row["algorithm"]].append(row)
    for instance, groups in completed.items():
        baseline = groups.get("greedy")
        if not baseline:
            continue
        greedy_time = median(r["time_ms"] for r in baseline)
        greedy_size = median(r["cardinality"] for r in baseline)
        for algorithm in ALL[1:]:
            runs = groups.get(algorithm)
            if not runs:
                continue
            method_time = median(r["time_ms"] for r in runs)
            method_size = median(r["cardinality"] for r in runs)
            yield {
                "instance": instance, "family": baseline[0]["family"], "algorithm": algorithm,
                "greedy_completed_runs": len(baseline), "method_completed_runs": len(runs),
                "greedy_time_ms_median": greedy_time, "method_time_ms_median": method_time,
                "runtime_ratio_to_greedy": method_time / greedy_time if greedy_time else None,
                "greedy_cardinality_median": greedy_size, "method_cardinality_median": method_size,
                "subsets_saved_vs_greedy": greedy_size - method_size,
            }


def run_full(manifest, output, *, algorithms=DEFAULT_FULL, timeout=30, repeats=1,
             seeds=(0, 1, 2), restarts=30, max_dp_states=100_000, max_rss_mib=None):
    """Run each original-file trial in an isolated child; never run a hidden oracle."""
    manifest = Path(manifest)
    return _run_bounded(
        manifest, output, _source_entries(manifest), algorithms=algorithms,
        timeout=timeout, repeats=repeats, seeds=seeds, restarts=restarts,
        max_dp_states=max_dp_states, max_rss_mib=max_rss_mib,
    )


def run_bounded(manifest, output, *, algorithms=DEFAULT_FULL, timeout=30, repeats=1,
                seeds=(0, 1, 2), restarts=30, max_dp_states=100_000, data_output=None):
    """Apply the same per-trial limits to any supported experiment manifest."""
    manifest = Path(manifest)
    _, entries = _load_manifest(manifest)
    return _run_bounded(
        manifest, output, entries, algorithms=algorithms, timeout=timeout,
        repeats=repeats, seeds=seeds, restarts=restarts, max_dp_states=max_dp_states,
        data_output=data_output,
    )


def _run_bounded(manifest, output, entries, *, algorithms, timeout, repeats, seeds,
                 restarts, max_dp_states, data_output=None, max_rss_mib=None):
    algorithms, seeds = tuple(algorithms), tuple(seeds)
    if not algorithms or len(set(algorithms)) != len(algorithms) or set(algorithms) - set(ALL):
        raise ValueError("choose distinct supported algorithms")
    _validate_seeds(seeds)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    for label, value, minimum in (("repeats", repeats, 1), ("restarts", restarts, 0),
                                   ("max_dp_states", max_dp_states, 1)):
        if type(value) is not int or value < minimum:
            raise ValueError(f"{label} must be an integer >= {minimum}")
    if max_rss_mib is not None:
        if type(max_rss_mib) is not int or max_rss_mib < 1:
            raise ValueError("max_rss_mib must be a positive integer")
        from importlib.util import find_spec

        if find_spec("psutil") is None:
            raise ValueError('install the memory monitor with pip install -e ".[benchmark]"')
    output = _new_output(output)
    inputs = _write_generated_inputs(data_output, entries)
    environment = {
        **_environment(), "started_utc": datetime.now(timezone.utc).isoformat(),
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "manifest": json.loads(manifest.read_text(encoding="utf-8")),
        "configuration": {"algorithms": algorithms, "timeout_s": timeout, "repeats": repeats,
                          "seeds": seeds, "restarts": restarts, "rcl_size": 3,
                          "max_dp_states": max_dp_states, "schedule_seed": 0},
        "timing": "Serial spawned workers. Deadline and wall_ms include worker startup and "
                  "validation; time_ms measures only a completed solver call. No warmups.",
    }
    if max_rss_mib is not None:
        environment["configuration"].update(
            max_worker_rss_mib=max_rss_mib, memory_sample_interval_s=MEMORY_SAMPLE_INTERVAL,
        )
    if inputs is not None:
        environment["generated_inputs"] = os.path.relpath(inputs, output)
    _write_json(output / "environment.json", environment)
    rows = []
    with (output / "runs.csv").open("w", encoding="utf-8", newline="") as raw, (
        output / "solutions.jsonl"
    ).open("w", encoding="utf-8") as solutions:
        writer = None
        schedule = random.Random(0)
        for spec, instance, reference in entries:
            n, m = len(instance.universe), len(instance.subsets)
            identity = {
                "instance": spec["name"], "family": spec.get("family", ""), "n": n, "m": m,
                "density": sum(map(len, instance.subsets.values())) / (n * m) if n * m else 0,
                "instance_sha256": _fingerprint(instance), "reference_kind": reference["kind"],
                "reference_value": reference["value"], "reference_source": reference["source"],
            }
            jobs = [(a, i, seed) for a in algorithms for i, seed in enumerate(
                seeds if a == "randomized_greedy" else (None,) * repeats)]
            schedule.shuffle(jobs)
            jobs.extend((a, None, None) for a in ALL if a not in algorithms)
            for algorithm, index, seed in jobs:
                if index is None:
                    status, elapsed, selected, detail, wall = "not_run", None, None, "", None
                else:
                    status, elapsed, selected, detail, wall = _bounded_run(
                        instance, algorithm, seed=seed, restarts=restarts,
                        max_dp_states=max_dp_states, timeout=timeout, max_rss_mib=max_rss_mib)
                cardinality = len(selected) if selected is not None else None
                if cardinality is not None and reference["kind"] == "optimal" and (
                    cardinality < reference["value"]
                    or (status == "optimal" and cardinality != reference["value"])
                ):
                    status, detail = "error", "result contradicts the published optimum"
                    elapsed = selected = cardinality = None
                gap = _gap(cardinality, reference) if cardinality is not None else None
                row = {
                    **identity, "algorithm": algorithm, "run": index, "solver_seed": seed,
                    "status": status, "detail": detail, "timeout_s": timeout, "wall_ms": wall,
                    "time_ms": elapsed, "cardinality": cardinality,
                    "optimality_gap_pct": gap if reference["kind"] == "optimal" else None,
                    "gap_to_best_known_pct": gap if reference["kind"] == "best_known" else None,
                }
                if writer is None:
                    writer = csv.DictWriter(raw, fieldnames=list(row))
                    writer.writeheader()
                rows.append(row)
                writer.writerow(row)
                raw.flush()
                if selected is not None:
                    solutions.write(json.dumps({**row, "selected": selected}) + "\n")
                    solutions.flush()
    _csv(output / "summary.csv", _full_summary(rows))
    paired = list(_paired_vs_greedy(rows))
    if paired:
        _csv(output / "paired_vs_greedy.csv", paired)
    environment["finished_utc"] = datetime.now(timezone.utc).isoformat()
    _write_json(output / "environment.json", environment)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode, description in (("project", "generate and evaluate small projections"),
                              ("full", "evaluate original files with per-trial deadlines")):
        command = modes.add_parser(mode, help=description)
        command.add_argument("manifest", type=Path)
        command.add_argument("--output", required=True, type=Path)
        command.add_argument("--solver-seeds", nargs="+", type=int,
                             default=list(range(20)) if mode == "project" else [0, 1, 2])
        command.add_argument("--restarts", type=int, default=30)
        command.add_argument("--repeats", type=int, default=3 if mode == "project" else 1)
    project = modes.choices["project"]
    project.add_argument("--projection-seeds", nargs="+", type=int, default=PROJECTION_SEEDS)
    project.add_argument("--data-output", type=Path, help="directory for projected instances.json")
    full = modes.choices["full"]
    full.add_argument("--algorithms", nargs="+", choices=ALL, default=DEFAULT_FULL)
    full.add_argument("--timeout", type=float, default=30, help="wall seconds per trial")
    full.add_argument("--max-dp-states", type=int, default=100_000)
    full.add_argument("--max-rss-mib", type=int, help="sampled resident memory ceiling per worker")
    args = parser.parse_args()
    kwargs = {"seeds": args.solver_seeds, "restarts": args.restarts, "repeats": args.repeats}
    try:
        if args.mode == "project":
            run_projections(args.manifest, args.output, projection_seeds=args.projection_seeds,
                            data_output=args.data_output, **kwargs)
        else:
            run_full(args.manifest, args.output, algorithms=args.algorithms, timeout=args.timeout,
                     max_dp_states=args.max_dp_states, max_rss_mib=args.max_rss_mib, **kwargs)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Results: {args.output}")


if __name__ == "__main__":
    main()
