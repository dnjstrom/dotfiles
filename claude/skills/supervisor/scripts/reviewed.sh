#!/usr/bin/env bash
# Prints one JSON line per open PR (in the demaai org, not Daniel's own) that
# Daniel reviewed without approving and whose author has responded: every
# thread Daniel started is resolved or ends in someone else's reply, and
# something happened since his last review (new commits or replies).
#   {"url", "title", "author", "head"}
# Each state (head and latest reply) is printed once. Run by watch.sh; the
# supervisor starts a re-review for each line.
set -euo pipefail

state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
state="$state_dir/rereview.json"
mkdir -p "$state_dir"

me=$(gh api user --jq .login)

current=$(gh api graphql -f q="is:pr is:open org:demaai reviewed-by:$me -author:$me draft:false" \
  -f me="$me" -f query='
  query($q: String!, $me: String!) {
    search(query: $q, type: ISSUE, first: 100) {
      nodes {
        ... on PullRequest {
          url title author { login } headRefOid
          reviews(author: $me, last: 1) { nodes { state submittedAt commit { oid } } }
          reviewThreads(first: 100) {
            nodes {
              isResolved
              first: comments(first: 1) { nodes { author { login } } }
              last: comments(last: 1) { nodes { author { login } createdAt } }
            }
          }
        }
      }
    }
  }' | jq -c --arg me "$me" '
    [.data.search.nodes[] | select(.url)
      | (.reviews.nodes[0] // null) as $mine
      | select($mine != null and $mine.state != "APPROVED")
      | [.reviewThreads.nodes[] | select(.first.nodes[0].author.login == $me)] as $threads
      | ([$threads[] | .last.nodes[0] | select(.author.login != $me) | .createdAt] | max) as $reply
      | {key: .url, value: {
          title, author: .author.login, head: .headRefOid,
          pushed: (.headRefOid != $mine.commit.oid),
          replied: ($reply != null and $reply > $mine.submittedAt),
          answered: (($threads | length) > 0 and all($threads[];
            .isResolved or .last.nodes[0].author.login != $me)),
          mark: "\(.headRefOid) \($reply // "")"}}]
    | from_entries')

previous=$(cat "$state" 2>/dev/null || echo '{}')

# "printed" is the last state printed per PR, so each state is printed once.
next=$(jq -c -n --argjson cur "$current" --argjson prev "$previous" '
  $cur | with_entries(
    .value.printed = ($prev[.key].printed // null)
    | .value.due = (.value.printed != .value.mark
        and .value.answered and (.value.pushed or .value.replied)))')

jq -c 'to_entries[] | select(.value.due)
  | {url: .key, title: .value.title, author: .value.author, head: .value.head}' <<<"$next"

jq -c 'map_values({printed: (if .due then .mark else .printed end)})' <<<"$next" \
  >"$state.tmp" && mv "$state.tmp" "$state"
