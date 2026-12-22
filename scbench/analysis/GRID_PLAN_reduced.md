# Reduced Access grid: plan and pre-stated analysis

Stated before any run of this grid starts. Labels A, B and C only; the model behind each label is in
`analysis/grid_reduced.sh` and each run directory's `config.json` (private).

## Fixed inputs

- Snapshot and task set: `manifests/access-2026-11-16b.frozen.json` (51 tasks, `tasks/access-v1.json`,
  sha256 b9086cc5...).
- Harness: the commit pinned by `manifests/access-2026-11-16b.amend1.json`. Every run's `config.json`
  records the commit it ran on; a run whose commit has a different `src/` tree than the pinned
  `harness.src_tree` is reported separately (later commits that touch only analysis/ or docs do not count).
- Sensitivity tags: `tasks/access-v1.sensitivity.json`.
- Run list: `analysis/grid-reduced-runs.json` (570 runs, written by `analysis/grid_plan.py`).

## Runs (570)

| Contrast | Models | Tasks | Seeds | Runs |
|---|---|---|---|---|
| shell vs tools | B, C | all 51 | s0, s1 | 408 |
| tools + UVM reference (compared with tools s0) | B, C | 30 UVM-SystemC | s0 | 60 |
| tools and tools + monitor | A | all 51 | s0 | 102 |

The full 3 x 4 x 3 grid (1,836 runs) is future work.

## Gates before the first run

1. Oracle and null sanity runs (`--agent script --arms oracle,null`) on all 51 tasks under the sandbox:
   oracle passes 51/51 at grading and in-sandbox; null passes 0/51.
2. The harness amendment manifest is committed.
3. This file and the run list are committed.
4. C obeys the 85% seven-day usage cap. A and B start when the provider quota has reset.

## Execution rules

- 60-turn cap, one hour per run, sandbox on, per-task installs, monitor nudge at turn 20 and stop at 40
  (monitor setup only).
- Runs that could not start, errored in the harness or stopped on a provider usage limit are retried,
  not graded. Runs that hit the turn cap or the time limit are graded on their final workspace.
- Each model's runs are ordered seed-major, so concurrent runs never share a task.

## Primary outcomes

- Per run: pass (all graded tests pass) and, for passing runs, pass+regression (the library's full
  regression at the frozen head also passes with the agent's change; computed after the grid by
  re-grading, no new agent runs).
- Per task and setup: pass rate over the seeds that ran (0, 0.5 or 1 for two seeds).

## Pre-stated contrasts

| ID | Contrast | Model | Tasks | Seeds |
|---|---|---|---|---|
| C1 | tools - shell | B | 51 | s0, s1 |
| C2 | tools - shell | C | 51 | s0, s1 |
| C3 | tools+uvmref - tools | B | 30 UVM-SystemC | s0 |
| C4 | tools+uvmref - tools | C | 30 UVM-SystemC | s0 |
| C5 | tools+monitor - tools | A | 51 | s0 |

For each contrast:
- Estimate: mean over tasks of the paired difference in per-task pass rate.
- 95% interval: cluster bootstrap over tasks (10,000 resamples). Clusters are the stacking chains in
  `grid-reduced-runs.json` (a task stacked on another task's reference commit is in the same cluster;
  38 clusters for 51 tasks). The contrast restricted to UVM-SystemC tasks uses the clusters restricted
  to those tasks.
- Test: exact sign-flip permutation test on the cluster sums of the paired differences; Holm correction
  over C1-C5 (family-wise alpha 0.05). With 51 tasks only effects of roughly 20 points or more are
  likely to be detected; results are reported as estimates with intervals, not as accept/reject on
  small effects.
- Pass rates per setup are reported with Wilson 95% intervals over runs, next to the paired estimate.

## Secondary and sensitivity analyses (all pre-stated)

1. pass+regression in place of pass for C1-C5.
2. Statement sensitivity: C1-C5 again without the tasks tagged `defers_texts`, `defers_behaviour` or
   `random_golden` (8 UVM-SystemC tasks), and separately without all tasks tagged `cites_uvm12` (9).
3. Pilot tasks (15) vs new tasks (36), and per library (UVM-SystemC, SystemC, CRAVE, FC4SC).
4. Pass@2 (passed in at least one seed) for shell and tools, B and C.
5. Monitor (A): nudge and stop rates, and pass rate of nudged runs.
6. Run conditions: turns, wall time, runs that hit the turn cap vs the time limit, per library.
7. Web-search query counts per run (A, B); agent program versions seen.

## Exclusions and audits

- Every run is leak-audited (`analysis/leak_audit_runs.py`, final rules, including the web-search
  query rule). A flagged run is excluded from every number and listed with its reason; the analysis is
  also reported with flagged runs counted as failures.
- Graded-diff check: a run whose change touches a test build file, a test driver or a golden log
  outside the hidden files is listed; if the change makes a graded test pass without a library change,
  the run counts as a failure.
- No other exclusion is allowed after the runs.
