# scbench: maintenance benchmark, MCP verification servers, and sandboxed evaluation runner

SCBench evaluates coding agents on real maintenance tasks mined from open
Accellera SystemC verification libraries (SystemC, UVM-SystemC, CRAVE, and
FC4SC), comparing raw shell access (`cmake`, `ninja`, `ctest`) against typed
Model Context Protocol (MCP) verification wrappers (`scbench`), read-only IEEE
1800.2 UVM reference search (`uvmref`), and a turn-based progress monitor.

Version **2.0.0** retains all **15-task pilot** artifacts from v1.2.0 and adds
the frozen **51-task benchmark** (147 hidden graded tests), macOS `sandbox-exec`
filesystem isolation, scripted `oracle`/`null` sanity agents, pre-sandbox
disclosure runs, and 336 sandboxed runs.

## Layout

| Path | What it is |
| --- | --- |
| `tasks/jss-51.json`, `tasks/access-v1.json` | Frozen 51-task benchmark (SystemC 1, UVM-SystemC 30, CRAVE 11, FC4SC 9; SHA-256 `b9086cc5...`). |
| `tasks/access-v1.sensitivity.json` | Pre-registered statement-sensitivity tags for UVM-1.2 reference-citing tasks (SHA-256 `3dc77ded...`). |
| `tasks/crave-replay-mapping.json` | Mapping from original CRAVE fork commits to commits replayed onto portable host build base `b0cd1fd` (`analysis/crave_replay.py`). |
| `tasks/hidden-51/` | All 121 hidden test and golden-log files across the 51 tasks, restored outside the sandbox only during grading. |
| `tasks/pilot.json`, `tasks/hidden/` | Preserved v1.2.0 15-task pilot definitions and hidden regression tests. |
| `src/scbench/tools.py`, `server.py`, `parse.py` | Verification wrappers and `scbench` MCP server (`build`, `list_tests`, `run_test`, `run_regression`, `query_coverage`, `randomize_check`) plus per-task `TASK_INSTALLS` environment filtering. |
| `src/scbench/uvmref.py`, `uvmref_server.py` | Read-only bounded symbol and text search (`uvm_ref_search`, `uvm_ref_read`) over Accellera UVM SystemVerilog reference headers. |
| `src/scbench/sandbox.py` | macOS `sandbox-exec` profile denying file-content reads of local clones, task definitions, runner caches, and non-dependency library installs. |
| `src/scbench/monitor.py` | Turn-based stall monitor (turn-20 prompt and turn-40 stop when no tracked source edit has occurred outside CMake build trees). |
| `src/scbench/scripted_agent.py` | Model-free `oracle` (applies reference patch inside sandbox) and `null` (leaves worktree unedited) sanity agents. |
| `src/scbench/harness.py` | Generic `AGENT_CMD` evaluation runner supporting one-commit base snapshots, `--script-check`, `--gold-check`, `--uvm-ref`, `--monitor`, and `sandbox-exec` wrapping. |
| `analysis/` | `crave_replay.py`, `leak_audit_runs.py`, `GRID_PLAN_reduced.md`, `grid-reduced-runs.json`, plus v1.2.0 `summarize_pilot.py` and `edit_descriptions.py`. |
| `results/jss-51/` | 51-task records: `sanity-oracle-null/` (102 runs), `sandboxed-model-a/` (102 runs), `sandboxed-model-b/` (234 runs), `sandboxed-model-c/` (quota-probe log, 0 graded runs), `presandbox-model-{a,b}/` (169 runs excluded from reported metrics; see `PRESANDBOX.md`), `tool-output-stats.json` (per-run tool output byte volume and truncation counts across the 315 graded runs), and `oracle-fidelity-77.json` (7-bucket audit of all 77 sandboxed UVM-SystemC golden-log failures). |
| `results/baseline-model-*`, `results/guided-model-*` | Preserved v1.2.0 15-task pilot run records, command logs, and corrected summaries. |

## Reproducing CRAVE replay, sandbox sanity checks, and unit tests

With the four forks cloned at `<workbench>/<library>/src`, SystemC and
UVM-SystemC installed (`SYSTEMC_HOME`, `UVM_SYSTEMC_HOME`), Python 3.10+, and
[uv](https://docs.astral.sh/uv/):

```bash
cd scbench
# 1. Run the runner, parser, isolation, UVM-ref, monitor, and sandbox unit tests
uv run --extra dev pytest -q

# 2. Replay the 11 CRAVE tasks onto the portable host build base (~/.cache/scbench/replay/crave/src)
uv run python analysis/crave_replay.py ../manifests/access-2026-11-16b.json \
    ~/.cache/scbench/replay/crave/src tasks/jss-51.json

# 3. Verify all 51 tasks inside the sandbox with model-free oracle (51/51 pass) and null (0/51 pass) agents
uv run python -m scbench.harness --workbench <workbench> --tasks tasks/jss-51.json \
    --script-check --out runs/sanity-check

# 4. Run an external agent via AGENT_CMD
AGENT_CMD="<your agent command>" uv run python -m scbench.harness \
    --workbench <workbench> --tasks tasks/jss-51.json --arms shell,tools --seeds 2 \
    --model <label> --out runs/my-eval --jobs 2
```

## License

Apache License 2.0, as for the rest of the repository.
