"""Check staged production Python module size limits."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

MAX_BYTES = 65_536
MAX_LINES = 1_500


def git_output(root: str, *arguments: str) -> bytes:
    return subprocess.run(("git", *arguments), cwd=root, check=True, capture_output=True).stdout


def staged_python_files(root: str) -> list[tuple[str, str]]:
    entries = git_output(root, "ls-files", "--stage", "-z", "--", "src", "scripts")
    files = []
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        metadata, path = entry.split(b"\t", 1)
        _, object_id, stage = metadata.split()
        if stage != b"0" or not path.endswith(b".py"):
            continue
        if not (path.startswith(b"src/") or path.startswith(b"scripts/")):
            continue
        files.append((os.fsdecode(path), object_id.decode("ascii")))
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.parse_args()

    try:
        root = os.fsdecode(
            subprocess.run(
                ("git", "rev-parse", "--show-toplevel"),
                cwd=Path(__file__).resolve().parent,
                check=True,
                capture_output=True,
            ).stdout.strip()
        )
        files = staged_python_files(root)
        issues = []
        for path, object_id in files:
            data = git_output(root, "cat-file", "blob", object_id)
            size = len(data)
            lines = len(data.splitlines())
            if size > MAX_BYTES:
                issues.append(f"{path}: {size} bytes exceeds {MAX_BYTES}")
            if lines > MAX_LINES:
                issues.append(f"{path}: {lines} physical lines exceeds {MAX_LINES}")
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Unable to inspect the Git index: {exc}", file=sys.stderr)
        return 2

    if issues:
        print("Production Python module size check failed:")
        print("\n".join(issues))
        return 1
    print(f"Checked {len(files)} staged production Python file(s): PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
