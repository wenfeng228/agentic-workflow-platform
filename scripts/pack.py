"""Pack selected working-tree changes for Relay without sending repository credentials."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8")


def pack(cases_path, goal):
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    if not isinstance(cases, dict) or not 1 <= len(cases) <= 8:
        raise ValueError("Expected a map of 1 to 8 filenames to test cases")
    base = git("rev-parse", "--verify", "HEAD").strip()
    files, proposals = [], {}
    for name, pairs in cases.items():
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,60}\.js", name):
            raise ValueError(f"Invalid rule filename: {name}")
        path = Path(name)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 32768:
            raise ValueError(f"Expected a regular rule file: {name}")
        before = git("show", f"{base}:./{name}")
        after = path.read_bytes().decode("utf-8")
        if before == after:
            raise ValueError(f"Unchanged rule: {name}. Include only edited files.")
        if not all(1 <= len(s) <= 8192 and "\x00" not in s for s in (before, after)):
            raise ValueError(f"Invalid source length or NUL in {name}")
        files.append({"path": name, "content": before, "cases": pairs})
        proposals[name] = after
    return {
        "goal": goal,
        "base_commit": base,
        "project": {"name": Path.cwd().name, "files": files},
        "proposals": proposals,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path, help="JSON map of changed rule names to test pairs")
    parser.add_argument("--goal", required=True, help="What should change?")
    args = parser.parse_args()
    try:
        payload = pack(args.cases, args.goal)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
    sys.stdout.buffer.write(json.dumps(payload, ensure_ascii=False, indent=2).encode() + b"\n")


if __name__ == "__main__":
    main()
