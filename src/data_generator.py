"""Reproducible random data generation for set cover experiments."""

import random
import math

from min_cover_set.model import SetCoverInstance


def generate_instance(
    num_elements: int,
    num_subsets: int,
    density: float = 0.3,
    seed: int | None = None,
) -> SetCoverInstance:
    """Generate a valid random set cover instance."""
    if num_elements < 0:
        raise ValueError("num_elements must be non-negative")
    if num_subsets < 0:
        raise ValueError("num_subsets must be non-negative")
    if num_elements and not num_subsets:
        raise ValueError("num_subsets must be positive for a non-empty universe")
    if not 0 <= density <= 1:
        raise ValueError("density must be between 0 and 1")

    rng = random.Random(seed)
    elements = tuple(range(num_elements))
    subsets: dict[str, set[int]] = {
        f"S{index + 1}": set() for index in range(num_subsets)
    }
    for element in elements:
        owner = rng.randrange(num_subsets)
        subsets[f"S{owner + 1}"].add(element)
        for name, subset in subsets.items():
            if name != f"S{owner + 1}" and rng.random() < density:
                subset.add(element)
    return SetCoverInstance.from_collections(elements, subsets)


def generate_geographic_instance(
    grid_width: int,
    grid_height: int,
    num_tower_candidates: int,
    coverage_radius: float,
    seed: int,
) -> SetCoverInstance:
    """Generate a geometric wireless-tower instance for the Rhône-Alpes application."""
    universe, towers = generate_grid_layout(grid_width, grid_height, num_tower_candidates, seed)
    if coverage_radius < 0:
        raise ValueError("coverage_radius must be nonnegative")

    subsets = {}
    for index, tower in enumerate(towers, start=1):
        covered = {
            target for target in universe
            if math.dist(tower, target) <= coverage_radius
        }
        subsets[f"tower_{index}"] = covered

    # Keep the feasibility convention used by the existing notebook experiments.
    for target in universe:
        nearest = min(towers, key=lambda tower: (math.dist(tower, target), tower))
        index = towers.index(nearest) + 1
        subsets[f"tower_{index}"].add(target)

    return SetCoverInstance.from_collections(universe, subsets)


def generate_grid_layout(
    grid_width: int,
    grid_height: int,
    num_tower_candidates: int,
    seed: int,
) -> tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]:
    """Return grid targets and seeded tower positions in stable coordinate order."""
    if grid_width < 1 or grid_height < 1:
        raise ValueError("grid_width and grid_height must be positive")
    if not 1 <= num_tower_candidates <= grid_width * grid_height:
        raise ValueError("num_tower_candidates must be between 1 and the number of grid cells")

    universe = tuple((x, y) for x in range(grid_width) for y in range(grid_height))
    if num_tower_candidates == len(universe):
        return universe, universe

    towers = random.Random(seed).sample(universe, num_tower_candidates)
    return universe, tuple(sorted(towers))


def instance_to_dict(instance: SetCoverInstance) -> dict[str, object]:
    """Convert an instance to the JSON shape accepted by the CLI."""
    return {
        "universe": sorted(instance.universe),
        "subsets": {
            str(name): sorted(elements)
            for name, elements in instance.subsets.items()
        },
    }
