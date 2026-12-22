"""MCP server (stdio) with read-only search over the UVM reference source."""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import uvmref

mcp = FastMCP("uvmref")


def _call(fn, *a):
    try:
        return fn(*a)
    except uvmref.RefError as e:
        return {"error": str(e)}


@mcp.tool()
def uvm_ref_search(query: str, kind: str = "symbol") -> dict:
    """Search the Accellera UVM (SystemVerilog) reference source, read-only.
    kind="symbol": where a class, function, task, typedef, macro or enum value
    named query is declared (Class::member allowed); kind="text": lines that
    contain query. Returns at most 30 hits as file, line and the line text."""
    return _call(uvmref.search, query, kind)


@mcp.tool()
def uvm_ref_read(file: str, line: int = 1, lines: int = 80) -> dict:
    """Read up to 80 lines of a UVM reference source file (a path from
    uvm_ref_search), centred on line."""
    return _call(uvmref.read, file, line, lines)


def main() -> None:
    uvmref.root()          # refuse to start on a missing or disallowed root
    mcp.run()


if __name__ == "__main__":
    main()
