# Re-audit of the AGENT pilot transcripts (2026-11-16)

Run with analysis/leak_audit_runs.py after the Access-grid leak (reads outside the run's own workspace). Rules: a run is flagged for gold SHAs, fork branch names, reads of the fork clones, ~/Silicon task/run files, the replay repository, the harness cache or other runs' worktrees, fetches of the fork repositories, lines of the reference change's commit messages that are not in the statement, and lines of hidden test files that appear nowhere in the base tree. Info only: git commands in the agent's own one-commit snapshot, fetches of upstream (which has no task's fix), hidden test names alone (derivable from the statement or folder numbering), the agent's own agent CLI session folder.

| Arm | Runs | Flagged | Flagged passes | Flagged runs |
| --- | ---: | ---: | ---: | --- |
| C (pilot) | 14 | 0 | 0 |  |
| A (pilot, first harness, superseded) | 90 | 49 | 16 | 49 runs, see results/baseline-model-a-leaky-harness/leak-audit.json |
| A (pilot, isolated rerun, reported) | 90 | 2 | 0 | uvm-systemc__resource-pool-spell-check__tools__s2 (fail), uvm-systemc__uvm-heartbeat__tools__s0 (fail) |
| B (pilot, reported) | 90 | 0 | 0 |  |
| A guided (first harness, superseded) | 30 | 6 | 2 | 6 runs, see results/guided-model-a-leaky-harness/leak-audit.json |
| A guided (isolated, reported) | 30 | 0 | 0 |  |
| B guided (reported) | 30 | 0 | 0 |  |

Conclusion: in the arms reported in the AGENT paper and the SSRN copy (A isolated rerun, A guided isolated, B, B guided, C), 2 runs are flagged, both in A's isolated tools arm and both failed: they read other runs' worktrees of the same task (guided arms running at the same time) and the harness runs folder. No reported pass depended on a leak. The flagged runs of the first harness (baseline-model-a-leaky-harness, guided-model-a-leaky-harness) were already superseded by the isolated reruns.

## Rule changes (2026-11-16)

- Hidden test names alone moved to info: names already in the base tree or the statement were flagged before (e.g. 20compare_mismatch exists at base; 04algorithmic_comparator follows 01-03).
- Hidden-test content lines count only if they appear nowhere in the base tree (license headers were flagged before).
- Commit-subject lines that are also the task statement's title do not count.
- refs/heads/ alone does not count (the snapshot's own branch); fork branch names and refs/remotes/ do.
- Fetches of the upstream repositories are info; fetches of the fork are leaks.
- The agent's own agent CLI session folder (persisted tool output) is not a read outside the workspace.
- Re-check of the 9 B runs flagged by the earlier rule in the Access grid: none of those 9 flags stands under these rules (test names derivable or present at base). With the added path checks, 5 other B runs are flagged for reading the dev-head source tree left by the suite build (~/.cache/scbench/access-b-tree/crave), 2 of them passes (if-then-else-integer-operands, logical-operators-on-integers, shell, seed 0). All Access runs before the sandbox (164) are excluded from the paper and kept as pre-sandbox.

## Addendum: installed builds of the task's own library (2026-11-17)

The agents' environment pointed at installed builds of the libraries (UVM_SYSTEMC_HOME, SYSTEMC_HOME),
built from the development branch, which contains the reference changes. A new rule flags reads of a
header of the installed task library (a path under its include/ folder; passing the prefix to cmake is
not a read). Pilot arms reported in the AGENT paper: C 0/14, A isolated 1/90 (uvm-heartbeat tools s0,
the run already flagged above, failed), A guided isolated 0/30, B 0/90, B guided 0/30. No reported pass
depended on it. The Access harness now exposes only the installs a task needs and never the task's own
library (see harness.task_installs).
