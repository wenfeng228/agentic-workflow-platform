"""Reject Han characters in tracked text; the explicit translation is exempt."""
import re
import subprocess
from pathlib import Path

HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f\U00030000-\U000323af]")
ROOT = Path(__file__).resolve().parents[1]
EXEMPT = {"README.zh-CN.md"}


def main():
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    failures = []
    for path in tracked.decode("utf-8").split("\0"):
        if not path or path in EXEMPT:
            continue
        if HAN.search(path):
            failures.append(f"{path}: non-English file name")
        data = (ROOT / path).read_bytes()
        if b"\0" in data:
            continue
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for line, text in enumerate(content.splitlines(), 1):
            if HAN.search(text):
                failures.append(f"{path}:{line}: Han character in tracked text")
    if failures:
        raise SystemExit("\n".join(failures))
    print("English source check passed")


if __name__ == "__main__":
    main()
