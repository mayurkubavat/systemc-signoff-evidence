"""Progress monitor: nudge a run that has not edited the source by a set
turn, and stop it at a later turn if it still has not.

A "tracked edit" is a source change git sees in the workspace outside the
build directories: a modified, staged or deleted tracked file, a new
untracked source file (C/C++ or CMake), or a commit on top of the base. Once
the run has made one, the monitor stands down for the rest of the run.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

NUDGE_TEXT = ("Progress check (turn {turn}): no source file in the checkout has changed yet. "
              "Make your change to the library source now, then build and run the relevant test. "
              "The run is stopped at turn {stop} if the source is still unchanged.")
STOP_REASON = "monitor stop"

SOURCE_SUFFIXES = {".h", ".hh", ".hpp", ".hxx", ".ipp", ".tpp", ".inl", ".c", ".cc", ".cpp", ".cxx",
                   ".cmake", ".am", ".in"}


def _is_source(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return name == "CMakeLists.txt" or any(name.endswith(x) for x in SOURCE_SUFFIXES)


def _in_cmake_tree(wt: Path, path: str) -> bool:
    parts = path.split("/")
    if "CMakeFiles" in parts or "_deps" in parts:
        return True
    d = wt
    for part in parts[:-1]:
        d = d / part
        if (d / "CMakeCache.txt").exists():
            return True
    return False


def workspace_changed(wt: Path, base_head: str | None = None) -> bool | None:
    """True when git sees a source change outside build*/ directories."""
    git = ["git", "--no-optional-locks", "-C", str(wt)]
    r = subprocess.run(git + ["status", "--porcelain", "--untracked-files=all"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None
    for line in r.stdout.splitlines():
        code, path = line[:2], line[3:].split(" -> ")[-1].strip('"')
        if path.split("/", 1)[0].startswith("build"):
            continue
        if code == "??" and (not _is_source(path) or _in_cmake_tree(wt, path)):
            continue
        return True
    if base_head:
        h = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True)
        if h.returncode != 0:
            return None
        if h.stdout.strip() != base_head:
            return True
    return False


@dataclass
class ProgressMonitor:
    wt: Path
    nudge_turn: int = 20
    stop_turn: int = 40
    changed: callable | None = None
    base_head: str | None = None
    edited_at: int | None = None
    nudged_at: int | None = None
    stopped_at: int | None = None
    events: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not 0 < self.nudge_turn < self.stop_turn:
            raise ValueError("need 0 < nudge_turn < stop_turn")
        if self.changed is None:
            self.changed = lambda wt: workspace_changed(wt, self.base_head)

    def on_turn(self, turn: int) -> str | None:
        if self.edited_at is not None or self.stopped_at is not None:
            return None
        ch = self.changed(self.wt)
        if ch is None:
            self.events.append({"turn": turn, "event": "check_failed"})
            return None
        if ch:
            self.edited_at = turn
            self.events.append({"turn": turn, "event": "edit_seen"})
            return None
        if turn >= self.stop_turn:
            self.stopped_at = turn
            self.events.append({"turn": turn, "event": "stop", "reason": STOP_REASON})
            return "stop"
        if turn >= self.nudge_turn and self.nudged_at is None:
            self.nudged_at = turn
            self.events.append({"turn": turn, "event": "nudge", "at": "turn",
                                "text": self.nudge_text(turn)})
            return "nudge"
        return None

    def on_finish(self, turn: int) -> str | None:
        if self.edited_at is not None or self.stopped_at is not None or self.nudged_at is not None:
            return None
        ch = self.changed(self.wt)
        if ch is None:
            self.events.append({"turn": turn, "event": "check_failed"})
            return None
        if ch:
            self.edited_at = turn
            self.events.append({"turn": turn, "event": "edit_seen"})
            return None
        self.nudged_at = turn
        self.events.append({"turn": turn, "event": "nudge", "at": "finish", "text": self.nudge_text(turn)})
        return "nudge"

    def nudge_text(self, turn: int) -> str:
        return NUDGE_TEXT.format(turn=turn, stop=self.stop_turn)

    def summary(self) -> dict:
        return {"nudge_turn": self.nudge_turn, "stop_turn": self.stop_turn,
                "edited_at": self.edited_at,
                "nudged_at": self.nudged_at,
                "stopped_at": self.stopped_at, "events": self.events}


def user_message(text: str) -> str:
    """One stream-json input line."""
    return json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n"


class TurnCounter:
    """Counts completed model turns in a stream-json output."""

    def __init__(self) -> None:
        self.ids: set[str] = set()

    def feed(self, line: str) -> bool:
        try:
            ev = json.loads(line)
        except ValueError:
            return False
        if not isinstance(ev, dict) or ev.get("type") != "assistant":
            return False
        mid = (ev.get("message") or {}).get("id") or ""
        if mid in self.ids:
            return False
        self.ids.add(mid)
        return True

    @property
    def turns(self) -> int:
        return len(self.ids)
