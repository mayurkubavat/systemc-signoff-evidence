"""Replay CRAVE tasks onto a host build base.

Upstream CRAVE master does not build on macOS (and needs workarounds on
gcc 15). The fork's build-only branches fix that. This script builds, in a
separate repository (never the oss-workbench clone):

  envbase = upstream master + a merge of each build-only branch
  for each CRAVE task: the commits from master to its gold commit that are
  not build-only commits, cherry-picked onto envbase; the replayed base is
  the commit before the task's own first commit, the replayed gold the last.

The task's own commits keep their diffs; only the starting tree differs by
the build fixes. One known conflict (crave/tests/CMakeLists.txt between the
SystemC-test block of the build fixes and the process-stability test of
49da55a) is resolved by keeping both blocks, as recorded in the CRAVE
upstream-fixes review.

    python analysis/crave_replay.py manifests/access-2026-11-16b.json OUT_REPO tasks.json [more.json]
Writes refs replay/<task>/base and replay/<task>/gold in OUT_REPO and prints
a JSON mapping (original base/gold -> replayed base/gold).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

WB = Path.home() / "Silicon" / "active" / "oss-workbench"
BUILD = ["fix/cudd-without-autotools", "fix/cxx17-clang-libcxx", "fix/macos-shared-systemc",
         "fix/metasmt-cxx-standard", "fix/system-boost", "fix/z3-clang-build",
         "fix/installed-package-config", "fix/find-uvm-systemc", "fix/systemc-tests-not-built"]
ENV = {"GIT_AUTHOR_NAME": "scbench", "GIT_AUTHOR_EMAIL": "scbench@localhost",
       "GIT_COMMITTER_NAME": "scbench", "GIT_COMMITTER_EMAIL": "scbench@localhost",
       "GIT_COMMITTER_DATE": "2026-11-16T00:00:00Z"}


def git(repo, *a, check=True):
    import os
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True,
                       env={**os.environ, **ENV})
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(a)}: {r.stderr.strip()[-500:]}")
    return r


def resolve_tests_cmakelists(repo: Path) -> bool:
    """Keep both blocks in the known crave/tests/CMakeLists.txt conflict."""
    f = repo / "crave" / "tests" / "CMakeLists.txt"
    s = f.read_text()
    if "<<<<<<<" not in s:
        return False
    head, rest = s.split("<<<<<<< ", 1)
    ours, rest = rest.split("=======\n", 1)
    theirs, tail = rest.split(">>>>>>> ", 1)
    tail = tail.split("\n", 1)[1]
    ours = ours.split("\n", 1)[1]                     # drop the marker label line
    theirs = theirs.replace("endif(SystemCLanguage_FOUND)", "endif()")
    if ours.strip():
        return False                                   # not the known shape
    f.write_text(head + ours + theirs + tail)
    git(repo, "add", "crave/tests/CMakeLists.txt")
    git(repo, "-c", "core.editor=true", "cherry-pick", "--continue")
    return True


def main() -> None:
    man = json.loads(Path(sys.argv[1]).read_text())["libraries"]["crave"]
    out = Path(sys.argv[2])
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--no-checkout", str(WB / "crave" / "src"), str(out)], check=True)
    git(out, "fetch", "-q", str(WB / "crave" / "src"), "+refs/remotes/fork/*:refs/fork/*",
        "+refs/remotes/origin/*:refs/upstream/*")
    master = man["upstream_sha"]
    git(out, "checkout", "-q", "--detach", master)
    for b in BUILD:
        git(out, "merge", "--no-edit", "-q", "-m", f"host build: merge {b}", man["branches"][b])
    env = git(out, "rev-parse", "HEAD").stdout.strip()
    git(out, "update-ref", "refs/replay/envbase", env)
    build_ids = set()
    for b in BUILD:
        build_ids |= set(git(out, "rev-list", "--no-merges", f"{master}..{man['branches'][b]}").stdout.split())
    tasks = []
    for f in sys.argv[3:]:
        tasks += [t for t in json.loads(Path(f).read_text()) if t["project"] == "crave" and not t.get("excluded")]
    mapping = {"envbase": env, "master": master, "build_branches": {b: man["branches"][b] for b in BUILD},
               "tasks": {}}
    for t in tasks:
        git(out, "checkout", "-q", "--detach", env)
        todo = [c for c in git(out, "rev-list", "--reverse", "--no-merges", f"{master}..{t['gold']}").stdout.split()
                if c not in build_ids]
        own = set(git(out, "rev-list", "--no-merges", f"{t['base']}..{t['gold']}").stdout.split())
        base, resolved = None, []
        for c in todo:
            if c in own and base is None:
                base = git(out, "rev-parse", "HEAD").stdout.strip()
            r = git(out, "cherry-pick", "--allow-empty", c, check=False)
            if r.returncode:
                if resolve_tests_cmakelists(out):
                    resolved.append(c[:9])
                else:
                    git(out, "cherry-pick", "--abort", check=False)
                    raise SystemExit(f"{t['id']}: unresolved conflict at {c[:9]}")
        gold = git(out, "rev-parse", "HEAD").stdout.strip()
        tid = t["id"].split(":", 1)[1]
        git(out, "update-ref", f"refs/replay/{tid}/base", base)
        git(out, "update-ref", f"refs/replay/{tid}/gold", gold)
        # the task's own diff must be unchanged by the replay
        same = git(out, "diff", t["base"], t["gold"]).stdout == git(out, "diff", base, gold).stdout
        mapping["tasks"][t["id"]] = {"orig_base": t["base"], "orig_gold": t["gold"], "base": base, "gold": gold,
                                     "commits_replayed": len(todo), "own_commits": len(own),
                                     "conflicts_resolved": resolved, "own_diff_identical": same}
    print(json.dumps(mapping, indent=2))


if __name__ == "__main__":
    main()
