# Minimum Set Cover

## Project Overview

This project provides a small Python implementation of the **Minimum Set
Cover** problem.

Given a universe of elements and a collection of subsets, the goal is to
select the smallest possible number of subsets whose union contains every
element in the universe.

The project is intended as a clear base repository for studying and comparing
different set cover algorithms. It includes both exact algorithms and a
greedy approximation algorithm, together with tools for generating input data
and measuring solution quality and runtime.

## Algorithms

- **Greedy**: fast approximation algorithm.
- **Randomized greedy**: multiple randomized constructions with redundancy removal;
  keeps a pruned Greedy baseline, so its cover is never larger than Greedy's.
- **Brute force**: checks subset combinations and returns an optimal solution.
- **Dynamic programming**: uses a bitmask-based state representation.
- **Branch and bound**: exact search with pruning to reduce the search space (branch-on-elements).
- **Binary branch and bound**: 0-1 decision tree search per subset (branch-on-subsets with suffix-feasibility pruning).

The exact algorithms guarantee a minimum-cardinality cover. Their runtime can
grow quickly as the input size increases, so they are most suitable for small
or medium-sized instances.

## Project Structure

```text
src/
  data_generator.py          # reproducible random input generation
  min_cover_set/
    model.py                 # input model and validation
    greedy.py                # greedy approximation
    heuristic.py             # multi-start randomized greedy and cleanup
    validation.py            # independent cover validation
    io.py                    # named JSON and unit-cost OR-Library reader
    benchmark.py             # seeded experiments and reference-aware statistics
    brute_force.py           # brute-force algorithm
    dynamic_programming.py   # dynamic-programming algorithm
    branch_and_bound.py      # branch-and-bound algorithm
    binary_branch_and_bound.py # binary 0-1 branch-and-bound algorithm
    min_cover_set.py         # MinimumCoverSet class facade
tests/                       # correctness, exact-oracle and benchmark checks
experiments/                 # reproducible experiment manifests
data/benchmarks/              # nine original unit-cost inputs and SHA-256 hashes
notebooks/                   # interactive comparison of six methods
```

## Installation

Create a virtual environment and install the project in editable mode:

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e .
```

### Windows (Command Prompt - cmd)

```cmd
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -e .
```

## Input Format

Input files use JSON with a universe and named subsets:

```json
{
  "universe": ["a", "b", "c", "d"],
  "subsets": {
    "S1": ["a", "b"],
    "S2": ["b", "c"],
    "S3": ["c", "d"],
    "S4": ["a", "d"]
  }
}
```

## Generating input data

Synthetic and wireless-tower instances are generated in memory from the
manifests and seeds in `experiments/`. A manifest defines the experiment's
case list, input paths or generator parameters, and any reference solutions.
The notebooks store generated datasets in `instances.json` files in run-specific
subdirectories. Results go under `results/<run-id>/`, where each group's
`environment.json` links to its input file.

```text
data/
  benchmarks/              Original OR-Library inputs
    projected/             Sampled OR-Library subproblems
  experiment_instances/
    artificial/
    medium/
    small_exact/
  wireless_towers/
```

Small hand-written examples are available in `examples/`.

Each entry in the saved `instances` array contains a case name, its universe
and named subsets, generation or projection metadata, and the same hash
recorded in `runs.csv`. Use `min_cover_set.io.instance_from_dict(entry)` to
load an entry. Coordinate arrays are read as tuples.

For reproducible experiments with larger inputs, use the benchmark runner. Exact
methods are opt-in and restricted to small inputs; the default is Greedy and
randomized Greedy:

```bash
python -m unittest discover -s tests -v
python -m min_cover_set.benchmark experiments/small_exact.json --exact --output results/small_exact --data-output data/experiment_instances/small_exact/cli
python -m min_cover_set.benchmark experiments/artificial.json --output results/artificial --data-output data/experiment_instances/artificial/cli
```

The runner uses 20 independent solver seeds and 3 deterministic timing repeats by
default. It writes raw runs, summary statistics, actual selected subset names and
environment metadata. Use a new output directory or explicitly pass `--overwrite`.
Only unit-cost OR-Library row-format data are accepted; weighted inputs are rejected.

## Experimental evaluation

Open [notebook 02](notebooks/02_evaluate_results.ipynb) after installing the
notebook extra (`python -m pip install -e ".[notebook]"`). **Run All** evaluates
the synthetic grids, the OR-Library projections and the original OR-Library
files in sequence. The notebook saves raw trials, selected solutions, run
metadata, figures and analysis tables in a fresh `results/evaluation_*/`
directory. Set `QUICK_RUN = True` for a short workflow check. Use the default
configuration for report results.

The synthetic analysis compares small exact and larger heuristic instances
by size and density. A separate factorial grid varies universe size and
candidate count independently and tests both Branch and Bound variants with
a common time budget. Heuristic optimality gaps on this grid are available
when at least one exact variant proves the optimum.

[Notebook 04](notebooks/04_solver_tradeoffs.ipynb) isolates the effect of
Greedy cleanup and random restarts. It also compares time to proof and
candidate-order sensitivity for the two Branch and Bound solvers. It uses
three bundled OR-Library originals and controlled synthetic cases. Run it
with the same notebook extra on a POSIX kernel. It saves trial CSVs,
provenance and PNG/PDF figures under `results/solver_tradeoffs/`.

### OR-Library experiments

The original benchmark files are bundled. To run the OR-Library stages
from the repository root without Jupyter:

```bash
python -m min_cover_set.benchmark_comparison project experiments/benchmarks.json --output results/orlib_projected --data-output data/benchmarks/projected/cli
python -m min_cover_set.benchmark_comparison full experiments/benchmarks.json --output results/orlib_full --timeout 30 --algorithms greedy randomized_greedy brute_force dynamic_programming branch_and_bound binary_branch_and_bound
```

- **Projections:** All six methods run on the same 81 subproblems (9 source files,
  3 size profiles: 8 x 12, 12 x 16, 16 x 20, and 3 sampling seeds: 11, 22, 33).
  Sample columns uniformly, resampling if their union cannot supply enough rows;
  sample rows uniformly from that union. This conditions on feasibility and can
  change density and difficulty. The manifest records the source file hash, the
  selected source row and column IDs, and the seed. The files preserve the
  selected incidences but are **not** original benchmark instances. Brute Force
  computes a fresh optimum for each projection; the full-file reference does not
  apply. Sampling provenance is embedded in `environment.json`; the CLI
  measurements are saved directly under `results/orlib_projected/`.
- **Originals:** Notebook 02 and `benchmarks.json` reproduce the archived
  nine-input cohort. Without `--algorithms`, the CLI defaults to both Greedy variants
  and both Branch and Bound variants. Each trial starts a separate
  process, sequentially, and has the same wall-clock deadline (including worker
  startup and validation). `time_ms` measures only completed solver calls.
  `runs.csv` is flushed after each trial; `solutions.jsonl` lists only validated
  solutions. Statuses distinguish `optimal`, `feasible`, `timeout`,
  `resource_limit`, `error`, and `not_run`. A timeout does not report an
  incumbent. The defaults use one trial per deterministic method and three
  solver seeds for Randomized Greedy. Set `--repeats` and `--solver-seeds`
  explicitly for a final experiment.

DP also stops at `--max-dp-states` (default 100,000 states). Use a new output
directory for each CLI run.

To reproduce the report's 15-input benchmark, install the memory monitor and
run the same six solvers against `experiments/benchmarks_15.json`:

```bash
python -m pip install -e ".[benchmark]"
python -m min_cover_set.benchmark_comparison full experiments/benchmarks_15.json \
  --output results/orlib_15_30s_replay --timeout 30 --max-rss-mib 512 \
  --max-dp-states 100000 --solver-seeds 0 1 2 --restarts 30 --repeats 1 \
  --algorithms greedy randomized_greedy brute_force dynamic_programming branch_and_bound binary_branch_and_bound
```

The monitor samples worker resident memory every 20 ms while the solver runs.
It stops trials whose sampled RSS exceeds 512 MiB. The saved run is under
`results/orlib_15_30s/`. The timing, completion counts and cutoff statuses may
vary by platform and hardware.

```bash
python -m pip install -e ".[notebook]"
python -m min_cover_set.benchmark_plots results/orlib_projected/runs.csv --output results/orlib_projected/plots
python -m min_cover_set.benchmark_plots results/orlib_full/runs.csv --output results/orlib_full/plots
python -m min_cover_set.benchmark_plots results/orlib_15_30s/runs.csv --output results/orlib_15_30s/plots
```

The projection plot shows the median and interquartile range across instances
by source family and size, after taking the median across trials on each
instance. For full-size cases, use the completion matrix first, then compare
runtimes on common completed cases: `paired_vs_greedy.csv`, when available,
reports the ratio of median runtimes and subsets saved relative to Greedy
on the same original file. The trade-off plot separates optimality gaps from
signed gaps to historical best-known bounds; missing and unfinished runs have
no quality score.

## Application and submission results

[Notebook 03](notebooks/03_real_world_application.ipynb) evaluates 27
wireless-tower instances from one manifest. It runs all six algorithms on the
nine small cases and both greedy methods on the 18 larger cases, then writes a
fresh `results/wireless_towers_*/` directory.

```bash
python -m pip install -e ".[notebook]"
jupyter notebook notebooks/02_evaluate_results.ipynb
jupyter notebook notebooks/03_real_world_application.ipynb
```

Run the three real metropolitan cases and the radius sweep from the repository
root after installing the project:

```bash
python experiments/benchmark_cities.py --output results/cities_7km_replay
```

The saved comparison is in `results/cities_7km/`. It uses the same geographic
inputs and coverage rule as Coverage Lab. `radius.csv` records the radius sweep
and each city's minimum feasible radius. The `trials/` directory contains the
7 km measurements and selected sites.

The optional extra installs Jupyter and its kernel as well as the plotting
libraries. The core algorithms need only the Python standard library.
The submission archive includes the PDF report, the saved result directories,
and the matching inputs. Keep their locations relative to the repository root
so the metadata links resolve.

## Greedy and randomized greedy

Greedy repeatedly selects the subset covering the most currently uncovered
universe elements. Equal gains use the largest `repr(subset_name)`; results
contain subset names in selection order. The unweighted algorithm provides an
`H_n` approximation bound, with `H_n <= 1 + ln(n)` for a nonempty universe.

Randomized greedy first computes a feasible cleaned Greedy baseline. Each
restart chooses uniformly among the `rcl_size` subsets with the highest positive
marginal coverage until all elements are covered. It then removes redundant
subsets sequentially, updating coverage counts after every removal. Only a
strictly smaller complete cover replaces the incumbent.

- Defaults: `seed=0`, `restarts=30`, `rcl_size=3`.
- A private random generator advances across restarts; the global RNG is unchanged.
- `restarts=0` returns the baseline; `rcl_size=1` uses deterministic construction.
- Cleanup produces an inclusion-minimal cover, which need not be optimal.
- Cardinalities satisfy `OPT <= randomized_greedy <= greedy`.
- Exact solvers are used as independent references on small instances.

The test suite covers all 512 incidence matrices of size 3×3, projection
reproducibility, original file checksums, and bounded benchmark outcomes.
Benchmark summaries distinguish proven optima from historical best-known upper
bounds; missing references remain unset. References and original input hashes
are recorded in `experiments/benchmarks.json` and `data/benchmarks/sources.json`.
Generated experiment outputs belong in `results/`.
