"""Fail if a commit message credits an AI assistant as author or co-author.

Used two ways:
  * pre-commit `commit-msg` hook:  python scripts/check_commit_attribution.py <msg-file>
  * CI, over every commit in a PR: python scripts/check_commit_attribution.py --range BASE..HEAD
"""

import re
import subprocess
import sys

BLOCKED = re.compile(
    r"^(co-authored-by:.*(claude|anthropic)|claude-session:|.*generated with \[?claude code)",
    re.IGNORECASE | re.MULTILINE,
)


def offending_lines(message: str) -> list[str]:
    return [m.group(0).strip() for m in BLOCKED.finditer(message)]


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "--range":
        shas = subprocess.run(
            ["git", "rev-list", argv[1]], capture_output=True, text=True, check=True
        ).stdout.split()
        messages = {
            sha: subprocess.run(
                ["git", "log", "-1", "--format=%B", sha], capture_output=True, text=True, check=True
            ).stdout
            for sha in shas
        }
    elif len(argv) == 1:
        with open(argv[0], encoding="utf-8") as f:
            messages = {"(new commit)": f.read()}
    else:
        print(__doc__)
        return 2

    failed = False
    for sha, message in messages.items():
        for line in offending_lines(message):
            print(f"{sha[:12]}: remove AI attribution line -> {line}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
