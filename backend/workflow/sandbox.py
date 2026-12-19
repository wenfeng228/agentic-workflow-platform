"""Bounded, host-free verification for MCP and exported projects."""

import json
import re
import sys
from pathlib import Path

import quickjs


def verify(source: str, cases: list[list[int]]) -> int:
    """Count passing integer examples in fresh, host-free JS contexts."""
    passed = 0
    for argument, expected in cases:
        runtime = quickjs.Context()
        runtime.set_memory_limit(8 * 1024 * 1024)
        runtime.set_max_stack_size(256 * 1024)
        runtime.set_time_limit(0.1)
        try:
            runtime.eval('"use strict";\n' + source)
            actual = runtime.eval(f"calculate({argument})")
        except quickjs.JSException:
            return passed
        if type(actual) in (int, float) and actual == expected:
            passed += 1
    return passed


def verify_bundle(directory: Path) -> None:
    """Run the exported test manifest without granting JavaScript host access."""
    manifest = json.loads((directory / "cases.json").read_text())
    if not isinstance(manifest, dict) or not 1 <= len(manifest) <= 8:
        raise ValueError("Invalid cases manifest")
    for path, cases in manifest.items():
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,60}\.js", path):
            raise ValueError("Invalid source path")
        if (
            not isinstance(cases, list)
            or not 1 <= len(cases) <= 20
            or any(
                not isinstance(case, list)
                or len(case) != 2
                or any(type(n) is not int or not -(2**31) <= n < 2**31 for n in case)
                for case in cases
            )
        ):
            raise ValueError("Invalid test cases")
        source = (directory / path).read_text()
        if not 1 <= len(source) <= 8192 or verify(source, cases) != len(cases):
            raise SystemExit(f"{path}: test failed")
    print("All cases passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--bundle"]:
        verify_bundle(Path(__file__).resolve().parent)
    elif not sys.argv[1:]:
        from mcp.server.fastmcp import FastMCP

        server = FastMCP("relay-checks", log_level="ERROR")
        server.tool()(verify)
        server.run(transport="stdio")
    else:
        raise SystemExit("Usage: python verify.py [--bundle]")
