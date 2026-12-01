#!/usr/bin/env bash
# Prints one JSON line per open PR (in the demaai org, not Daniel's own) whose
# author re-requested Daniel's review: Daniel reviewed it before, and a review
# request to him, made after his latest review, is still pending.
#   {"url", "title", "author", "head", "requestedAt"}
# Each request is printed once. Answered threads alone don't count: authors
# may reply while still working on the PR. Run by watch.sh; the supervisor
# starts a re-review for each line.
set -euo pipefail

state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
state="$state_dir/rereview.json"
mkdir -p "$state_dir"

me=$(gh api user --jq .login)

# user-review-requested: matches only requests to Daniel himself, not to his
# teams, which is what GitHub's "Re-request review" creates.
current=$(gh api graphql \
  -f q="is:pr is:open org:demaai user-review-requested:$me reviewed-by:$me -author:$me draft:false" \
  -f query='
  query($q: String!) {
    search(query: $q, type: ISSUE, first: 100) {
      nodes {
        ... on PullRequest {
          url title author { login } headRefOid
          timelineItems(itemTypes: [REVIEW_REQUESTED_EVENT, PULL_REQUEST_REVIEW], last: 100) {
            nodes {
              ... on ReviewRequestedEvent { createdAt requestedReviewer { ... on User { login } } }
              ... on PullRequestReview { state submittedAt author { login } }
            }
          }
        }
      }
    }
  }' | jq -c --arg me "$me" '
    [.data.search.nodes[] | select(.url)
      | .timelineItems.nodes as $items
      | ([$items[] | select(.requestedReviewer.login == $me) | .createdAt] | max) as $requested
      | ([$items[] | select(.author.login == $me and .state != "PENDING") | .submittedAt] | max) as $reviewed
      | select($requested != null and $requested > $reviewed)
      | {key: .url, value: {title, author: .author.login, head: .headRefOid, requestedAt: $requested}}]
    | from_entries')

previous=$(cat "$state" 2>/dev/null || echo '{}')

# "printed" is the last request printed per PR, so each request is printed once.
next=$(jq -c -n --argjson cur "$current" --argjson prev "$previous" '
  $cur | with_entries(
    .value.printed = ($prev[.key].printed // null)
    | .value.due = (.value.printed != .value.requestedAt))')

jq -c 'to_entries[] | select(.value.due)
  | {url: .key, title: .value.title, author: .value.author, head: .value.head,
     requestedAt: .value.requestedAt}' <<<"$next"

jq -c 'map_values({printed: .requestedAt})' <<<"$next" \
  >"$state.tmp" && mv "$state.tmp" "$state"
