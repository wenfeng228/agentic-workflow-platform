"""Bounded, host-free verification for MCP and exported projects."""

import hashlib
import json
import re
import sys
from pathlib import Path

import quickjs


def verify(source: str, cases: list[list[int]]) -> int:
    """Count consecutive passing examples in fresh, host-free JS contexts."""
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
        if type(actual) not in (int, float) or actual != expected:
            return passed
        passed += 1
    return passed


def receipt(files) -> str:
    """Hash the logical release, independent of ZIP order, timestamps and compression."""
    manifest = sorted(files, key=lambda entry: entry[0])
    data = json.dumps(manifest, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(data.encode()).hexdigest()


def verify_bundle(directory: Path, expected: str | None = None) -> None:
    """Run the exported test manifest without granting JavaScript host access."""
    manifest = json.loads((directory / "cases.json").read_text())
    if not isinstance(manifest, dict) or not 1 <= len(manifest) <= 8:
        raise ValueError("Invalid cases manifest")
    sources = {}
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
        source = (directory / path).read_bytes().decode("utf-8")
        if not 1 <= len(source) <= 8192:
            raise ValueError("Invalid source length")
        sources[path] = source
    if expected is not None:
        versions = json.loads((directory / "versions.json").read_text())
        if not isinstance(versions, dict) or versions.keys() != sources.keys():
            raise ValueError("Invalid version manifest")
        if {p.name for p in directory.glob("*.js")} != sources.keys():
            raise ValueError("Unexpected source files")
        actual = receipt((p, versions[p], src, manifest[p]) for p, src in sources.items())
        if actual != expected:
            raise SystemExit("Publication receipt mismatch")
        print("Receipt matched")
    for path, source in sources.items():
        cases = manifest[path]
        if verify(source, cases) != len(cases):
            raise SystemExit(f"{path}: test failed")
    print("All cases passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--bundle"]:
        verify_bundle(Path(__file__).resolve().parent)
    elif len(sys.argv) == 4 and sys.argv[1] == "--check":
        verify_bundle(Path(sys.argv[2]), sys.argv[3])
    elif not sys.argv[1:]:
        from mcp.server.fastmcp import FastMCP

        server = FastMCP("relay-checks", log_level="ERROR")
        server.tool()(verify)
        server.run(transport="stdio")
    else:
        raise SystemExit("Usage: python verify.py [--bundle]")
