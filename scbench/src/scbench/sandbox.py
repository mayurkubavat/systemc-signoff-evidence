"""Filesystem sandbox for agent runs (macOS sandbox-exec).

The agent, its shell, its builds and its MCP servers run under a profile that
denies reads of everything that could hold an answer: the fork clones and
other local work (~/Silicon), the runner cache (replay repository, other
runs' worktrees and snapshots, dev-head source trees), CLI session state
folders (configured via SCBENCH_SANDBOX_DENY), temp build trees of suite runs,
and standard user document folders. Exceptions are allowed back: the run's own
worktree, its one-commit snapshot, its isolated agent home and optional auth
files (SCBENCH_SANDBOX_AUTH), the permitted task install prefixes, and the
runner package (for the MCP servers). Writes are not restricted. The grader
runs outside the sandbox.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

HOME = Path.home()

DENY = [
    HOME / "Silicon",
    HOME / ".cache" / "scbench",
    HOME / "Downloads",
    HOME / "Documents",
    HOME / "Desktop",
    HOME / "Archive",
    HOME / "Tools",            # only the UVM reference is allowed back (UVM_REF)
    HOME / ".local" / "opt" / "accellera",   # dev-head installs; a task's dependencies are allowed back
]
DENY_REGEX = [r"/access-suites\.[A-Za-z0-9]+(/|$)"]

PKG = Path(__file__).resolve().parents[1]
VENV = Path(sys.prefix).resolve()
UVM_REF = HOME / "Tools" / "uvm-core"


def _extra_paths(var: str) -> list[Path]:
    raw = os.environ.get(var, "")
    return [Path(p).expanduser() for p in raw.split(os.pathsep) if p]


def available() -> bool:
    return sys.platform == "darwin" and shutil.which("sandbox-exec") is not None


def _q(p) -> str:
    return '"' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _real(p) -> Path:
    return Path(os.path.realpath(os.path.expanduser(str(p))))


def profile(wt: Path, snap: Path | None = None, home: Path | None = None,
            extra_allow: list[Path] | None = None, project: str | None = None,
            uvm_ref: bool = True) -> str:
    """uvm_ref: allow the UVM reference source back (only setups that offer it)."""
    allow = [_real(wt)] + ([_real(snap)] if snap else []) + ([_real(home)] if home else [])
    allow += [PKG, VENV] + ([_real(UVM_REF)] if uvm_ref else [])
    allow += [_real(p) for p in (extra_allow or [])]
    from .tools import TASK_INSTALLS, task_env
    keys = (TASK_INSTALLS.get(project, ()) if project else
            ("SYSTEMC_HOME", "UVM_SYSTEMC_HOME", "CRAVE_HOME", "FC4SC_HOME")) + (("SCBENCH_UVM_REF",) if uvm_ref else ())
    for k in keys:
        if os.environ.get(k):
            allow.append(_real(os.environ[k]))
    for p in task_env(dict(os.environ), project).get("CMAKE_PREFIX_PATH", "").split(os.pathsep):
        if p:
            allow.append(_real(p))
    deny_list = list(DENY) + _extra_paths("SCBENCH_SANDBOX_DENY")
    deny = " ".join(f"(subpath {_q(_real(p))})" for p in deny_list)
    deny += " " + " ".join(f'(regex #"{r}")' for r in DENY_REGEX)
    allow_s = " ".join(f"(subpath {_q(p)})" for p in dict.fromkeys(allow))
    auth_list = _extra_paths("SCBENCH_SANDBOX_AUTH")
    auth = (" " + " ".join(f"(literal {_q(_real(p))})" for p in auth_list)) if auth_list else ""
    return ("(version 1)(allow default)"
            f"(deny file-read-data file-read-xattr {deny})"
            f"(allow file-read-data file-read-xattr {allow_s}{auth})")


def wrap(cmd: list[str], wt: Path, snap: Path | None = None, home: Path | None = None,
         extra_allow: list[Path] | None = None, project: str | None = None,
         uvm_ref: bool = True) -> list[str]:
    """cmd under the sandbox profile (unchanged where sandbox-exec is missing)."""
    if not available():
        return cmd
    return ["sandbox-exec", "-p", profile(wt, snap, home, extra_allow, project, uvm_ref), *cmd]
