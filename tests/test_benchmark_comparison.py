import csv
import hashlib
from itertools import combinations
import json
from pathlib import Path
import tempfile
import unittest

from min_cover_set.benchmark_comparison import (
    ALL, _projection_cases, run_bounded, run_full, run_projections,
)
from min_cover_set.dynamic_programming import StateLimitExceeded, dynamic_programming_cover
from min_cover_set.io import instance_from_dict, load_instance
from min_cover_set.min_cover_set import MinimumCoverSet
from min_cover_set.model import SetCoverInstance
from min_cover_set.validation import validate_cover


ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS = ROOT / "experiments" / "benchmarks.json"


class SolversTest(unittest.TestCase):
    def test_all_three_by_three_incidence_matrices(self):
        universe = set(range(3))
        feasible = 0
        for mask in range(512):
            subsets = {j: {i for i in universe if mask & (1 << (3 * j + i))} for j in range(3)}
            if set().union(*subsets.values()) != universe:
                with self.assertRaises(ValueError):
                    SetCoverInstance.from_collections(universe, subsets)
                continue
            feasible += 1
            optimum = next(size for size in range(4) if any(
                set().union(*candidate) == universe
                for candidate in combinations(subsets.values(), size)
            ))
            instance = SetCoverInstance.from_collections(universe, subsets)
            solver = MinimumCoverSet(instance)
            sizes = {}
            for algorithm in ALL:
                selected = getattr(solver, algorithm)()
                validate_cover(instance, selected)
                sizes[algorithm] = len(selected)
                if algorithm not in ("greedy", "randomized_greedy"):
                    self.assertEqual(len(selected), optimum)
            self.assertLessEqual(optimum, sizes["randomized_greedy"])
            self.assertLessEqual(sizes["randomized_greedy"], sizes["greedy"])
        self.assertEqual(feasible, 343)

    def test_dp_budget_does_not_return_unproven_cover(self):
        instance = SetCoverInstance.from_collections([0, 1], {"A": [0], "B": [1]})
        with self.assertRaises(StateLimitExceeded):
            dynamic_programming_cover(instance, max_states=3)
        self.assertEqual(dynamic_programming_cover(instance, max_states=4), ("A", "B"))


class ComparisonTest(unittest.TestCase):
    def test_bundled_benchmark_provenance(self):
        directory = ROOT / "data" / "benchmarks"
        sources = json.loads((directory / "sources.json").read_text())
        full_manifest = json.loads(BENCHMARKS.with_name("benchmarks_15.json").read_text())
        self.assertEqual(len(sources["files"]), 15)
        self.assertCountEqual([item["file"] for item in sources["files"]],
                              [Path(spec["path"]).name for spec in full_manifest["instances"]])
        for item in sources["files"]:
            path = directory / item["file"]
            instance = load_instance(path)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), item["sha256"])
            self.assertEqual((len(instance.universe), len(instance.subsets)),
                             (item["rows"], item["columns"]))

    def test_projections_preserve_incidence_and_recompute_optimum(self):
        originals = {spec["name"]: (BENCHMARKS.parent / spec["path"]).resolve()
                     for spec in json.loads(BENCHMARKS.read_text())["instances"]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            profiles, seeds = ((8, 12),), (11,)
            manifest, cases = _projection_cases(BENCHMARKS, profiles, seeds)
            self.assertEqual((manifest, cases), _projection_cases(BENCHMARKS, profiles, seeds))
            self.assertEqual(len(manifest["instances"]), 9)
            for spec, child, _ in cases:
                self.assertNotIn("reference", spec)
                self.assertNotIn("path", spec)
                origin = spec["projection"]
                source = load_instance(originals[origin["source_instance"]])
                self.assertEqual(len(child.universe), 8)
                self.assertEqual(len(child.subsets), 12)
                self.assertEqual(origin["source_rows_1_based"], sorted(r + 1 for r in child.universe))
                self.assertEqual(origin["source_columns"], list(child.subsets))
                for name, subset in child.subsets.items():
                    self.assertEqual(subset, source.subsets[name] & child.universe)
            output = path / "run"
            data_output = path / "data"
            result = run_projections(BENCHMARKS, output, profiles=profiles, projection_seeds=seeds,
                                     seeds=(0,), repeats=1, data_output=data_output)
            self.assertEqual(result["measured_runs"], 54)
            self.assertEqual({p.name for p in output.iterdir()},
                             {"environment.json", "runs.csv", "solutions.jsonl", "summary.csv"})
            self.assertEqual(result["manifest"], manifest)
            saved_path = output / result["generated_inputs"]
            self.assertEqual(saved_path.resolve(), (data_output / "instances.json").resolve())
            saved = json.loads(saved_path.read_text())["instances"]
            self.assertEqual([instance_from_dict(item) for item in saved],
                             [instance for _, instance, _ in cases])
            with (output / "runs.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual({r["algorithm"] for r in rows}, set(ALL))
            self.assertTrue(all(r["reference_source"].startswith("exhaustive search") for r in rows))

    def test_bounded_runner_accepts_generated_instances(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            manifest = path / "manifest.json"
            manifest.write_text(json.dumps({"instances": [{
                "name": "synthetic", "generate": {
                    "_generator": "geographic", "grid_width": 2, "grid_height": 2,
                    "num_tower_candidates": 3, "coverage_radius": 2, "seed": 11,
                },
            }]}))
            rows = run_bounded(manifest, path / "bounded", timeout=5,
                               algorithms=("greedy", "branch_and_bound"),
                               data_output=path / "data")
            by_algorithm = {row["algorithm"]: row for row in rows}
            self.assertEqual(by_algorithm["greedy"]["cardinality"], 1)
            exact = by_algorithm["branch_and_bound"]
            self.assertEqual(exact["status"], "optimal")
            self.assertEqual(exact["cardinality"], 1)
            self.assertEqual(exact["reference_kind"], "unknown")
            saved, = json.loads((path / "data" / "instances.json").read_text())["instances"]
            self.assertEqual(instance_from_dict(saved).universe,
                             {(0, 0), (0, 1), (1, 0), (1, 1)})
            with self.assertRaisesRegex(ValueError, "requires original"):
                run_full(manifest, path / "originals")

    def test_full_records_success_limits_and_not_run_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "toy.txt").write_text("3 2\n1 1\n1 1\n2 1 2\n1 2\n")
            manifest = path / "manifest.json"
            manifest.write_text(json.dumps({"instances": [{
                "name": "toy", "family": "toy", "path": "toy.txt",
                "reference": {"kind": "best_known", "value": 2, "source": "test fixture"},
            }]}))
            output = path / "full"
            rows = run_full(manifest, output, timeout=5, max_dp_states=1,
                            algorithms=("greedy", "branch_and_bound", "dynamic_programming"))
            by_algorithm = {r["algorithm"]: r for r in rows}
            self.assertEqual(by_algorithm["greedy"]["status"], "feasible")
            self.assertEqual(by_algorithm["branch_and_bound"]["status"], "optimal")
            self.assertEqual(by_algorithm["branch_and_bound"]["gap_to_best_known_pct"], 0)
            self.assertIsNone(by_algorithm["branch_and_bound"]["optimality_gap_pct"])
            self.assertEqual(by_algorithm["dynamic_programming"]["status"], "resource_limit")
            self.assertEqual(by_algorithm["brute_force"]["status"], "not_run")
            solutions = [json.loads(line) for line in (output / "solutions.jsonl").read_text().splitlines()]
            self.assertEqual(len(solutions), 2)
            for solution in solutions:
                validate_cover(load_instance(path / "toy.txt"), solution["selected"])
            with (output / "paired_vs_greedy.csv").open() as stream:
                paired = list(csv.DictReader(stream))
            self.assertEqual(len(paired), 1)
            self.assertEqual(paired[0]["algorithm"], "branch_and_bound")
            self.assertEqual(int(paired[0]["subsets_saved_vs_greedy"]), 0)

            rows = run_full(manifest, path / "timeout", timeout=0.001, algorithms=("greedy",))
            greedy = next(row for row in rows if row["algorithm"] == "greedy")
            self.assertEqual(greedy["status"], "timeout")
            self.assertIsNone(greedy["cardinality"])
            self.assertIsNone(greedy["time_ms"])


if __name__ == "__main__":
    unittest.main()
