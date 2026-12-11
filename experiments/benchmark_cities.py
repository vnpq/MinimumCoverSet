"""Reproduce the 7 km comparison and the radius sweep from the report."""

import argparse
import csv
import json
from pathlib import Path

from min_cover_set import MinimumCoverSet
from min_cover_set.benchmark_comparison import ALL, run_bounded
from min_cover_set.io import instance_to_dict
from min_cover_set.web_app import CITY_FILES, _great_circle_distance, geographic_planner, geography


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)

    manifest = {"description": "Metropolitan coverage at 7 km", "instances": []}
    sweep = []
    for city in CITY_FILES:
        instance, _ = geographic_planner({"city": city, "radius": 7})
        if instance is None:
            raise RuntimeError(f"{city} is infeasible at 7 km")
        filename = f"{city}.json"
        (args.output / filename).write_text(json.dumps(instance_to_dict(instance), indent=2) + "\n")
        manifest["instances"].append({"name": city, "family": "metropolitan", "path": filename})

        coordinates = geography(city)
        feasible_radius = max(
            min(_great_circle_distance(target, site) for site in coordinates["candidates"])
            for target in coordinates["targets"]
        )
        for radius in range(1, 13):
            instance, details = geographic_planner({"city": city, "radius": radius})
            optimum = len(MinimumCoverSet(instance).branch_and_bound()) if instance is not None else None
            sweep.append((city, radius, details["n"] - len(details["uncoverable"]), optimum, feasible_radius))

    manifest_path = args.output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    with (args.output / "radius.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("city", "radius_km", "reachable_targets", "optimum", "minimum_feasible_km"))
        writer.writerows(sweep)
    run_bounded(manifest_path, args.output / "trials", algorithms=ALL, timeout=3,
                repeats=3, seeds=range(10), restarts=30, max_dp_states=100_000)


if __name__ == "__main__":
    main()
