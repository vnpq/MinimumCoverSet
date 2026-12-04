import math
from pathlib import Path
import unittest

from data_generator import generate_grid_layout
from min_cover_set.validation import validate_cover
from min_cover_set.web_app import _catalog, _great_circle_distance, _run_request, generated_planner, geographic_planner


ROOT = Path(__file__).resolve().parents[1]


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
        response = _run_request(ROOT, payload, solve=True)
        self.assertEqual(len(response["instance"]["uncoverable"]), 3)
        result, = response["results"]
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["selected"], [])
        self.assertIsNone(result["cardinality"])

    def test_geography_default_is_feasible_and_uses_real_kilometre_distances(self):
        data = _catalog(ROOT)["geography"]
        self.assertTrue(data["sources"])
        payload = {"mode": "geographic", "algorithms": ["greedy", "binary_branch_and_bound"]}
        response = _run_request(ROOT, payload, solve=True)
        details = response["instance"]
        instance, _ = geographic_planner(payload)
        self.assertEqual(details["unit"], "km")
        self.assertFalse(details["uncoverable"])
        self.assertGreaterEqual(details["n"], 10)
        self.assertGreaterEqual(details["m"], 10)
        self.assertTrue(all(45 < target["latitude"] < 46 and 4 < target["longitude"] < 6
                            for target in details["targets"]))
        self.assertEqual([(result["status"], result["cardinality"]) for result in response["results"]],
                         [("feasible", 8), ("optimal", 7)])
        for result in response["results"]:
            validate_cover(instance, result["selected"])
        for site in details["candidates"]:
            self.assertEqual(site["targets"], [target["id"] for target in details["targets"]
                if _great_circle_distance(site, target) <= data["default_radius"]])
        self.assertAlmostEqual(_great_circle_distance({"latitude": 0, "longitude": 0},
                                                      {"latitude": 0, "longitude": 1}), 111.195, places=3)

    def test_invalid_controls_are_rejected(self):
        for payload in ({"width": True}, {"height": 0}, {"candidates": 31}, {"seed": -1},
                        {"radius": float("nan")}, {"radius": "2"}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                generated_planner(payload)
