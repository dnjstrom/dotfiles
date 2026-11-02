"""Check that every comment in a review draft anchors to a line GitHub accepts.

Usage: check_anchors.py <owner/repo> <pr-number> <draft.json>

Prints OK and exits 0, or lists each invalid comment with the nearest valid
lines and exits 1.
"""

import json
import re
import subprocess
import sys

HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def fetch_files(repo, number):
    out = subprocess.run(
        ["gh", "api", "--paginate", "--slurp", f"repos/{repo}/pulls/{number}/files"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [f for page in json.loads(out) for f in page]


def parse_hunks(patch):
    """Return one {"LEFT": set, "RIGHT": set} per hunk of a unified diff patch."""
    hunks = []
    old = new = 0
    for line in patch.splitlines():
        header = HUNK_HEADER.match(line)
        if header:
            old, new = int(header.group(1)), int(header.group(2))
            hunks.append({"LEFT": set(), "RIGHT": set()})
        elif not hunks or line.startswith("\\"):
            continue
        elif line.startswith("+"):
            hunks[-1]["RIGHT"].add(new)
            new += 1
        elif line.startswith("-"):
            hunks[-1]["LEFT"].add(old)
            old += 1
        else:
            hunks[-1]["LEFT"].add(old)
            hunks[-1]["RIGHT"].add(new)
            old += 1
            new += 1
    return hunks


def nearest(hunks, side, line, count=3):
    lines = sorted({n for h in hunks for n in h[side]}, key=lambda n: abs(n - line))
    return sorted(lines[:count])


def check(comment, hunks_by_path):
    path = comment["path"]
    side = comment.get("side", "RIGHT")
    line = comment["line"]
    if path not in hunks_by_path:
        return f"{path} is not in the PR diff"
    hunks = hunks_by_path[path]
    if hunks is None:
        return f"{path} has no patch (binary or too large); it can't take inline comments"
    hunk = next((h for h in hunks if line in h[side]), None)
    if hunk is None:
        return f"line {line} ({side}) is outside the diff; nearest valid {side} lines: {nearest(hunks, side, line)}"
    if "start_line" in comment:
        start_side = comment.get("start_side", side)
        if comment["start_line"] not in hunk[start_side]:
            return f"start_line {comment['start_line']} ({start_side}) is not in the same hunk as line {line}"
    return None


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__.strip())
    repo, number, draft_path = sys.argv[1:]
    with open(draft_path) as f:
        draft = json.load(f)
    hunks_by_path = {
        f["filename"]: parse_hunks(f["patch"]) if "patch" in f else None
        for f in fetch_files(repo, number)
    }
    errors = []
    for i, comment in enumerate(draft["comments"]):
        error = check(comment, hunks_by_path)
        if error:
            errors.append(f"comment {i} ({comment['path']}:{comment['line']}): {error}")
    if errors:
        print("\n".join(errors))
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
