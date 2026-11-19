#!/usr/bin/env bash
# Prints one JSON line per open PR (in the demaai org, not Daniel's own) that
# Daniel reviewed without approving and whose author has pushed since:
#   {"url", "title", "author", "head"}
# A head is printed once, after it has stayed unchanged for
# SUPERVISOR_REREVIEW_SETTLE seconds (default 900) so the author can finish
# pushing, and its CI has finished or has run for an hour. Run by watch.sh;
# the supervisor starts a re-review for each line.
set -euo pipefail

state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
state="$state_dir/rereview.json"
settle="${SUPERVISOR_REREVIEW_SETTLE:-900}"
mkdir -p "$state_dir"

me=$(gh api user --jq .login)

current=$(gh api graphql -f q="is:pr is:open org:demaai reviewed-by:$me -author:$me draft:false" \
  -f me="$me" -f query='
  query($q: String!, $me: String!) {
    search(query: $q, type: ISSUE, first: 100) {
      nodes {
        ... on PullRequest {
          url title author { login } headRefOid
          commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
          reviews(author: $me, last: 1) { nodes { state commit { oid } } }
        }
      }
    }
  }' | jq -c '
    [.data.search.nodes[] | select(.url)
      | (.reviews.nodes[0] // null) as $mine
      | select($mine != null and $mine.state != "APPROVED"
          and $mine.commit.oid != .headRefOid)
      | {key: .url, value: {
          title, author: .author.login, head: .headRefOid,
          ci: (.commits.nodes[0].commit.statusCheckRollup.state // null)}}]
    | from_entries')

previous=$(cat "$state" 2>/dev/null || echo '{}')
now=$(date +%s)

# Carry over when each head was first seen and whether it was printed; a new
# head starts the settle time over. "due" marks heads to print now.
next=$(jq -c -n --argjson cur "$current" --argjson prev "$previous" \
  --argjson now "$now" --argjson settle "$settle" '
  $cur | with_entries(
    ($prev[.key] // null) as $p
    | .value += (if $p != null and $p.head == .value.head
        then {since: $p.since, printed: $p.printed}
        else {since: $now, printed: false} end)
    | .value.due = (.value.printed == false and .value.since <= $now - $settle
        and ((.value.ci | IN("PENDING", "EXPECTED") | not) or .value.since <= $now - 3600)))')

jq -c 'to_entries[] | select(.value.due)
  | {url: .key, title: .value.title, author: .value.author, head: .value.head}' <<<"$next"

jq -c 'map_values(.printed = (.printed or .due) | del(.due))' <<<"$next" \
  >"$state.tmp" && mv "$state.tmp" "$state"
