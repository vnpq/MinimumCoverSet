# Minimum Set Cover Project — Progress Update

**Course:** Advanced Algorithms, Master DSC/MLDM, 2026–2027  
**Status date:** 27 November 2026  
**Assessment basis:** repository contents and experiment outputs available at the time of review, compared with `ProjectDescription-MinSetCover.pdf` and the provisional plan in `Group_Description.pdf`.

## 1. Executive summary

The core implementation and a substantial portion of the experimental work are in place. The repository contains six algorithms, a common instance representation and validation layer, a random instance generator, benchmark manifests, executed experiment notebooks, and saved results for synthetic, benchmark, example, and wireless-tower application instances. The OR-Library comparison branch also adds tests and a notebook with completed experiment outputs.

The work is **not yet ready to submit as a final project**. The final PDF report, its required commented checklist, the actual (rather than provisional) project plan and workload record, and the final submission archive are not present in the repository. The analysis in the notebooks and README should be consolidated into a formal report. Benchmark coverage is useful and includes all three families listed in the assignment, but it currently covers 9 of the 15 instances named in the assignment table. The OR-Library notebook contains results for all six solvers, but its raw CSV and environment artifacts are not saved under the repository’s `results/` directory.

## 2. Progress against the project objectives

| Requirement | Status | Evidence and assessment |
|---|---|---|
| Implement the required algorithms | **Completed** | The code provides Brute Force, Greedy, Dynamic Programming, element-based Branch and Bound, and binary 0–1 Branch and Bound. Randomized Greedy provides an additional heuristic. See [`src/min_cover_set/`](../src/min_cover_set/) and the algorithm overview in [`README.md`](../README.md). |
| Produce valid covers and report their cardinality | **Implemented; automated coverage should be expanded** | Algorithms share an instance model and validation helpers. Experiment outputs record validity, cardinality, selected subsets, and run status. The checked-in test suite currently contains five tests focused on benchmark comparison; it is not yet a broad regression suite for every algorithm. |
| Generate artificial instances with different structures | **Completed** | [`src/data_generator.py`](../src/data_generator.py) and [`experiments/artificial.json`](../experiments/artificial.json) define reproducible instances varying size, density, and seed. |
| Evaluate algorithms on artificial instances | **Completed for small exact cases; partially completed at larger sizes** | `results/small_exact/` contains 27 cases and 945 measured runs across all six methods. Exact methods and randomized Greedy attain the recorded optimum on these cases; Greedy has a mean optimality gap of about 1.48% across the 27 cases. `results/artificial/` contains 27 larger/scalable cases and 621 valid runs, but this experiment compares Greedy and Randomized Greedy only, and the cases have no known optimal reference. |
| Evaluate existing unweighted benchmarks | **Partially completed; good initial coverage** | [`data/benchmarks/`](../data/benchmarks/) contains nine original unit-cost cases: E1–E5, CLR10–CLR11, and CYC06–CYC07. This covers all three families in the assignment table and is 9/15 (60%) of the instances listed there. The saved `results/benchmarks/` experiment measures Greedy and Randomized Greedy on all nine. References distinguish the known optima for E cases from historical best-known upper bounds for CLR/CYC cases. |
| Compare all six methods on OR-Library data | **Experiment run; preserve raw results before final submission** | [`notebooks/04_orlibrary_comparison.ipynb`](../notebooks/04_orlibrary_comparison.ipynb) contains completed outputs: 81 derived projections and 2,835 measured trials, plus 72 trials on the nine original files with a 30-second per-trial limit. On projections, exact methods found the optimum in every case; Greedy hit it in 81.48% of cases and Randomized Greedy in 99.57%. On original files, Greedy and Randomized Greedy returned feasible covers for all trials; Brute Force timed out on all nine, DP reached its state cap on all nine, and each Branch-and-Bound variant proved optimality on five and timed out on four. These are notebook outputs, not a retained raw-results dataset under `results/`. Projections are derived instances and must not be presented as original benchmark results. |
| Provide a real-world application | **Implemented as a simulated application; real geographic validation remains open** | [`doc/Real_world_Application.pdf`](./Real_world_Application.pdf), [`data/real_world_application/`](../data/real_world_application/), and [`notebooks/03_real_world_application.ipynb`](../notebooks/03_real_world_application.ipynb) model wireless-tower coverage. There are 27 cases across universe sizes 10, 30, and 60, three coverage settings, and three seeds. Nine small cases are solved with all six methods and exact references; 27 larger cases compare Greedy with Randomized Greedy. The inputs are simulated coverage sets, not validated tower locations or real Rhône-Alpes geographic data. |
| Describe and analyze the methods and experiments in a final report | **Not completed** | The README and notebooks document implementation and execution, but there is no final project report PDF in the repository. The assignment expects a precise setup, justified parameters, interpretation of strengths and weaknesses, and references. |
| Complete the assignment checklist and final group records | **Not completed / needs team confirmation** | The required checklist and comments are not present in a final report. `Group_Description.pdf` records a provisional plan and equal planned workload shares; the actual schedule, deviations, and final contribution percentages still need confirmation and inclusion in the report. |

## 3. Experimental findings currently supported by repository evidence

### Artificial and exact-reference experiments

- The small exact experiment uses 27 artificial instances. All six algorithms were measured on each case. The exact algorithms and Randomized Greedy match the reference optimum throughout the saved summary; Greedy is fast but is not optimal on every case.
- The larger artificial experiment uses 27 cases with changing problem size and density. All recorded solutions are valid. It compares the two greedy methods, but because no optimum or best-known reference is declared, its results support a runtime and cardinality comparison rather than a claim about optimality.
- The results include raw runs, summaries, environment metadata, selected solutions, and figures under `results/small_exact/` and `results/artificial/`.

### Original benchmarks and OR-Library comparison

- The saved benchmark runner results cover nine unchanged instances from the E, CLR, and CYC families. Greedy and Randomized Greedy completed valid covers on all nine. The E instances have reported optimal values; CLR and CYC references are historical best-known upper bounds and must not be described as proven optima.
- The OR-Library notebook extends the comparison to all six methods. Its projection experiment is useful for controlled comparison on small instances, but its 81 projections are newly sampled subproblems, not additional original benchmark instances.
- For the original files, the time/state limits are material results: a timeout or DP state-limit outcome is not a returned cover and must not be assigned a solution quality. Explain completion and quality separately.
- The existing `results/benchmarks/` artifacts and the OR-Library notebook outputs are different experiment runs. The notebook’s 2,835 projection trials and 72 full-file trials do not have corresponding raw CSV, solutions, and environment files committed under `results/` in this checkout.

### Wireless-tower application

- The executed application notebook reports valid solutions for its scalable and small exact datasets. On the nine small cases, the exact algorithms agree on the optimum; the average reported cover cardinality is 2.22 for the exact methods and Randomized Greedy, compared with 2.33 for Greedy.
- On the larger simulated cases, the saved aggregate reports average cardinalities of 5.78 (Greedy) and 4.92 (Randomized Greedy) at universe size 30, and 10.56 and 9.68 respectively at universe size 60. These are comparisons between heuristics, not optimality gaps: no proven optimum is recorded for those cases.
- The project should describe this as an illustrative, simulated coverage model. Do not claim that it establishes a real deployment plan or accounts for terrain, signal interference, population, or actual geographic coordinates.

## 4. Assignment checklist — current status

The following is a progress assessment, **not a substitute for the unchanged checklist required in the final report**.

| # | Assignment checklist item | Current status |
|---:|---|---|
| 1 | Proofread the report | **Pending** — final report is not present. |
| 2 | Present the global objective | **Partial** — project objective is stated in the README and notebooks; include it in the final report. |
| 3 | Present principles of all methods | **Partial** — methods are implemented and named; provide a clear, unified explanation in the report. |
| 4 | Cite methods not developed by the group | **Pending verification** — benchmark references are recorded, but method references must be checked and cited in the report. |
| 5 | Give reproducible setup and justify parameters | **Partial** — manifests, CLI instructions, seeds, limits, and environment files exist for saved experiments; consolidate and justify them in the report. |
| 6 | Provide curves, numerical results, and error bars where appropriate | **Partial** — plots and numerical summaries exist; the final report should show variability for repeated randomized/timing runs and explain the statistic used. |
| 7 | Interpret and discuss the results | **Partial** — notebook tables and plots exist; write a comparative narrative covering strengths, limits, and instance characteristics. |
| 8 | Include data, code, installation, and execution instructions | **Mostly complete in repository** — source, data, manifests, and README instructions exist; verify the final archive is self-contained and reproducible. |
| 9 | Use a unified code structure | **Completed** — common model, validation, solver interfaces, and benchmark runner are present. |
| 10 | Ensure fair comparisons | **Implemented, with scope caveats** — common instances, validation, and recorded limits are used. State clearly which solvers were run on each dataset and distinguish projections from originals. |
| 11 | Comment the code sufficiently | **Needs review** — module documentation exists, but code-comment sufficiency has not been comprehensively assessed. |
| 12 | Provide thorough code documentation | **Partial** — README and notebook instructions exist; document algorithm-specific details and limitations in the final report. |
| 13 | Include provisional and actual planning and discuss organization | **Partial** — provisional planning is in `Group_Description.pdf`; record actual milestones, changes, and reasons for deviations. |
| 14 | Explain algorithms not seen in class | **Pending in final report** — especially explain the additional Branch-and-Bound variant and randomized method, including their distinguishing design choices. |
| 15 | Report actual workload percentages | **Pending confirmation** — provisional plan allocates equal planned shares, but actual workload must be agreed by the group and reported. |
| 16 | Confirm timely submission | **Not yet assessable** — Moodle submission evidence is not in the repository. |

## 5. Remaining work, in priority order

1. **Write the final report PDF.** Include the problem formulation, six algorithms and their references, instance/data provenance, exact experimental parameters and environment, result tables/plots, variability, interpretation, limitations, and a concise conclusion.
2. **Complete and comment on the exact assignment checklist.** Include the unchanged checklist from the project description and give a truthful response to every item. Add the actual task distribution, final workload percentages summing to 100%, provisional-versus-actual schedule, and explanations for deviations. Confirm these facts with all group members.
3. **Make the OR-Library comparison reproducible from saved artifacts.** Rerun or export the notebook results into repository output folders with `runs.csv`, `summary.csv`, `solutions.jsonl`, `environment.json`, and figures. Record the exact command, solver seeds, repeats, timeout, and DP state cap. Keep original-instance and projection results separate.
4. **Decide whether to expand benchmark coverage.** The current nine cases cover 60% of the 15 instances named in the assignment table. Add CLR12–CLR13 and CYC08–CYC11 if time and input availability permit, or justify the selected subset and state the limitation explicitly.
5. **Strengthen validation and final checks.** Expand automated tests beyond the five currently checked-in comparison tests to cover the core algorithms and edge cases. Verify result validity, reported cardinalities, reproducibility, plots, and installation/execution from a clean environment.
6. **Prepare the submission package and defense.** Confirm the required archive contains source, data, installation/use instructions, final report, and checklist. Prepare the presentation for the defense. The project description gives the archive deadline as **15 December at 22:00** and the defense date as **17 December 2026**; verify the course/Moodle instructions for any updates.

## 6. Repository snapshot and reproducibility pointers

At review time, the working tree was clean. The local `main` pointed to commit `11cff83` (`Testing on ORLibrary dataset`), while `origin/main` still pointed to `4699965`; this checkout therefore showed the OR-Library work on local `main` but one commit ahead of the remote `main`. Confirm the intended remote push before treating the merge as published on `main`.

Useful entry points:

- Project requirements: [`ProjectDescription-MinSetCover.pdf`](./ProjectDescription-MinSetCover.pdf)
- Provisional group plan: [`Group_Description.pdf`](./Group_Description.pdf)
- Wireless application model: [`Real_world_Application.pdf`](./Real_world_Application.pdf)
- Installation, usage, experiments, and algorithms: [`README.md`](../README.md)
- Experiment definitions: [`experiments/`](../experiments/)
- Existing saved outcomes: [`results/`](../results/)
- Executed comparison notebooks: [`notebooks/`](../notebooks/)

The checked-in comparison test suite was run on 27 November 2026 with:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Result: **5 tests passed**. This confirms the current comparison tests only; it should not be presented as exhaustive verification of every solver or as a substitute for the final clean-environment reproducibility check.
