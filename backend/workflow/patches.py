"""Use the same byte-preserving hunks in review and Git export."""

from difflib import unified_diff


def lines(source: str):
    # Git splits only at LF. splitlines() also consumes CR and Unicode separators.
    *complete, tail = source.split("\n")
    return [line + "\n" for line in complete] + ([tail] if tail else [])


def patch(path: str, before: str, after: str):
    for line in unified_diff(lines(before), lines(after), f"a/{path}", f"b/{path}"):
        yield line if line.endswith("\n") else line + "\n"
        if not line.endswith("\n"):
            yield "\\ No newline at end of file\n"


def review_lines(path, before, after):
    if not after:
        return []
    return [line.removesuffix("\n") for line in patch(path, before, after)][2:]
