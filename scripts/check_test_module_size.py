"""Require review approval for staged oversized Python test modules."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

RESPONSIBILITY_REVIEW = 1
DETAILED_REVIEW = 2
APPROVED_TEST_REVIEWS: dict[str, int] = {}


def git_output(root: str, *arguments: str) -> bytes:
    return subprocess.run(("git", *arguments), cwd=root, check=True, capture_output=True).stdout


def staged_test_files(root: str) -> list[tuple[str, str]]:
    entries = git_output(root, "ls-files", "--stage", "-z", "--", "tests")
    files = []
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        metadata, path = entry.split(b"\t", 1)
        _, object_id, stage = metadata.split()
        name = path.rsplit(b"/", 1)[-1]
        if stage != b"0" or not name.startswith(b"test_") or not name.endswith(b".py"):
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
        files = staged_test_files(root)
        issues = []
        for path, object_id in files:
            size = len(git_output(root, "cat-file", "blob", object_id))
            required_review = DETAILED_REVIEW if size >= 100_000 else RESPONSIBILITY_REVIEW
            if size >= 50_000 and APPROVED_TEST_REVIEWS.get(path, 0) < required_review:
                review_name = "detailed" if required_review == DETAILED_REVIEW else "responsibility"
                issues.append(f"{path}: {size} bytes requires approved {review_name} review")
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Unable to inspect the Git index: {exc}", file=sys.stderr)
        return 2

    if issues:
        print("Test module review check failed:")
        print("\n".join(issues))
        return 1
    print(f"Checked {len(files)} staged Python test file(s): PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
