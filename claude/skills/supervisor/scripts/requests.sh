#!/usr/bin/env bash
# Prints one line per pending GitHub review request to Daniel himself on an
# open PR in the demaai org (not Daniel's own, a draft or a bot's):
#   review {"url", "title", "author", "head", "requestedAt"}
#       Daniel hasn't reviewed the PR yet
#   rereview {...}
#       Daniel reviewed it before, and the author re-requested his review
#       after his latest review
# Each request is printed once. Requests to Daniel's teams (e.g.
# demaai/fullstack) don't count: they cover most org PRs, and Slack asks carry
# those. Answered threads alone don't count either: authors may reply while
# still working on the PR. Run by watch.sh; the supervisor starts a review for
# each line.
set -euo pipefail

state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
state="$state_dir/requests.json"
mkdir -p "$state_dir"

me=$(gh api user --jq .login)

# user-review-requested: matches only requests to Daniel himself, not to his
# teams. Fetched apart from the jq below, so a GraphQL error stops the
# script with gh's message rather than jq's.
response=$(gh api graphql \
  -f q="is:pr is:open org:demaai user-review-requested:$me -author:$me draft:false" \
  -f query='
  query($q: String!) {
    search(query: $q, type: ISSUE, first: 100) {
      nodes {
        ... on PullRequest {
          url title author { __typename login } headRefOid
          timelineItems(itemTypes: [REVIEW_REQUESTED_EVENT, PULL_REQUEST_REVIEW], last: 100) {
            nodes {
              ... on ReviewRequestedEvent { createdAt requestedReviewer { ... on User { login } } }
              ... on PullRequestReview { state submittedAt author { login } }
            }
          }
        }
      }
    }
  }')
current=$(jq -c --arg me "$me" '
    [.data.search.nodes[] | select(.url and .author.__typename != "Bot")
      | .timelineItems.nodes as $items
      | ([$items[] | select(.requestedReviewer.login == $me) | .createdAt] | max) as $requested
      | ([$items[] | select(.author.login == $me and .state != "PENDING") | .submittedAt] | max) as $reviewed
      | select($requested != null and $requested > $reviewed)
      | {key: .url, value: {kind: (if $reviewed then "rereview" else "review" end),
          title, author: .author.login, head: .headRefOid, requestedAt: $requested}}]
    | from_entries' <<<"$response")

previous=$(cat "$state" 2>/dev/null || echo '{}')

# "printed" is the last request printed per PR, so each request is printed once.
next=$(jq -c -n --argjson cur "$current" --argjson prev "$previous" '
  $cur | with_entries(
    .value.printed = ($prev[.key].printed // null)
    | .value.due = (.value.printed != .value.requestedAt))')

jq -r 'to_entries[] | select(.value.due)
  | "\(.value.kind) \({url: .key, title: .value.title, author: .value.author,
      head: .value.head, requestedAt: .value.requestedAt} | tojson)"' <<<"$next"

jq -c 'map_values({printed: .requestedAt})' <<<"$next" \
  >"$state.tmp" && mv "$state.tmp" "$state"
