"""Local browser app for the set-cover planner and experiment explorer."""

import argparse
from collections.abc import Callable
from functools import lru_cache, partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
from threading import Lock

from data_generator import generate_grid_layout
from .model import SetCoverInstance
from .web_experiments import experiment_instance, experiment_options, solve_for_web, solver_options


PACKAGE = Path(__file__).resolve().parent
EARTH_RADIUS_KM = 6371.0088
STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
SOLVE_LOCK = Lock()


@lru_cache(maxsize=1)
def geography():
    return json.loads((PACKAGE / "geography.json").read_text(encoding="utf-8"))


def _integer(payload: dict, key: str, default: int, low: int, high: int) -> int:
    value = payload.get(key, default)
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{key} must be a whole number between {low} and {high}.")
    return value


def _radius(payload: dict, default: float, maximum: float) -> float:
    value = payload.get("radius", default)
    if type(value) not in (int, float) or not 0 <= value <= maximum:
        raise ValueError(f"Radius must be a number between 0 and {maximum:g}.")
    return float(value)


def _point_distance(a: dict, b: dict) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def _great_circle_distance(a: dict, b: dict) -> float:
    lat_a, lat_b = math.radians(a["latitude"]), math.radians(b["latitude"])
    delta_lon = math.radians(a["longitude"] - b["longitude"])
    term = math.sin((lat_a - lat_b) / 2) ** 2
    term += math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1, term)))


def _coverage(
    targets: list[dict], candidates: list[dict], radius: float, distance: Callable[[dict, dict], float],
) -> tuple[SetCoverInstance | None, dict]:
    subsets = {}
    mapped_candidates = []
    for candidate in candidates:
        covered = [target["id"] for target in targets if distance(candidate, target) <= radius]
        subsets[candidate["id"]] = covered
        mapped_candidates.append({**candidate, "targets": covered})

    universe = [target["id"] for target in targets]
    covered = {target for subset in subsets.values() for target in subset}
    uncoverable = [target for target in universe if target not in covered]
    instance = None if uncoverable else SetCoverInstance.from_collections(universe, subsets)
    return instance, {
        "n": len(universe), "m": len(subsets), "radius": radius,
        "density": sum(map(len, subsets.values())) / (len(universe) * len(subsets)),
        "targets": targets, "candidates": mapped_candidates, "uncoverable": uncoverable,
    }


def generated_planner(payload: dict) -> tuple[SetCoverInstance | None, dict]:
    width = _integer(payload, "width", 6, 1, 15)
    height = _integer(payload, "height", 5, 1, 15)
    count = _integer(payload, "candidates", min(18, width * height), 1, min(120, width * height))
    seed = _integer(payload, "seed", 11, 0, 2**32 - 1)
    radius = _radius(payload, 2, 25)
    cells, sites = generate_grid_layout(width, height, count, seed)
    targets = [{"id": f"P{x + 1}-{y + 1}", "label": f"Cell ({x + 1}, {y + 1})", "x": x, "y": y}
               for x, y in cells]
    candidates = [{"id": f"T{i}", "label": f"Tower {i}", "x": x, "y": y}
                  for i, (x, y) in enumerate(sites, 1)]
    instance, coverage = _coverage(targets, candidates, radius, _point_distance)
    return instance, {
        **coverage, "label": "Generated grid", "mode": "generated", "unit": "grid units",
        "source_notes": [f"{width} × {height} grid with candidate positions sampled using seed {seed}.",
                         "Coverage uses Euclidean distance within the selected radius."],
    }


def geographic_planner(payload: dict) -> tuple[SetCoverInstance | None, dict]:
    data = geography()
    radius = _radius(payload, data["default_radius"], 100)
    latitude = sum(point["latitude"] for point in data["targets"]) / len(data["targets"])
    longitude = sum(point["longitude"] for point in data["targets"]) / len(data["targets"])
    longitude_scale = EARTH_RADIUS_KM * math.cos(math.radians(latitude))

    def project(lon: float, lat: float) -> tuple[float, float]:
        return longitude_scale * math.radians(lon - longitude), EARTH_RADIUS_KM * math.radians(lat - latitude)

    def map_point(point: dict) -> dict:
        x, y = project(point["longitude"], point["latitude"])
        return {**point, "x": x, "y": y}

    targets = [map_point(point) for point in data["targets"]]
    candidates = [map_point(point) for point in data["candidates"]]
    instance, coverage = _coverage(targets, candidates, radius, _great_circle_distance)
    return instance, {
        **coverage, "label": data["name"], "mode": "geographic", "unit": "km",
        "outline": [[project(lon, lat) for lon, lat in path] for path in data.get("outline", [])],
        "source_notes": data["source_notes"],
    }


def _catalog(root: Path) -> dict:
    data = geography()
    return {
        "algorithms": solver_options(), "experiments": experiment_options(root),
        "geography": {key: data[key] for key in ("name", "description", "sources", "default_radius")},
    }


def _run_request(root: Path, payload: dict, solve: bool) -> dict:
    mode = payload.get("mode")
    if mode == "generated":
        instance, details = generated_planner(payload)
    elif mode == "geographic":
        instance, details = geographic_planner(payload)
    elif mode == "experiment":
        instance, details = experiment_instance(root, payload.get("dataset"), payload.get("case"))
    else:
        raise ValueError("Choose a generated, geographic, or experiment instance.")

    results = []
    if solve:
        # Serial requests keep concurrently opened tabs from timing solvers against each other.
        if not SOLVE_LOCK.acquire(blocking=False):
            raise RuntimeError("Another comparison is running. Try again when it finishes.")
        try:
            results = solve_for_web(instance, payload.get("algorithms"))
        finally:
            SOLVE_LOCK.release()
    return {"instance": details, "results": results}


class WebHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, root: Path, **kwargs):
        self.root = root
        super().__init__(*args, **kwargs)

    def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, status: HTTPStatus, payload: dict) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        path = self.path.partition("?")[0]
        if path == "/api/options":
            self._json(HTTPStatus.OK, _catalog(self.root))
        elif path in STATIC_ROUTES:
            name, content_type = STATIC_ROUTES[path]
            self._send(HTTPStatus.OK, (PACKAGE / "web" / name).read_bytes(), content_type)
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})

    def do_POST(self) -> None:
        path = self.path.partition("?")[0]
        if path not in ("/api/preview", "/api/solve"):
            self._json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})
            return
        if self.headers.get_content_type() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Send a JSON request."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 10_000:
                raise ValueError("Request must contain 1–10000 bytes of JSON.")
            try:
                payload = json.loads(self.rfile.read(size))
            except (UnicodeError, RecursionError, ValueError) as exc:
                raise ValueError("Request contains invalid JSON.") from exc
            if not isinstance(payload, dict):
                raise ValueError("Request must be a JSON object.")
            result = _run_request(self.root, payload, solve=path == "/api/solve")
        except ValueError as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except RuntimeError as exc:
            self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
        else:
            self._json(HTTPStatus.OK, result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="loopback port (default: 8765)")
    default_root = PACKAGE.parents[1]
    if not (default_root / "experiments").is_dir():
        default_root = Path.cwd()
    parser.add_argument("--root", type=Path, default=default_root, help="path to the repository checkout")
    args = parser.parse_args()
    if not (0 <= args.port <= 65535):
        parser.error("--port must be between 0 and 65535")
    root = args.root.resolve()
    if not (root / "experiments" / "benchmarks.json").is_file():
        parser.error("use --root to locate a MinimumCoverSet checkout with experiment manifests")
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(WebHandler, root=root))
    except OSError as exc:
        parser.error(str(exc))
    with server:
        print(f"Coverage Lab is ready at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
