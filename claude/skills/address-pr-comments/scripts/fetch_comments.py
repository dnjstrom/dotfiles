"""Fetch the PR feedback that may still need an answer, as normalised JSON.

Usage: fetch_comments.py <owner/repo> <pr-number> [--state STATE]

Paginates review threads (and long threads' comments), review bodies and
top-level comments. Drops resolved threads, empty review bodies, Daniel's own
review bodies and top-level comments, and, with --state, items whose reply
was already posted and that have no newer comments since.
"""

import argparse
import json
import subprocess
import sys

THREADS_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      headRefOid
      reviewThreads(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved isOutdated path line originalLine
          comments(first: 100) {
            pageInfo { hasNextPage endCursor }
            nodes { ...C }
          }
        }
      }
    }
  }
}
fragment C on PullRequestReviewComment {
  databaseId body url createdAt author { login __typename }
}
"""

THREAD_COMMENTS_QUERY = """
query($id: ID!, $cursor: String) {
  node(id: $id) {
    ... on PullRequestReviewThread {
      comments(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes { databaseId body url createdAt author { login __typename } }
      }
    }
  }
}
"""


def gh(*args, stdin=None):
    return subprocess.run(
        ["gh", *args], check=True, capture_output=True, text=True, input=stdin
    ).stdout


def graphql(query, **variables):
    out = json.loads(gh("api", "graphql", "--input", "-", stdin=json.dumps({"query": query, "variables": variables})))
    if out.get("errors"):
        sys.exit(f"GraphQL error: {out['errors']}")
    return out["data"]


def rest(path):
    return [item for page in json.loads(gh("api", "--paginate", "--slurp", path)) for item in page]


def graphql_comment(c):
    author = c["author"] or {"login": "ghost", "__typename": "User"}
    return {
        "id": c["databaseId"],
        "author": author["login"],
        "is_bot": author["__typename"] == "Bot",
        "body": c["body"],
        "url": c["url"],
        "created_at": c["createdAt"],
    }


def rest_comment(c, created_key):
    return {
        "id": c["id"],
        "author": c["user"]["login"],
        "is_bot": c["user"]["type"] == "Bot",
        "body": c["body"] or "",
        "url": c["html_url"],
        "created_at": c[created_key],
    }


def fetch(repo, number):
    """Return all threads (resolved included), reviews and top-level comments."""
    owner, name = repo.split("/")
    threads, cursor, head = [], None, None
    while True:
        pr = graphql(THREADS_QUERY, owner=owner, name=name, number=int(number), cursor=cursor)["repository"]["pullRequest"]
        head = pr["headRefOid"]
        for t in pr["reviewThreads"]["nodes"]:
            comments = t["comments"]["nodes"]
            page = t["comments"]["pageInfo"]
            while page["hasNextPage"]:
                more = graphql(THREAD_COMMENTS_QUERY, id=t["id"], cursor=page["endCursor"])["node"]["comments"]
                comments += more["nodes"]
                page = more["pageInfo"]
            comments = [graphql_comment(c) for c in comments]
            threads.append({
                "id": t["id"],
                "first_comment_id": comments[0]["id"] if comments else None,
                "isResolved": t["isResolved"],
                "isOutdated": t["isOutdated"],
                "path": t["path"],
                "line": t["line"] or t["originalLine"],
                "last_comment_id": comments[-1]["id"] if comments else None,
                "comments": comments,
            })
        if not pr["reviewThreads"]["pageInfo"]["hasNextPage"]:
            break
        cursor = pr["reviewThreads"]["pageInfo"]["endCursor"]

    reviews = [
        {**rest_comment(r, "submitted_at"), "state": r["state"]}
        for r in rest(f"repos/{repo}/pulls/{number}/reviews")
    ]
    issue_comments = [rest_comment(c, "created_at") for c in rest(f"repos/{repo}/issues/{number}/comments")]
    return {"head_sha": head, "threads": threads, "reviews": reviews, "issue_comments": issue_comments}


def main():
    parser = argparse.ArgumentParser(usage=__doc__.strip().splitlines()[2])
    parser.add_argument("repo")
    parser.add_argument("number")
    parser.add_argument("--state")
    args = parser.parse_args()

    posted = {}
    if args.state:
        with open(args.state) as f:
            posted = {(i["kind"], str(i["id"])): i for i in json.load(f)["items"] if i.get("posted_url")}

    def answered(kind, item_id, last_comment_id=None):
        done = posted.get((kind, str(item_id)))
        return done is not None and (last_comment_id is None or done.get("last_comment_id") == last_comment_id)

    viewer = gh("api", "user", "--jq", ".login").strip()
    data = fetch(args.repo, args.number)

    threads = []
    for t in data["threads"]:
        if t["isResolved"] or not t["comments"] or answered("thread", t["id"], t["last_comment_id"]):
            continue
        t["last_by_viewer"] = t["comments"][-1]["author"] == viewer
        threads.append(t)

    print(json.dumps({
        "head_sha": data["head_sha"],
        "viewer": viewer,
        "threads": threads,
        "reviews": [
            r for r in data["reviews"]
            if r["body"].strip() and r["author"] != viewer and not answered("review", r["id"])
        ],
        "issue_comments": [
            c for c in data["issue_comments"]
            if c["author"] != viewer and not answered("issue_comment", c["id"])
        ],
    }, indent=2))


if __name__ == "__main__":
    main()
