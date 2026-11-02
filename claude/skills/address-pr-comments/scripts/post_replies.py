"""Post the replies in a state file, and resolve the threads it marks resolve.

Usage: post_replies.py <owner/repo> <pr-number> <state.json> [--dry-run]

Posts every item that has a reply and no posted_url, writing posted_url (and
the reply's comment id) back into the state file after each one, so a rerun
picks up where it stopped. Aborts without posting anything if a contentious
reply isn't approved, if a thread got new comments or was resolved since
triage, or if a referenced commit isn't on the PR's head.
"""

import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
from fetch_comments import gh, graphql, fetch  # noqa: E402

REPLY = """
mutation($thread: ID!, $body: String!) {
  addPullRequestReviewThreadReply(input: {pullRequestReviewThreadId: $thread, body: $body}) {
    comment { databaseId url }
  }
}
"""

RESOLVE = """
mutation($thread: ID!) {
  resolveReviewThread(input: {threadId: $thread}) { thread { isResolved } }
}
"""


def save(path, state):
    tmp = f"{path}.tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser(usage=__doc__.strip().splitlines()[2])
    parser.add_argument("repo")
    parser.add_argument("number")
    parser.add_argument("state")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    with open(args.state) as f:
        state = json.load(f)
    to_post = [i for i in state["items"] if i.get("reply") and not i.get("posted_url")]
    to_resolve = [i for i in state["items"] if i["kind"] == "thread" and i.get("resolve") and not i.get("resolved")]

    problems = []
    for i in to_post:
        if i.get("contentious") and not i.get("approved"):
            problems.append(f"{i['kind']} {i['id']}: contentious reply not approved")

    data = fetch(args.repo, args.number)
    threads = {t["id"]: t for t in data["threads"]}
    for i in to_post:
        if i["kind"] != "thread":
            continue
        t = threads.get(i["id"])
        if t is None:
            problems.append(f"thread {i['id']}: not found on the PR")
        elif t["isResolved"]:
            problems.append(f"thread {i['id']} ({t['path']}:{t['line']}): resolved since triage")
        elif t["last_comment_id"] != i["last_comment_id"]:
            new = [c for c in t["comments"] if c["id"] > i["last_comment_id"]]
            authors = ", ".join(sorted({c["author"] for c in new}))
            problems.append(f"thread {i['id']} ({t['path']}:{t['line']}): new comments since triage from {authors}")

    for sha in sorted({i["commit"] for i in to_post if i.get("commit")}):
        try:
            status = gh("api", f"repos/{args.repo}/compare/{sha}...{data['head_sha']}", "--jq", ".status").strip()
        except subprocess.CalledProcessError:
            status = "unknown to the remote"
        if status not in ("ahead", "identical"):
            problems.append(f"commit {sha}: not on the PR head {data['head_sha']} (compare status {status})")

    if problems:
        sys.exit("Not posting anything:\n" + "\n".join(f"- {p}" for p in problems))

    for i in to_post:
        if args.dry_run:
            print(f"reply to {i['kind']} {i['id']}:\n{i['reply']}\n")
            continue
        if i["kind"] == "thread":
            comment = graphql(REPLY, thread=i["id"], body=i["reply"])["addPullRequestReviewThreadReply"]["comment"]
            i["last_comment_id"] = comment["databaseId"]
            i["posted_url"] = comment["url"]
        else:
            comment = json.loads(gh(
                "api", "-X", "POST", f"repos/{args.repo}/issues/{args.number}/comments", "--input", "-",
                stdin=json.dumps({"body": i["reply"]}),
            ))
            i["posted_url"] = comment["html_url"]
        save(args.state, state)
        print(i["posted_url"])

    for i in to_resolve:
        if args.dry_run:
            print(f"resolve thread {i['id']}")
            continue
        graphql(RESOLVE, thread=i["id"])
        i["resolved"] = True
        save(args.state, state)
        print(f"resolved {i.get('posted_url') or i['id']}")


if __name__ == "__main__":
    main()
