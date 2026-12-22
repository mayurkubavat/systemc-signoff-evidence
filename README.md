# systemc-signoff-evidence

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24267897.svg)](https://doi.org/10.5281/zenodo.24267897)

Sign-off audit reports, measurement scripts, the 15-task and 51-task **SCBench**
benchmarks, the sandboxed evaluation runner, and scrubbed per-run evaluation
records across four open Accellera SystemC verification libraries: **SystemC**
(IEEE Std 1666-2023), **UVM-SystemC**, **CRAVE**, and **FC4SC**.

Version **2.0.0** preserves every file and path from version **1.2.0** (the
58-branch sign-off audit and 15-task SCBench pilot) and adds the expanded
**97-branch sign-off audit** and **51-task sandboxed evaluation** (336 sandboxed
runs, 102 scripted oracle/null sanity runs, and 169 pre-sandbox runs retained
for leak-audit disclosure). All evaluated models are identified strictly by
neutral labels (`Model A`, `Model B`, `Model C`).

## Contents

| Path | What it is |
| --- | --- |
| `manifests/access-2026-11-16b.json` | Pinned 97-branch snapshot manifest across SystemC (5), UVM-SystemC (46), CRAVE (25), and FC4SC (21). |
| `manifests/access-2026-11-16b.frozen.json` | Frozen 51-task study manifest pinning the snapshot, task-set SHA-256, and runner commit. |
| `manifests/access-2026-11-16b.amend1.json` | Hash-linked manifest amendment pinning the sandboxed evaluation runner `src/` tree (`87baa39`) and `sandbox-exec` profile digests. |
| `audit/<library>/<topic>/review.md` | Independent review reports across all 44 review topics (30 from v1.2.0 plus 14 added in v2.0.0), with recorded fail-then-pass proof logs where kept. |
| `analysis/audit_findings.json`, `analysis/audit_findings_access.json` | Severity-coded review metadata and all 50 high/medium findings (9 high, 41 medium; 46 fixed) across the 44 topics. |
| `analysis/proofbar_access.py` | Read-only git measurement over the 97-branch manifest (own-diff and vs-upstream tests, golden-log folders, lizard CCN, review coverage). Produces `data/proofbar-97.{json,md}`. |
| `data/proofbar-97.{json,md}` | Computed 97-branch sign-off metrics and summary report. |
| `data/suites-macos.json`, `data/suites-linux.json` | Full CTest regression results at the frozen library heads on macOS (arm64 Apple clang 21) and Linux (x86_64 GCC 15.2). |
| `data/branches.tsv`, `data/proofbar.{json,md}`, `data/recount.{json,md}`, `data/suite_cost.json` | Preserved v1.2.0 58-branch manifest and sign-off outputs (`analysis/proofbar.py`, `recount.py`, `suite_cost.py`). |
| `scbench/` | SCBench benchmark tasks (`tasks/pilot.json` [15 tasks] and `tasks/jss-51.json` / `tasks/access-v1.json` [51 tasks]), hidden graded tests, `scbench` and `uvmref` MCP servers, `sandbox-exec` evaluation runner, and scrubbed run records (see `scbench/README.md`). |

## Public library forks

All 97 measured `fix/*` and `feature/*` branches reside in these four public forks:

- UVM-SystemC (46 branches in v2.0.0; 36 in v1.2.0): https://github.com/mayurkubavat/uvm-systemc
- CRAVE (25 branches in v2.0.0; 12 in v1.2.0): https://github.com/mayurkubavat/crave
- FC4SC (21 branches in v2.0.0; 8 in v1.2.0): https://github.com/mayurkubavat/fc4sc
- SystemC (5 branches in v2.0.0; 2 in v1.2.0): https://github.com/mayurkubavat/systemc

`manifests/access-2026-11-16b.json` (97 branches) and `data/branches.tsv` (58
branches) pin every branch to the exact commit SHA measured.

## Reproducing the 97-branch sign-off audit (v2.0.0)

1. Clone each fork into `<workbench>/<library>/src` (`uvm-systemc`, `crave`,
   `fc4sc`, `systemc`) with the upstream Accellera repository as `origin` and
   the public fork as `fork` (`git fetch fork`).
2. Copy `audit/<library>/` to `<workbench>/<library>/.audit/`.
3. With Python 3.10+ and [uv](https://docs.astral.sh/uv/), run:

   ```bash
   PBP_WORKBENCH=<workbench> uv run --with lizard python analysis/proofbar_access.py \
       manifests/access-2026-11-16b.json data/repro-97
   ```

   Compare `data/repro-97/proofbar-access.json` against `data/proofbar-97.json`.
   To reproduce the earlier 58-branch v1.2.0 numbers, run `analysis/recount.py`
   and `analysis/proofbar.py` against `data/branches.tsv`.

## License

Apache License 2.0, see `LICENSE`.
