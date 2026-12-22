"""Progress monitor: decisions, workspace edit detection, and monitor-stop grading."""
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scbench import harness, monitor


def decisions(edit_turn=None, nudge=20, stop=40, last=60):
    seen = {"edit": False}
    mon = monitor.ProgressMonitor(Path("."), nudge, stop, changed=lambda _wt: seen["edit"])
    out = {}
    for turn in range(1, last + 1):
        if edit_turn is not None and turn >= edit_turn:
            seen["edit"] = True
        a = mon.on_turn(turn)
        if a:
            out[turn] = a
    return out, mon


def test_no_edit_nudges_at_20_and_stops_at_40():
    out, mon = decisions()
    assert out == {20: "nudge", 40: "stop"}
    assert mon.summary()["nudged_at"] == 20 and mon.summary()["stopped_at"] == 40
    assert [e["event"] for e in mon.events] == ["nudge", "stop"]
    assert mon.events[-1]["reason"] == "monitor stop"


def test_edit_before_nudge_disarms():
    out, mon = decisions(edit_turn=7)
    assert out == {} and mon.edited_at == 7


def test_edit_after_nudge_prevents_stop():
    out, mon = decisions(edit_turn=25)
    assert out == {20: "nudge"} and mon.edited_at == 25 and mon.stopped_at is None


def test_bad_turns_rejected():
    with pytest.raises(ValueError):
        monitor.ProgressMonitor(Path("."), 40, 20)


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, check=True)


def test_workspace_changed(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@t")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "lib.cpp").write_text("int f();\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    assert not monitor.workspace_changed(tmp_path)
    (tmp_path / "build-scbench").mkdir()
    (tmp_path / "build-scbench" / "x.o").write_text("obj")
    assert not monitor.workspace_changed(tmp_path)
    (tmp_path / "new.h").write_text("// new\n")
    assert monitor.workspace_changed(tmp_path)
    (tmp_path / "new.h").unlink()
    (tmp_path / "lib.cpp").write_text("int f() { return 1; }\n")
    assert monitor.workspace_changed(tmp_path)
    git(tmp_path, "checkout", "-q", "--", "lib.cpp")
    head = git(tmp_path, "rev-parse", "HEAD").stdout.strip()
    (tmp_path / "lib.cpp").write_text("int f() { return 2; }\n")
    git(tmp_path, "commit", "-qam", "agent commit")
    assert not monitor.workspace_changed(tmp_path)
    assert monitor.workspace_changed(tmp_path, head)


def test_monitor_stop_is_graded_fail(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parent))
    from test_isolation import make_fork
    _, base, gold = make_fork(tmp_path)
    task = {"id": "lib:task", "project": "lib", "base": base, "gold": gold,
            "hidden_files": ["tests/t.cpp"], "tests": ["t"], "description": "d"}
    monkeypatch.setattr(harness, "run_agent", lambda *a, **k: {
        "status": "ok", "monitor": {"stopped_at": 40, "events": []}})
    monkeypatch.setattr(harness, "grade", lambda *a, **k: {"passed": True, "tests": []})
    a = SimpleNamespace(worktrees=str(tmp_path / "wt"), model="m", agent_cmd="true", max_turns=60,
                        timeout=60, monitor=True, nudge_turn=20, stop_turn=40)
    rec = harness.run_one(task, "shell", 0, a, tmp_path, tmp_path / "out")
    assert rec["status"] == "fail" and rec["fail_reason"] == "monitor stop"


def test_check_failure_does_not_disarm():
    answers = iter([None] * 3 + [False] * 100)
    mon = monitor.ProgressMonitor(Path("."), 20, 40, changed=lambda _wt: next(answers))
    acts = {t: a for t in range(1, 50) if (a := mon.on_turn(t))}
    assert acts == {20: "nudge", 40: "stop"} and mon.edited_at is None


def test_turn_counter_ignores_non_objects():
    c = monitor.TurnCounter()
    assert not c.feed("null") and not c.feed("123") and not c.feed("not json")
    assert c.feed(json.dumps({"type": "assistant", "message": {"id": "a"}})) and c.turns == 1
