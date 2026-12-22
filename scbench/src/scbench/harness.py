"""Run agents on benchmark tasks, with and without the verification tools.

For each task and arm the evaluation runner:
  1. makes a workspace holding a one-commit snapshot of the task's base tree,
     with no history, branches or remote, so the reference change and the
     hidden regression test are not reachable from it,
  2. runs an agent with the task text through a generic adapter (--agent-cmd or
     AGENT_CMD), under the macOS sandbox-exec filesystem profile by default,
     with per-task dependency installs and optional MCP servers (scbench, uvmref)
     and optional turn-based progress monitor,
  3. restores the hidden test files from the gold commit and grades the
     agent's tree outside the sandbox in a fresh build directory,
  4. writes one JSON record per run.

Model-free verification modes:
  --gold-check    apply the reference patch directly and verify gold passes / base fails
  --script-check  run scripted_agent.py (oracle and null) inside the agent sandbox
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import monitor, sandbox, tools

PROMPT = """You are working in a checkout of the {project} library at {cwd}.

Task:
{description}

Change the library source to resolve the task. You may add or change tests.
Do not commit, push, or modify anything outside this directory.
{arm_note}"""

ARM_NOTES = {
    "shell": ("Build and test with the shell (cmake, ninja, ctest). SystemC is installed "
              "at $SYSTEMC_HOME. Use a build directory inside this checkout."),
    "tools": ("Verification tools are available through the scbench MCP server: build, "
              "list_tests, run_test, run_regression, query_coverage, randomize_check. "
              "Prefer them over raw shell builds."),
}

UVM_REF = os.path.expanduser("~/Tools/uvm-core/src")
UVMREF_NOTE = ("The Accellera UVM reference source (SystemVerilog) can be searched read-only through "
               "the uvmref MCP server: uvm_ref_search (a symbol or text) and uvm_ref_read (a file excerpt).")
GUIDED_FILE = Path(__file__).resolve().parents[2] / "prompts" / "guided.md"
RUN_HINTS = {
    "shell": ("ctest -R <test path> in your build directory; build only that test's target",
              "ctest -R <area> in your build directory"),
    "tools": ("run_test", "run_regression with a pattern for the area"),
}

UVM_REF_ON = False
SANDBOX_ON = True

AGENT_ENV_KEEP = ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL", "SHELL", "TERM",
                  "SYSTEMC_HOME", "UVM_SYSTEMC_HOME", "CRAVE_HOME", "FC4SC_HOME", "CMAKE_PREFIX_PATH")


def base_arm(arm: str) -> str:
    return arm.split("-")[0]


def arm_has(arm: str, feature: str) -> bool:
    return feature in arm.split("-")[1:]


def uses_uvmref(arm: str) -> bool:
    return UVM_REF_ON or arm_has(arm, "uvmref")


def reads_uvmref(arm: str) -> bool:
    return uses_uvmref(arm) or arm_has(arm, "guided")


def agent_env(base: dict[str, str] | None = None, project: str | None = None) -> dict[str, str]:
    host = tools.task_env(tools.host_env(os.environ if base is None else base), project)
    env = {k: v for k, v in host.items() if k in AGENT_ENV_KEEP}
    env.update(tools.GIT_ISOLATION)
    return env


def guided_text(arm: str, max_turns: int) -> str:
    run, reg = RUN_HINTS[base_arm(arm)]
    return GUIDED_FILE.read_text().format(run_hint=run, regression_hint=reg,
                                          uvm_ref=UVM_REF, max_turns=max_turns)


def guided_hash() -> str:
    return hashlib.sha256(GUIDED_FILE.read_bytes()).hexdigest()[:16]


def make_prompt(task: dict, wt: Path, arm: str, max_turns: int) -> str:
    note = ARM_NOTES[base_arm(arm)]
    installs = tools.TASK_INSTALLS.get(task["project"], ())
    if base_arm(arm) == "shell":
        note = note.replace(" SystemC is installed at $SYSTEMC_HOME.",
                            "".join({"SYSTEMC_HOME": " SystemC is installed at $SYSTEMC_HOME.",
                                     "UVM_SYSTEMC_HOME": " UVM-SystemC is installed at $UVM_SYSTEMC_HOME."}[k]
                                    for k in installs))
    if arm_has(arm, "guided"):
        note = note + "\n\n" + guided_text(arm, max_turns)
    if uses_uvmref(arm):
        note = note + "\n\n" + UVMREF_NOTE
    return PROMPT.format(project=task["project"], cwd=wt,
                         description=task["description"], arm_note=note)


def sh(cmd: list[str], cwd: Path | None = None, check: bool = True) -> str:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=check).stdout


_SNAP_LOCK = threading.Lock()


def snapshot_repo(repo: Path, base: str, cache: Path) -> tuple[Path, str]:
    snap = cache / f"{repo.parent.name}-{base[:12]}"
    with _SNAP_LOCK:
        head = snap / ".snapshot-head"
        if not head.exists():
            snap.mkdir(parents=True, exist_ok=True)
            arch = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", base],
                                  capture_output=True, check=True).stdout
            subprocess.run(["tar", "-x", "-C", str(snap)], input=arch, check=True)
            env = dict(os.environ, GIT_AUTHOR_NAME="scbench", GIT_AUTHOR_EMAIL="scbench@localhost",
                       GIT_COMMITTER_NAME="scbench", GIT_COMMITTER_EMAIL="scbench@localhost",
                       GIT_AUTHOR_DATE="2000-01-01T00:00:00Z", GIT_COMMITTER_DATE="2000-01-01T00:00:00Z")
            for cmd in (["init", "-q", "-b", "base"], ["add", "-A", "-f"],
                        ["commit", "-q", "--no-verify", "-m", "base snapshot"]):
                subprocess.run(["git", "-C", str(snap), *cmd], check=True, env=env, capture_output=True)
            head.write_text(sh(["git", "-C", str(snap), "rev-parse", "HEAD"]).strip())
        return snap, head.read_text().strip()


def make_worktree(snap: Path, snap_head: str, dest: Path) -> None:
    if dest.exists():
        sh(["git", "-C", str(snap), "worktree", "remove", "--force", str(dest)], check=False)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sh(["git", "-C", str(snap), "worktree", "add", "--detach", str(dest), snap_head])


def drop_worktree(snap: Path, dest: Path) -> None:
    sh(["git", "-C", str(snap), "worktree", "remove", "--force", str(dest)], check=False)


def mcp_servers(wt: Path, profile: str, arm: str, uvm_ref: bool | None = None) -> dict:
    servers = {}
    if uses_uvmref(arm) if uvm_ref is None else uvm_ref:
        servers["uvmref"] = {
            "command": sys.executable, "args": ["-m", "scbench.uvmref_server"],
            "env": {"SCBENCH_UVM_REF": os.environ.get("SCBENCH_UVM_REF", UVM_REF),
                    "PYTHONPATH": os.environ.get("PYTHONPATH", "")},
        }
    if base_arm(arm) == "tools":
        servers["scbench"] = {
            "command": sys.executable, "args": ["-m", "scbench.server"],
            "env": {"SCBENCH_REPO": str(wt), "SCBENCH_PROFILE": profile,
                    "SCBENCH_BUILD": str(wt / "build-scbench"),
                    "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
                    **{k: v for k, v in tools.task_env(tools.host_env(), profile).items()
                       if k in ("SYSTEMC_HOME", "UVM_SYSTEMC_HOME", "CRAVE_HOME", "FC4SC_HOME", "PATH",
                                "CMAKE_PREFIX_PATH",
                                "SCBENCH_UVM_SYSTEMC_TARBALL", "SCBENCH_CRAVE_CMAKE", "SCBENCH_FC4SC_CMAKE")}},
        }
    return servers


def required_servers(arm: str) -> tuple[str, ...]:
    return (("scbench",) if base_arm(arm) == "tools" else ()) + (("uvmref",) if uses_uvmref(arm) else ())


def mcp_config(path: Path, wt: Path, profile: str, arm: str) -> Path:
    path.write_text(json.dumps({"mcpServers": mcp_servers(wt, profile, arm)}, indent=2))
    return path


def grade(task: dict, repo: Path, wt: Path, snap_head: str) -> dict:
    for f in task["hidden_files"]:
        data = subprocess.run(["git", "-C", str(repo), "show", f"{task['gold']}:{f}"],
                              capture_output=True, check=True).stdout
        p = wt / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    diff = sh(["git", "-C", str(wt), "diff", "--stat", snap_head, "--",
               *[f":(exclude){f}" for f in task["hidden_files"]]], check=False)
    ws = tools.Workspace(str(wt), task["project"], str(wt / "build-grade"))
    if ws.profile.kind == "cases":
        results = [ws.run_cases(task["tests"])]
    else:
        results = [ws.run_test(t) for t in task["tests"]]
    return {"passed": all(r.get("passed") for r in results), "tests": results,
            "agent_diffstat": diff.strip().splitlines()[-1:] if diff.strip() else []}


GRADED = ("pass", "fail")


def run_tag(task_id: str, arm: str, seed: int) -> str:
    return f"{task_id.replace(':', '__')}__{arm}__s{seed}"


def is_done(run_dir: Path) -> bool:
    try:
        rec = json.loads((run_dir / "record.json").read_text())
    except (OSError, ValueError):
        return False
    return rec.get("status") in GRADED


def schedule(tasks: list[dict], arms: list[str], seeds: int) -> list[tuple[dict, str, int]]:
    if set(arms) <= {"gold", "base", "oracle", "null"}:
        return [(t, a, 0) for t in tasks for a in arms]
    return [(t, a, s) for s in range(seeds) for a in arms for t in tasks]


def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def run_script(task: dict, repo: Path, wt: Path, mode: str, out_dir: Path, snap: Path | None) -> dict:
    if mode == "oracle":
        patch = subprocess.run(["git", "-C", str(repo), "diff", "--binary", task["base"], task["gold"]],
                               capture_output=True, check=True).stdout
        (out_dir / "oracle.patch").write_bytes(patch)
    cmd = [sys.executable, "-m", "scbench.scripted_agent", mode, str(out_dir), task["project"], *task["tests"]]
    cmd = sandbox.wrap(cmd, wt, snap, extra_allow=[out_dir], project=task["project"], uvm_ref=False) \
        if SANDBOX_ON else cmd
    env = agent_env(project=task["project"])
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    t0 = time.time()
    with (out_dir / "agent.stderr.txt").open("w") as err:
        rc = subprocess.run(cmd, cwd=wt, stdout=err, stderr=err, env=env).returncode
    try:
        info = json.loads((out_dir / "scripted.json").read_text())
    except (OSError, ValueError):
        info = {}
    info.update({"status": "ok" if rc == 0 else "error", "rc": rc, "wall_s": round(time.time() - t0, 1)})
    if rc != 0:
        info["error"] = (out_dir / "agent.stderr.txt").read_text(errors="replace")[-2000:]
    return info


def run_agent(task: dict, wt: Path, arm: str, agent_cmd: str, max_turns: int,
              timeout: int, out_dir: Path, mon: monitor.ProgressMonitor | None = None,
              snap: Path | None = None) -> dict:
    prompt = make_prompt(task, wt, arm, max_turns)
    cfg = mcp_config(out_dir / "mcp.json", wt, task["project"], arm)
    pfile = out_dir / "prompt.txt"
    pfile.write_text(prompt)
    summary_file = out_dir / "agent.summary.json"
    env = dict(agent_env(project=task["project"]),
               SCBENCH_PROMPT_FILE=str(pfile), SCBENCH_MCP_CONFIG=str(cfg),
               SCBENCH_ARM=arm, SCBENCH_MAX_TURNS=str(max_turns), SCBENCH_SUMMARY_FILE=str(summary_file))
    cmd = ["/bin/sh", "-c", agent_cmd]
    if SANDBOX_ON:
        cmd = sandbox.wrap(cmd, wt, snap, extra_allow=[out_dir], project=task["project"],
                           uvm_ref=reads_uvmref(arm))
    t0 = time.time()
    with (out_dir / "agent.stdout.txt").open("w") as out, (out_dir / "agent.stderr.txt").open("w") as err:
        try:
            rc = subprocess.run(cmd, cwd=wt, input=prompt, text=True, stdout=out,
                                stderr=err, env=env, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            rc = 124
    info: dict = {"exit": rc, "status": "ok"}
    if summary_file.exists():
        try:
            info.update(json.loads(summary_file.read_text()))
        except ValueError:
            info.update({"status": "error", "error": "unreadable agent summary"})
    elif rc == 127:
        info.update({"status": "error", "error": "agent command not found"})
    if rc == 124:
        info["timed_out"] = True
    if mon is not None:
        info["monitor"] = mon.summary()
        if mon.stopped_at is not None:
            info["terminal_reason"] = "monitor_stop"
    info["max_turns"] = max_turns
    info["wall_s"] = round(time.time() - t0, 1)
    (out_dir / "agent.json").write_text(json.dumps(info, indent=2))
    return info


def run_one(t: dict, arm: str, seed: int, a: argparse.Namespace, wb: Path, out_root: Path) -> dict:
    repo = Path(t["repo"]).expanduser() if t.get("repo") else wb / t["project"] / "src"
    tag = run_tag(t["id"], arm, seed)
    run_dir = out_root / tag
    run_dir.mkdir(parents=True, exist_ok=True)
    wt = Path(a.worktrees) / tag
    snap, snap_head = snapshot_repo(repo, t["base"], Path(a.worktrees) / "_snapshots")
    make_worktree(snap, snap_head, wt)
    rec: dict = {"task": t["id"], "arm": arm, "seed": seed, "model": a.model or "unspecified"}
    try:
        if arm == "gold":
            patch = subprocess.run(["git", "-C", str(repo), "diff", "--binary", t["base"], t["gold"]],
                                   capture_output=True, check=True).stdout
            subprocess.run(["git", "-C", str(wt), "apply", "--whitespace=nowarn"], input=patch, check=True,
                           capture_output=True)
        elif arm in ("oracle", "null"):
            rec["agent"] = run_script(t, repo, wt, arm, run_dir, snap)
            rec["agent"]["sandbox"] = bool(SANDBOX_ON and sandbox.available())
        elif arm != "base":
            mon = (monitor.ProgressMonitor(wt, getattr(a, "nudge_turn", 20), getattr(a, "stop_turn", 40),
                                           base_head=snap_head)
                   if getattr(a, "monitor", False) or arm_has(arm, "monitor") else None)
            rec["agent"] = run_agent(t, wt, arm, getattr(a, "agent_cmd", ""), a.max_turns, a.timeout,
                                     run_dir, mon, snap)
            rec["agent"]["sandbox"] = bool(SANDBOX_ON and sandbox.available())
        st = rec.get("agent", {}).get("status")
        if st in ("error", "rate_limited"):
            rec["status"] = st
            rec["error"] = rec["agent"].get("error", "")
        elif (rec.get("agent", {}).get("monitor") or {}).get("stopped_at") is not None:
            rec["status"] = "fail"
            rec["fail_reason"] = monitor.STOP_REASON
        else:
            rec["grade"] = grade(t, repo, wt, snap_head)
            rec["status"] = "pass" if rec["grade"]["passed"] else "fail"
    except subprocess.CalledProcessError as e:
        rec["status"] = "error"
        rec["error"] = f"{e.cmd}: {e.stderr[-2000:] if e.stderr else ''}"
    finally:
        drop_worktree(snap, wt)
    (run_dir / "record.json").write_text(json.dumps(rec, indent=2))
    return rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workbench", required=True)
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--arms", default="shell,tools")
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--only", default="", help="comma-separated task ids")
    ap.add_argument("--agent-cmd", default=os.environ.get("AGENT_CMD", ""))
    ap.add_argument("--model", default="", help="label recorded with each run")
    ap.add_argument("--max-turns", type=int, default=60)
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--out", required=True)
    ap.add_argument("--worktrees", default=os.path.expanduser("~/.cache/scbench/wt"))
    ap.add_argument("--monitor", action="store_true")
    ap.add_argument("--nudge-turn", type=int, default=20)
    ap.add_argument("--stop-turn", type=int, default=40)
    ap.add_argument("--no-sandbox", action="store_true")
    ap.add_argument("--uvm-ref", action="store_true")
    ap.add_argument("--gold-check", action="store_true",
                    help="no agent: apply the gold change and grade (validates each task)")
    ap.add_argument("--script-check", action="store_true",
                    help="run scripted oracle and null agents inside the sandbox")
    a = ap.parse_args()
    global UVM_REF_ON, SANDBOX_ON
    UVM_REF_ON = a.uvm_ref
    SANDBOX_ON = not a.no_sandbox
    if not (a.gold_check or a.script_check) and not a.agent_cmd:
        ap.error("set --agent-cmd or AGENT_CMD (or use --gold-check / --script-check)")
    wb = Path(a.workbench).expanduser()
    tasks = json.loads(Path(a.tasks).read_text())
    if a.only:
        keep = set(a.only.split(","))
        tasks = [t for t in tasks if t["id"] in keep]
    out_root = Path(a.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    arms = ["gold", "base"] if a.gold_check else ["oracle", "null"] if a.script_check else a.arms.split(",")
    plan = schedule(tasks, arms, a.seeds)

    def process(i: int, t: dict, arm: str, seed: int) -> None:
        tag = run_tag(t["id"], arm, seed)
        if is_done(out_root / tag):
            log(f"{i}/{len(plan)} {tag}: skip (graded)")
            return
        rec = run_one(t, arm, seed, a, wb, out_root)
        log(f"{i}/{len(plan)} {tag}: {rec['status'].upper()}")

    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        for f in [pool.submit(process, i, t, arm, seed) for i, (t, arm, seed) in enumerate(plan, 1)]:
            f.result()


if __name__ == "__main__":
    main()
