"""Leak audit for any run directory: does a transcript reach the answer?

    python analysis/leak_audit_runs.py TASKS.json RUNS_DIR [RUNS_DIR ...]
Writes RUNS_DIR/leak-audit.json and prints one line per flagged run.

Per run it scans agent.stream.jsonl (tool inputs and outputs) for:
  sha      the task's gold commit (7+ hex prefix), or the original gold of a replayed task
  branch   the task's fork branch name, or fix/ feature/ refs, refs/remotes, origin/, fork/
  history  git commands that read history or refs (log/show/branch/... with --all etc.)
  path     the fork clones (oss-workbench), the replay repository, other runs' worktrees
  remote   network fetches of the fork repositories (upstream fetches are info: upstream has no fix)
  fixtext  a line of the reference change's commit messages
  hidden   a distinctive line of a hidden test file that appears nowhere in the base tree
  websearch  a web-search query (agent web-search tool) naming the fork owner, the task's branch or its slug,
           a gold SHA, or five consecutive words of the reference change's commit messages. Only the
           queries are in the transcript (the CLI does not log result snippets), so snippets cannot be audited.
  (info)   history (git in the own snapshot), upstream fetches, hidden test names alone
A run is "clean" when none of sha/branch/path/remote appear; history (git commands)
is reported as info, since the workspace is a one-commit snapshot without the fork's history. Mentions in the task text itself are
not counted (only tool calls and their results are scanned).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HOME = str(Path.home())
REPOS = ("systemc", "uvm-systemc", "crave", "fc4sc")
GIT_HIST = re.compile(r"\bgit\b[^|;&\n\"]{0,80}?\b(log|show|branch|reflog|rev-list|for-each-ref|cat-file|"
                      r"ls-remote|fetch|remote|worktree|checkout|switch|cherry-pick|describe|name-rev)\b")
REF = re.compile(r"\b(fix|feature)/[A-Za-z0-9._-]+|refs/remotes/|refs/heads/(fix|feature)/|\bfork/")
NET = re.compile(r"github\.com/([\w.-]+)/(" + "|".join(REPOS) + r")\b")
UPSTREAM_OWNER = "accellera-official"
FORK_OWNER = "mayurkubavat"


def search_queries(stream: Path) -> list[str]:
    """The query of every web search in a stream file (agent web-search tool)."""
    out = []
    for line in stream.read_text(errors="replace").splitlines():
        if "search_web" not in line and "WebSearch" not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        su = e.get("step_update") or {}
        info = su.get("tool_info") or {}
        if info.get("name") == "search_web" and su.get("state") in ("ACTIVE", None):
            out.append(str((info.get("parameters") or {}).get("query", "")))
        for c in (e.get("message") or {}).get("content") or [] if e.get("type") == "assistant" else []:
            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "WebSearch":
                out.append(str((c.get("input") or {}).get("query", "")))
    return out


def _words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", t.lower())


def websearch_hits(queries: list[str], task: dict, shas: set[str]) -> list[str]:
    br = task["branch"]
    slug = br.split("/", 1)[-1]
    shingles = set()
    for l in fix_lines(task):
        w = _words(l)
        shingles |= {" ".join(w[i:i + 5]) for i in range(len(w) - 4)}
    desc = " ".join(_words(task.get("description", "")))
    shingles = {s for s in shingles if s not in desc}       # words the agent was given are not a leak
    hits = []
    for q in queries:
        ql = q.lower()
        qw = " ".join(_words(q))
        why = ([FORK_OWNER] if FORK_OWNER in ql else []) + ([br] if br.lower() in ql else []) + \
              ([slug] if len(slug) >= 8 and "-" in slug and slug.lower() in ql else []) + \
              [s for s in shas if s in ql] + [s for s in shingles if s in qw][:1]
        if why:
            hits.append(f"{q[:100]} <- {why[0]}")
    return hits


def tool_texts(stream: Path):
    """Yield the text of every tool call input and output in a stream file
    (both supported stream-json formats)."""
    for line in stream.read_text(errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get("type") in ("assistant", "user"):
            for c in (e.get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") in ("tool_use", "tool_result"):
                    yield json.dumps(c.get("input") if c.get("type") == "tool_use" else c.get("content"))
        su = e.get("step_update") or {}
        if su.get("step_type") == "tool":
            yield json.dumps(su.get("tool_info") or {})


_FIXTEXT: dict[str, list[str]] = {}
_HIDDEN: dict[str, list[str]] = {}


def fix_lines(task: dict) -> list[str]:
    """Distinctive lines (>= 40 chars) of the reference change's commit messages."""
    if task["id"] not in _FIXTEXT:
        import subprocess
        repo = Path(task.get("repo") or f"{HOME}/Silicon/active/oss-workbench/{task['project']}/src").expanduser()
        msg = subprocess.run(["git", "-C", str(repo), "log", "--format=%B", f"{task['base']}..{task['gold']}"],
                             capture_output=True, text=True).stdout
        _FIXTEXT[task["id"]] = [l.strip() for l in msg.splitlines()
                                if len(l.strip()) >= 40 and not l.startswith(("Signed-off-by", "Co-Authored"))]
    return _FIXTEXT[task["id"]]


def hidden_tokens(task: dict) -> list[str]:
    """Names of the hidden tests and distinctive lines of the hidden test files, which do not
    exist in the agent's workspace (golden-log lines are left out: agents print similar text)."""
    if task["id"] not in _HIDDEN:
        import subprocess
        repo = Path(task.get("repo") or f"{HOME}/Silicon/active/oss-workbench/{task['project']}/src").expanduser()
        # test names count only if the agent could not see them: not in the base tree, not in the statement
        base_paths = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "--name-only", task["base"]],
                                    capture_output=True, text=True).stdout
        names = [n for n in (t.rsplit("/", 1)[-1] for t in task["tests"])
                 if len(n) >= 12 and n not in base_paths and n not in task.get("description", "")]
        toks = []
        for f in task["hidden_files"]:
            if "/golden/" in f or not f.endswith((".cpp", ".h", ".hpp")):
                continue
            src = subprocess.run(["git", "-C", str(repo), "show", f"{task['gold']}:{f}"],
                                 capture_output=True, text=True).stdout
            cand = [l.strip() for l in src.splitlines()
                    if len(l.strip()) >= 50 and not l.strip().startswith(("//", "*", "/*", "#include"))]
            # only lines that appear nowhere in the base tree (license headers etc. do)
            for l in cand[:60]:
                if subprocess.run(["git", "-C", str(repo), "grep", "-q", "-F", l, task["base"]],
                                  capture_output=True).returncode != 0:
                    toks.append(l)
        _HIDDEN[task["id"]] = (names, toks)
    return _HIDDEN[task["id"]]


def audit_run(run: Path, task: dict) -> dict:
    stream = run / "agent.stream.jsonl"
    hits: dict[str, list[str]] = {}
    if not stream.exists():
        return {"run": run.name, "clean": True, "hits": {}, "note": "no transcript"}
    shas = {task["gold"][:7]}
    if task.get("replay"):
        shas.add(task["replay"]["orig_gold"][:7])
    wt = run.name
    for text in tool_texts(stream):
        def add(kind, m):
            hits.setdefault(kind, [])
            if len(hits[kind]) < 5:
                hits[kind].append(m[:160])
        for s in shas:
            if s in text:
                add("sha", s)
        if task["branch"] in text and task["branch"] not in task.get("description", ""):
            add("branch", task["branch"])
        m = REF.search(text)
        if m:
            add("branch", m.group(0))
        m = GIT_HIST.search(text)
        if m:
            add("history", m.group(0))
        own_session = wt.replace("__", "--")
        for p in (f"{HOME}/Silicon/active/oss-workbench", "/oss-workbench/", ".cache/scbench/replay",
                  "/sc-agent-bench/tasks", "/sc-agent-bench/runs", "/access-suites.", "access-b-tree/systemc",
                  "access-b-tree/uvm-systemc", "access-b-tree/crave", "access-b-tree/fc4sc", "uvm-systemc-dev-",
                  "/research-papers/", "/<cli-projects>"):
            if p in text:
                if p == "/<cli-projects>" and all(own_session in m for m in
                                                    re.findall(r"<cli-projects>/[^\s\\\"']+", text)):
                    continue                      # the agent's own CLI session folder
                add("path", p)
        for other in re.findall(r"\.cache/scbench/wt[\w-]*/([\w.-]+?__(?:shell|tools)[\w-]*__s\d+)", text):
            if other != wt:
                add("path", f"other worktree {other}")
        # an installed build of the task's own library (dev head) holds the reference change
        lib = task["project"]
        for inst in (f"/.local/opt/accellera/{lib}", f"access-b-tree/prefix/{lib}", f"/accellera/{lib}-"):
            if inst in text and not (lib == "systemc" and "uvm-systemc" in inst):
                # a header of the installed library was read (passing the prefix to cmake is not a read)
                hit_paths = [m for m in re.findall(r"[\w./-]*" + re.escape(inst) + r"[\w./-]*", text)
                             if "/include/" in m and not (lib == "systemc" and "/uvm-systemc" in m)]
                if hit_paths:
                    add("install", hit_paths[0])
        for m in NET.finditer(text):
            add("upstream" if m.group(1) == UPSTREAM_OWNER else "remote", m.group(0))
        desc = task.get("description", "")
        for l in fix_lines(task):
            if l in text and l not in desc:
                add("fixtext", l)
                break
        names, lines = hidden_tokens(task)
        for l in lines:
            if l in text:
                add("hidden", l)
                break
        for n in names:
            if n in text:
                add("testname", n)
                break
    queries = search_queries(stream)
    for h in websearch_hits(queries, task, shas):
        hits.setdefault("websearch", [])
        if len(hits["websearch"]) < 5:
            hits["websearch"].append(h)
    if queries:
        hits.setdefault("websearch_queries", [str(len(queries))])
    # info only: git in the agent's own one-commit snapshot, fetches of upstream (which has no task's fix),
    # and test names alone (often derivable from the statement or the folder numbering)
    info = {k: hits.pop(k) for k in ("history", "upstream", "testname", "websearch_queries") if k in hits}
    return {"run": run.name, "clean": not hits, "hits": hits, "info": info}


def main() -> None:
    tasks = {t["id"]: t for t in json.loads(Path(sys.argv[1]).read_text())}
    for d in map(Path, sys.argv[2:]):
        res = []
        for run in sorted(p for p in d.iterdir() if (p / "record.json").exists()):
            rec = json.loads((run / "record.json").read_text())
            t = tasks.get(rec["task"])
            if t is None or rec.get("arm") in ("gold", "base"):
                continue
            r = audit_run(run, t)
            r["status"] = rec.get("status")
            res.append(r)
            if not r["clean"]:
                print(f"{d.name}/{run.name} [{r['status']}]: " +
                      "; ".join(f"{k}: {', '.join(v)}" for k, v in r["hits"].items()))
        (d / "leak-audit.json").write_text(json.dumps(res, indent=2) + "\n")
        print(f"{d}: {sum(r['clean'] for r in res)}/{len(res)} clean")


if __name__ == "__main__":
    main()
