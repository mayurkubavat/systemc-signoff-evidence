"""The agent sandbox denies reads of answer material and allows the run's own files."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scbench import harness, sandbox, tools

HOME = Path.home()
pytestmark = pytest.mark.skipif(not sandbox.available(), reason="needs macOS sandbox-exec")


def can_read(profile: str, path: Path) -> bool:
    return subprocess.run(["sandbox-exec", "-p", profile, "cat", str(path)],
                          capture_output=True).returncode == 0


def test_denies_answer_material_and_allows_own_files(tmp_path):
    root = HOME / ".cache" / "scbench" / "wt-sandbox-test"
    own, other = root / "run_a", root / "run_b"
    for d in (own, other):
        d.mkdir(parents=True, exist_ok=True)
        (d / "f.txt").write_text(d.name)
    try:
        prof = sandbox.profile(own)
        assert can_read(prof, own / "f.txt")
        assert not can_read(prof, other / "f.txt")
        r = subprocess.run(["sandbox-exec", "-p", prof, sys.executable, "-c", "import scbench.uvmref"],
                           capture_output=True, text=True, cwd=own)
        assert r.returncode == 0, r.stderr
    finally:
        for d in (own, other):
            (d / "f.txt").unlink()
            d.rmdir()
        root.rmdir()


def test_wrap_prefixes_sandbox_exec(tmp_path):
    cmd = sandbox.wrap(["true"], tmp_path)
    assert cmd[:2] == ["sandbox-exec", "-p"] and cmd[-1] == "true"


def test_task_installs_exclude_own_library(monkeypatch, tmp_path):
    homes = {k: str(tmp_path / k.lower()) for k in tools.INSTALL_KEYS}
    for k, v in homes.items():
        monkeypatch.setenv(k, v)
    own = {"systemc": "SYSTEMC_HOME", "uvm-systemc": "UVM_SYSTEMC_HOME",
           "crave": "CRAVE_HOME", "fc4sc": "FC4SC_HOME"}
    for project, key in own.items():
        env = harness.agent_env(project=project)
        assert key not in env
        assert set(k for k in tools.INSTALL_KEYS if k in env) == set(tools.TASK_INSTALLS[project])
        prof = sandbox.profile(tmp_path / "wt", project=project)
        assert homes[key] not in prof
        for k in tools.TASK_INSTALLS[project]:
            assert homes[k] in prof
        srv = harness.mcp_servers(tmp_path / "wt", project, "tools")["scbench"]["env"]
        assert key not in srv


def test_uvm_reference_only_in_setups_that_offer_it(tmp_path):
    ref = str(sandbox._real(sandbox.UVM_REF))
    assert harness.reads_uvmref("tools-uvmref") and harness.reads_uvmref("shell-guided")
    assert not any(harness.reads_uvmref(a) for a in ("shell", "tools", "tools-monitor"))
    assert ref in sandbox.profile(tmp_path, uvm_ref=True)
    assert ref not in sandbox.profile(tmp_path, uvm_ref=False)


def test_cmake_prefix_path_hides_own_library(monkeypatch, tmp_path):
    acc = tmp_path / "opt" / "accellera"
    for k, lib in tools.INSTALL_LIBS.items():
        monkeypatch.setenv(k, str(acc / lib))
    gt = tmp_path / "googletest"
    monkeypatch.setenv("CMAKE_PREFIX_PATH", ":".join([str(acc / l) for l in tools.INSTALL_LIBS.values()] + [str(gt)]))
    env = harness.agent_env(project="uvm-systemc")
    assert env["CMAKE_PREFIX_PATH"].split(":") == [str(acc / "systemc"), str(gt)]
    prof = sandbox.profile(tmp_path / "wt", project="uvm-systemc")
    assert str(acc / "uvm-systemc") not in prof and str(acc / "crave") not in prof
    assert harness.agent_env(project="fc4sc")["CMAKE_PREFIX_PATH"] == str(gt)


def test_agents_do_not_inherit_user_git_config(tmp_path):
    env = harness.agent_env(project="fc4sc")
    assert env["GIT_CONFIG_GLOBAL"] == os.devnull
    out = subprocess.run(["git", "config", "--get", "core.hooksPath"], env=env, cwd=tmp_path,
                         capture_output=True, text=True)
    assert out.stdout == ""
