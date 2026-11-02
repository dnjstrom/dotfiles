"""Post a review draft as a single GitHub review.

Usage: post_review.py <owner/repo> <pr-number> <draft.json> [--event EVENT] [--dry-run]

Aborts without posting if the PR head moved since the draft's commit_id, if
the viewer already has a pending review, or if any anchor is invalid.
"""

import argparse
import json
import os
import subprocess
import sys


def gh(*args, stdin=None):
    return subprocess.run(
        ["gh", *args], check=True, capture_output=True, text=True, input=stdin
    ).stdout


def main():
    parser = argparse.ArgumentParser(usage=__doc__.strip().splitlines()[2])
    parser.add_argument("repo")
    parser.add_argument("number")
    parser.add_argument("draft")
    parser.add_argument(
        "--event", default="COMMENT", choices=["COMMENT", "APPROVE", "REQUEST_CHANGES"]
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    with open(args.draft) as f:
        draft = json.load(f)

    head = gh("pr", "view", args.number, "--repo", args.repo, "--json", "headRefOid", "--jq", ".headRefOid").strip()
    if head != draft["commit_id"]:
        sys.exit(f"Head moved: draft is for {draft['commit_id']}, PR head is now {head}. Re-check the comments and update commit_id.")

    viewer = gh("api", "user", "--jq", ".login").strip()
    reviews = json.loads(gh("api", "--paginate", "--slurp", f"repos/{args.repo}/pulls/{args.number}/reviews"))
    if any(r["user"]["login"] == viewer and r["state"] == "PENDING" for page in reviews for r in page):
        sys.exit(f"{viewer} already has a pending review on this PR; GitHub allows only one.")

    check = subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(__file__), "check_anchors.py"), args.repo, args.number, args.draft]
    )
    if check.returncode != 0:
        sys.exit("Invalid anchors; fix them before posting.")

    payload = {"commit_id": draft["commit_id"], "event": args.event, "comments": draft["comments"]}
    if draft.get("body"):
        payload["body"] = draft["body"]
    if args.dry_run:
        print(json.dumps(payload, indent=2))
        return

    review = json.loads(
        gh("api", "-X", "POST", f"repos/{args.repo}/pulls/{args.number}/reviews", "--input", "-", stdin=json.dumps(payload))
    )
    print(review["html_url"])


if __name__ == "__main__":
    main()
