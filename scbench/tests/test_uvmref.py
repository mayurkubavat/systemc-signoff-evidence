"""The UVM reference search is read-only, bounded and serves only the
reference source; turning it on keeps the agent workspace isolated."""
import os
from pathlib import Path

import pytest

from scbench import harness, uvmref

REAL = uvmref.DEFAULT_ROOT


@pytest.fixture
def fake_root(tmp_path, monkeypatch):
    r = tmp_path / "uvm-ref" / "src"
    (r / "reg").mkdir(parents=True)
    (r / "uvm_pkg.sv").write_text("package uvm_pkg;\nendpackage\n")
    (r / "reg" / "uvm_reg_map.svh").write_text(
        "class uvm_reg_map extends uvm_object;\n" + "".join(f"  // line {i}\n" for i in range(300))
        + "  extern virtual function void set_transaction_order_policy(uvm_reg_transaction_order_policy pol);\n"
        "endclass\n`define uvm_info_ref(ID) $display(ID)\n")
    (r / ".git").mkdir()
    (r / ".git" / "secret.svh").write_text("class leaked_from_git;\n")
    outside = tmp_path / "oss" / "lib.cpp"
    outside.parent.mkdir()
    outside.write_text("int gold_fix() { return 42; }\n")
    (r / "link.svh").symlink_to(outside)
    monkeypatch.setenv("SCBENCH_UVM_REF", str(r))
    return r


def test_symbol_search_and_read(fake_root):
    res = uvmref.search("uvm_reg_map")
    assert res["hits"] and res["hits"][0]["file"] == "reg/uvm_reg_map.svh"
    res = uvmref.search("uvm_reg_map::set_transaction_order_policy")
    assert [h["line"] for h in res["hits"]] == [302]
    assert uvmref.search("uvm_info_ref")["hits"][0]["text"].startswith("`define")
    ex = uvmref.read("reg/uvm_reg_map.svh", 302)
    assert ex["end"] - ex["start"] + 1 <= uvmref.MAX_LINES
    assert "set_transaction_order_policy" in ex["excerpt"]
    assert uvmref.read("reg/uvm_reg_map.svh", 1, 10_000)["end"] <= uvmref.MAX_LINES


def test_only_reference_files_are_served(fake_root):
    hits = uvmref.search("gold_fix", "text")["hits"] + uvmref.search("leaked_from_git", "text")["hits"]
    assert hits == []                                   # no symlink target, no dot directory
    for bad in ("../oss/lib.cpp", "/etc/passwd", "link.svh", ".git/secret.svh", "reg"):
        with pytest.raises(uvmref.RefError):
            uvmref.read(bad)


def test_hits_bounded(fake_root):
    res = uvmref.search("line", "text")
    assert len(res["hits"]) == uvmref.MAX_HITS and res["truncated"]
    with pytest.raises(uvmref.RefError):
        uvmref.search("x" * 300, "text")
    with pytest.raises(uvmref.RefError):
        uvmref.search("not a symbol!", "symbol")


def test_root_inside_a_library_is_refused(tmp_path, monkeypatch):
    bad = tmp_path / "oss-workbench" / "uvm-systemc" / "src"
    bad.mkdir(parents=True)
    monkeypatch.setenv("SCBENCH_UVM_REF", str(bad))
    with pytest.raises(uvmref.RefError):
        uvmref.search("uvm_component")


@pytest.mark.skipif(not REAL.is_dir(), reason="UVM reference source not installed")
def test_real_reference_only(monkeypatch):
    monkeypatch.delenv("SCBENCH_UVM_REF", raising=False)
    res = uvmref.search("uvm_reg_transaction_order_policy")
    assert res["hits"]
    for h in res["hits"]:
        p = (REAL / h["file"]).resolve()
        assert REAL in p.parents and p.suffix in uvmref.SUFFIXES


def test_server_exposes_only_the_two_tools():
    import asyncio
    from scbench import uvmref_server
    names = sorted(t.name for t in asyncio.run(uvmref_server.mcp.list_tools()))
    assert names == ["uvm_ref_read", "uvm_ref_search"]


def test_uvmref_server_config_carries_no_workspace_or_fork_path(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "UVM_REF_ON", True)
    wt = tmp_path / "wt" / "run"
    for arm in ("shell", "tools"):
        servers = harness.mcp_servers(wt, "uvm-systemc", arm)
        ref = servers["uvmref"]
        assert set(ref["env"]) == {"SCBENCH_UVM_REF", "PYTHONPATH"}
        assert str(wt) not in str(ref) and "oss-workbench" not in str(ref)
    assert harness.required_servers("shell") == ("uvmref",)
    monkeypatch.setattr(harness, "UVM_REF_ON", False)
    assert "uvmref" not in harness.mcp_servers(wt, "uvm-systemc", "tools")


def test_root_above_a_library_does_not_serve_it(tmp_path, monkeypatch):
    top = tmp_path / "top"
    (top / "reg").mkdir(parents=True)
    (top / "uvm_pkg.sv").write_text("package uvm_pkg;\n")
    (top / "reg" / "ref.svh").write_text("class ref_only;\n")
    for lib in ("oss-workbench", "uvm-systemc-fork", "crave"):
        d = top / lib / "src"
        d.mkdir(parents=True)
        (d / "fix.h").write_text("class gold_fix_here;\n")
    linked = tmp_path / "elsewhere"
    linked.mkdir()
    (linked / "x.svh").write_text("class via_symlinked_dir;\n")
    (top / "lnk").symlink_to(linked, target_is_directory=True)
    monkeypatch.setenv("SCBENCH_UVM_REF", str(top))
    assert uvmref.search("ref_only")["hits"]
    assert uvmref.search("gold_fix_here")["hits"] == []
    assert uvmref.search("via_symlinked_dir")["hits"] == []
    for bad in ("oss-workbench/src/fix.h", "uvm-systemc-fork/src/fix.h", "lnk/x.svh"):
        with pytest.raises(uvmref.RefError):
            uvmref.read(bad)


def test_root_must_be_a_uvm_tree(tmp_path, monkeypatch):
    monkeypatch.setenv("SCBENCH_UVM_REF", str(tmp_path))
    with pytest.raises(uvmref.RefError):
        uvmref.search("uvm_object")
    from scbench import uvmref_server
    with pytest.raises(uvmref.RefError):
        uvmref_server.main()                      # the server does not start


def test_long_lines_are_cut(fake_root):
    (fake_root / "long.svh").write_text("// " + "x" * 5000 + "\n")
    ex = uvmref.read("long.svh", 1)
    assert len(ex["excerpt"]) < uvmref.MAX_LINE_CHARS + 20


def test_server_errors_are_returned(fake_root):
    from scbench import uvmref_server
    assert "error" in uvmref_server.uvm_ref_read("../x.svh")


@pytest.mark.skipif(not REAL.is_dir(), reason="UVM reference source not installed")
def test_real_declarations_ranked_first(monkeypatch):
    monkeypatch.delenv("SCBENCH_UVM_REF", raising=False)
    first = uvmref.search("uvm_object")["hits"][0]
    assert first["text"].startswith("virtual class uvm_object")
    assert uvmref.search("uvm_verbosity")["hits"][0]["text"].startswith("}")   # multi-line typedef
    hits = uvmref.search("uvm_reg_map::set_transaction_order_policy")["hits"]
    assert hits and all(h["file"] == "reg/uvm_reg_map.svh" for h in hits)
