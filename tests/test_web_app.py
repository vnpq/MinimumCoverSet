import math
import unittest
from unittest.mock import patch

from data_generator import generate_grid_layout
from min_cover_set.validation import validate_cover
from min_cover_set.web_app import (
    _catalog, _great_circle_distance, _run_request, generated_planner, geographic_planner,
)


class PlannerTest(unittest.TestCase):
    def test_seeded_grid_uses_strict_euclidean_coverage(self):
        payload = {"width": 6, "height": 5, "candidates": 18, "seed": 11, "radius": 2}
        instance, details = generated_planner(payload)
        _, expected_towers = generate_grid_layout(6, 5, 18, 11)
        self.assertEqual([(point["x"], point["y"]) for point in details["candidates"]], list(expected_towers))
        self.assertEqual((details["n"], details["m"]), (30, 18))
        self.assertIsNotNone(instance)
        for site in details["candidates"]:
            expected = {target["id"] for target in details["targets"]
                        if math.dist((site["x"], site["y"]), (target["x"], target["y"])) <= 2}
            self.assertEqual(set(site["targets"]), expected)
            self.assertEqual(instance.subsets[site["id"]], expected)

    def test_infeasible_grid_has_no_fabricated_coverage(self):
        payload = {"mode": "generated", "width": 2, "height": 2, "candidates": 1,
                   "radius": 0, "algorithms": ["greedy"]}
        response = _run_request(payload, solve=True)
        self.assertEqual(len(response["instance"]["uncoverable"]), 3)
        result, = response["results"]
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["selected"], [])
        for field in ("cardinality", "covered_targets", "coverage_pct", "extra_sites", "time_ms"):
            self.assertIsNone(result[field])
        self.assertEqual(response["comparison"], {
            "attempted": 1, "completed": 0, "best_cardinality": None, "baseline_kind": None,
            "best_algorithms": [], "fastest_algorithm": None, "fastest_time_ms": None,
        })

    def test_city_coverage_and_compare_optimal_and_heuristic_solutions(self):
        expected = {"lyon": (8, 7), "grenoble": (7, 6), "saint-etienne": (11, 9)}
        options = _catalog()
        self.assertEqual([city["id"] for city in options["cities"]], list(expected))
        self.assertEqual(len(options["algorithms"]), 6)
        city_targets = []
        methods = ["greedy", "binary_branch_and_bound"]
        for data in options["cities"]:
            city = data["id"]
            with self.subTest(city=city):
                self.assertTrue(data["sources"])
                payload = {"mode": "geographic", "city": city, "algorithms": methods}
                response = _run_request(payload, solve=True)
                details = response["instance"]
                instance, _ = geographic_planner(payload)
                self.assertEqual((details["city"], details["unit"], details["radius"]),
                                 (city, "km", data["default_radius"]))
                self.assertEqual((details["n"], details["m"]), (24, 24))
                self.assertFalse(details["uncoverable"])
                self.assertTrue(details["outline"])
                city_targets.append({target["id"] for target in details["targets"]})
                greedy, optimum = expected[city]
                results = response["results"]
                self.assertEqual([(row["status"], row["cardinality"], row["extra_sites"]) for row in results],
                                 [("feasible", greedy, greedy - optimum), ("optimal", optimum, 0)])
                for row in results:
                    validate_cover(instance, row["selected"])
                    self.assertEqual((row["covered_targets"], row["coverage_pct"]), (24, 100))
                for site in details["candidates"]:
                    self.assertEqual(site["targets"], [target["id"] for target in details["targets"]
                        if _great_circle_distance(site, target) <= data["default_radius"]])
                fastest = min(results, key=lambda row: row["time_ms"])
                self.assertEqual(response["comparison"], {
                    "attempted": 2, "completed": 2, "best_cardinality": optimum, "baseline_kind": "optimal",
                    "best_algorithms": ["binary_branch_and_bound"], "fastest_algorithm": fastest["algorithm"],
                    "fastest_time_ms": fastest["time_ms"],
                })
        self.assertEqual(len(set().union(*city_targets)), 72)
        self.assertAlmostEqual(_great_circle_distance({"latitude": 0, "longitude": 0},
                                                      {"latitude": 0, "longitude": 1}), 111.195, places=3)

    def test_heuristic_is_best_found_with_an_unfinished_exact_run(self):
        payload = {"mode": "generated", "width": 1, "height": 1,
                   "algorithms": ["greedy", "dynamic_programming", "brute_force"]}
        with patch("min_cover_set.web_solvers._bounded_run", side_effect=[
            ("feasible", 0.2, ("T1",), "", 1),
            ("resource_limit", None, None, "state limit", 1),
            ("timeout", None, None, "", 3_000),
        ]):
            response = _run_request(payload, solve=True)
        self.assertEqual(response["comparison"]["baseline_kind"], "best_found")
        self.assertEqual(response["comparison"]["completed"], 1)
        self.assertEqual([row["status"] for row in response["results"]], ["feasible", "resource_limit", "timeout"])
        self.assertEqual([row["extra_sites"] for row in response["results"]], [0, None, None])
        self.assertEqual([row["coverage_pct"] for row in response["results"]], [100, None, None])

    def test_preview_and_invalid_city_or_mode(self):
        response = _run_request({"mode": "geographic"}, solve=False)
        self.assertEqual(response["instance"]["city"], "lyon")
        self.assertEqual(response["results"], [])
        self.assertIsNone(response["comparison"])
        for payload in ({"mode": "experiment"}, {"mode": "geographic", "city": "../other.json"},
                        {"mode": "geographic", "city": []}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                _run_request(payload, solve=False)

    def test_invalid_controls_are_rejected(self):
        for payload in ({"width": True}, {"height": 0}, {"candidates": 31}, {"seed": -1},
                        {"radius": float("nan")}, {"radius": "2"}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                generated_planner(payload)
