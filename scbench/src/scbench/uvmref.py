"""Read-only retrieval over the UVM reference source (Accellera UVM-SV,
~/Tools/uvm-core/src by default, or SCBENCH_UVM_REF).

Two operations, both bounded:
  search(query, kind)  "symbol": declarations of a class, function, task,
                       typedef, macro or enum value named query;
                       "text": lines containing query (case-insensitive).
                       Returns up to MAX_HITS hits as file:line plus the line.
  read(path, line)     an excerpt of at most MAX_LINES lines of one file,
                       centred on line.
Only regular source files below the reference root are served: paths are
resolved and must stay inside the root; symlinks, dot directories and any
directory named like a benchmark library are skipped; the root must hold
uvm_pkg.sv and may not lie inside a benchmark library. So no fork repository
or gold change can be reached through it.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

DEFAULT_ROOT = Path.home() / "Tools" / "uvm-core" / "src"
SUFFIXES = {".sv", ".svh", ".c", ".cc", ".h"}
MAX_HITS = 30
MAX_LINES = 80
MAX_QUERY = 200
MAX_LINE_CHARS = 400
# directories that hold the benchmark libraries; the root may never be in one
FORBIDDEN = ("oss-workbench", "scbench", "systemc", "uvm-systemc", "crave", "fc4sc")


class RefError(ValueError):
    pass


def _forbidden(part: str) -> bool:
    low = part.lower()
    return any(low == f or low.startswith(f + "-") or low.startswith(f + "_") for f in FORBIDDEN)


def root() -> Path:
    r = Path(os.environ.get("SCBENCH_UVM_REF", DEFAULT_ROOT)).expanduser().resolve()
    if not r.is_dir():
        raise RefError(f"reference root not found: {r}")
    if any(_forbidden(p) for p in r.parts):
        raise RefError(f"refusing reference root inside a benchmark library: {r}")
    if not (r / "uvm_pkg.sv").is_file():
        raise RefError(f"not a UVM reference source tree (no uvm_pkg.sv): {r}")
    return r


def _files(r: Path):
    for dirpath, dirnames, filenames in os.walk(r, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and not _forbidden(d)
                             and not (Path(dirpath) / d).is_symlink())
        for f in sorted(filenames):
            p = Path(dirpath) / f
            if p.suffix in SUFFIXES and not p.is_symlink() and p.is_file():
                yield p


def _safe(r: Path, rel: str) -> Path:
    raw = r / rel
    p = raw.resolve()
    if p != r and r not in p.parents:
        raise RefError("path outside the reference source")
    rel_parts = p.relative_to(r).parts
    if any(part.startswith(".") or _forbidden(part) for part in rel_parts):
        raise RefError("not a reference source file")
    if raw.is_symlink() or p.is_symlink() or not p.is_file() or p.suffix not in SUFFIXES:
        raise RefError("not a reference source file")
    return p


MOD = r"(?:/\*.*?\*/\s*)?(?:(?:virtual|static|extern|pure|local|protected|interface|automatic)\s+)*"


def _decl_patterns(name: str, cls: str | None) -> list[tuple[int, re.Pattern]]:
    """(rank, pattern): declarations of name; lower rank first."""
    n = re.escape(name)
    pats = [
        (0, re.compile(rf"^\s*{MOD}class\s+{n}\b")),
        (2, re.compile(rf"^\s*typedef\s+class\s+{n}\s*;")),                       # forward declaration
        (0, re.compile(rf"^\s*typedef\b[^;]*\b{n}\s*;")),
        (0, re.compile(rf"^\s*}}\s*{n}\s*;")),                                       # end of a multi-line typedef
        (0, re.compile(rf"^\s*`define\s+{n}\b")),
        (1, re.compile(rf"^\s*{MOD}(?:function|task)\b[^(;]*?\b(?:\w+::)?{n}\s*[(;]")),
        (2, re.compile(rf"^\s*\b{n}\b\s*(?:=[^,]*)?,?\s*(?://.*)?$")),          # enum value on its own line
        (2, re.compile(rf"\benum\b[^;]*[{{,]\s*{n}\b")),                        # enum value inline
    ]
    if cls:
        c = re.escape(cls)
        pats = [(0, re.compile(rf"^\s*{MOD}(?:function|task)\b[^(;]*?\b{c}::{n}\s*[(;]"))] + \
               [(1, pt) for r_, pt in pats if r_ == 1]
    return pats


def search(query: str, kind: str = "symbol") -> dict:
    query = (query or "").strip()
    if not query or len(query) > MAX_QUERY:
        raise RefError("query must be 1..200 characters")
    if kind not in ("symbol", "text"):
        raise RefError('kind must be "symbol" or "text"')
    if kind == "symbol" and not re.fullmatch(r"[A-Za-z_`]\w*(::\w+)?", query):
        raise RefError("a symbol is an identifier, optionally Class::member")
    r = root()
    cls, _, name = query.lstrip("`").rpartition("::")
    pats = _decl_patterns(name, cls or None) if kind == "symbol" else []
    cls_decl = re.compile(rf"^\s*{MOD}class\s+{re.escape(cls)}\b") if cls else None
    needle = query.lower()
    found = []        # (rank, file, line, text)
    for f in _files(r):
        try:
            lines = f.read_text(errors="replace").splitlines()
        except OSError:
            continue
        in_cls = cls_decl is not None and any(cls_decl.search(l) for l in lines)
        for i, line in enumerate(lines, 1):
            if kind == "text":
                if needle in line.lower():
                    found.append((0, f, i, line))
                continue
            for rank, pt in pats:
                if pt.search(line):
                    if cls and rank == 1 and not in_cls:
                        break           # a member of another class
                    found.append((rank, f, i, line))
                    break
    found.sort(key=lambda x: x[0])
    hits = [{"file": str(f.relative_to(r)), "line": i, "text": line.strip()[:240]}
            for _, f, i, line in found[:MAX_HITS]]
    return {"query": query, "kind": kind, "hits": hits, "truncated": len(found) > MAX_HITS,
            "total": len(found), "hint": "read(file, line) returns the surrounding lines"}


def read(path: str, line: int = 1, lines: int = MAX_LINES) -> dict:
    r = root()
    p = _safe(r, path)
    text = p.read_text(errors="replace").splitlines()
    n = max(1, min(int(lines), MAX_LINES))
    line = max(1, min(int(line), max(1, len(text))))
    start = max(1, line - n // 2)
    end = min(len(text), start + n - 1)
    body = "\n".join(f"{i}: {text[i - 1][:MAX_LINE_CHARS]}" for i in range(start, end + 1))
    return {"file": str(p.relative_to(r)), "start": start, "end": end, "total_lines": len(text),
            "excerpt": body}
