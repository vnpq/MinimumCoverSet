import unittest
from pathlib import Path

from min_cover_set.model import SetCoverInstance
from min_cover_set.validation import validate_cover
from min_cover_set.web_experiments import (
    experiment_instance,
    experiment_options,
    solve_for_web,
    solver_options,
)


ROOT = Path(__file__).resolve().parents[1]


class WebExperimentsTest(unittest.TestCase):
    def test_options_resolve_bundled_cases_and_reference(self):
        catalogue = {item["id"]: item["cases"] for item in experiment_options(ROOT)}
        self.assertEqual(set(catalogue), {"examples", "small_exact", "artificial", "orlibrary"})
        self.assertEqual(len(solver_options()), 6)
        self.assertEqual(sum(option["exact"] for option in solver_options()), 4)
        for dataset, cases in catalogue.items():
            self.assertTrue(cases)
            instance, details = experiment_instance(ROOT, dataset, cases[0]["id"])
            self.assertEqual(details["label"], cases[0]["label"])
            self.assertEqual((details["n"], details["m"]), (len(instance.universe), len(instance.subsets)))
        _, details = experiment_instance(ROOT, "orlibrary", "E1")
        self.assertEqual(details["reference"]["kind"], "optimal")
        self.assertEqual(details["reference"]["value"], 5)

    def test_untrusted_case_and_dataset_are_not_paths(self):
        with self.assertRaises(ValueError):
            experiment_instance(ROOT, "../examples/basic.json", "basic")
        with self.assertRaises(ValueError):
            experiment_instance(ROOT, "examples", "../examples/basic.json")

    def test_example_returns_valid_exact_and_heuristic_results(self):
        instance, _ = experiment_instance(ROOT, "examples", "greedy_trap")
        methods = ["greedy", "brute_force", "randomized_greedy"]
        results = solve_for_web(instance, methods)
        self.assertEqual([item["algorithm"] for item in results], methods)
        self.assertEqual([item["status"] for item in results], ["feasible", "optimal", "feasible"])
        self.assertEqual(results[1]["cardinality"], 2)
        for result in results:
            self.assertEqual(result["cardinality"], len(result["selected"]))
            self.assertGreaterEqual(result["time_ms"], 0)
            validate_cover(instance, result["selected"])

    def test_infeasible_and_resource_limit_do_not_claim_solutions(self):
        infeasible, = solve_for_web(None, ["greedy"])
        self.assertEqual(infeasible["status"], "infeasible")

        universe = range(4100)
        large = SetCoverInstance.from_collections(universe, {"ALL": universe})
        capped, = solve_for_web(large, ["dynamic_programming"])
        self.assertEqual(capped["status"], "resource_limit")

        for result in (infeasible, capped):
            self.assertIsNone(result["cardinality"])
            self.assertIsNone(result["time_ms"])
            self.assertEqual(result["selected"], [])
        with self.assertRaises(ValueError):
            solve_for_web(None, ["greedy", "greedy"])
