"""Scripted agents for the harness sanity runs (no model).

  oracle: apply the reference change (base..gold, hidden tests included) to the workspace, then build
          and run the graded tests from inside the agent's sandbox with the agent's environment. This
          shows the sandbox and the per-task installs leave the task solvable.
  null:   change nothing. Grading must fail.

Run by the harness as  python -m scbench.scripted_agent <mode> <out_dir> <project> <test>...  under the
same sandbox profile and environment an agent gets. Writes <out_dir>/scripted.json.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from . import tools


def main(argv: list[str]) -> int:
    mode, out_dir, project, tests = argv[0], Path(argv[1]), argv[2], argv[3:]
    wt = Path.cwd()
    rec: dict = {"mode": mode, "project": project}
    t0 = time.time()
    if mode == "oracle":
        p = subprocess.run(["git", "apply", "--whitespace=nowarn", str(out_dir / "oracle.patch")],
                           cwd=wt, capture_output=True, text=True)
        rec["apply_rc"] = p.returncode
        rec["apply_err"] = p.stderr[-2000:]
        if p.returncode == 0:
            ws = tools.Workspace(str(wt), project, str(wt / "build-oracle"))
            res = [ws.run_cases(tests)] if ws.profile.kind == "cases" else [ws.run_test(t) for t in tests]
            rec["in_sandbox_passed"] = all(r.get("passed") for r in res)
            rec["in_sandbox"] = [{k: r.get(k) for k in ("passed", "stage", "total", "failed")} for r in res]
            if not rec["in_sandbox_passed"]:
                rec["in_sandbox_tail"] = [str(r)[-3000:] for r in res]
    rec["seconds"] = round(time.time() - t0, 1)
    (out_dir / "scripted.json").write_text(json.dumps(rec, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
