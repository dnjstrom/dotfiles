#!/usr/bin/env bash
# Prints one JSON line per PR of Daniel's (in the demaai org, updated in the
# last 14 days) that changed since the previous run: new reviews, new
# unresolved review threads, new comments, CI finishing, conflicting with or
# falling behind its base, becoming ready to merge, merging or closing.
# Ready to merge means out of draft, approved, CI green (or no checks), no
# unresolved threads, no conflict and, in repos that run the Claude review
# bot (.github/workflows/claude-code-review.y{,a}ml), a review by claude[bot] of
# the head commit: an approval from demmy-approver or a person can come
# before the bot has posted its findings.
# With --all, prints every open PR's current state instead, without
# recording it, so the changes still reach the next plain run. One paginated
# GraphQL search per run, so it's cheap to call on every tick.
set -euo pipefail

state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
state="$state_dir/prs.json"
mkdir -p "$state_dir"

me=$(gh api user --jq .login)
# BSD date by full path; GNU date (nix dev shells) lacks -v.
since=$(/bin/date -v-14d +%Y-%m-%d)

# 20 PRs a page: with 100, the nested reviews, threads and comments exceed
# GitHub's per-query resource limit once there are enough active PRs.
# Fetched apart from the jq below, so a GraphQL error stops the script with
# gh's message rather than jq's.
response=$(gh api graphql --paginate -f q="is:pr author:$me org:demaai updated:>=$since" -f query='
  query($q: String!, $endCursor: String) {
    search(query: $q, type: ISSUE, first: 20, after: $endCursor) {
      pageInfo { hasNextPage endCursor }
      nodes {
        ... on PullRequest {
          url title state isDraft reviewDecision mergeable mergeStateStatus headRefOid
          repository {
            botYml: object(expression: "HEAD:.github/workflows/claude-code-review.yml") { oid }
            botYaml: object(expression: "HEAD:.github/workflows/claude-code-review.yaml") { oid }
          }
          reviews(last: 50) { nodes { author { login } state commit { oid } } }
          reviewThreads(first: 100) { nodes { isResolved } }
          comments(last: 100) { nodes { author { login } } }
          commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
        }
      }
    }
  }')
current=$(jq -c -s --arg me "$me" '
    [.[].data.search.nodes[] | select(.url) | . as $pr | {
      key: .url,
      value: {
        title, state, draft: .isDraft, decision: .reviewDecision,
        merge: (if .mergeable == "CONFLICTING" then "conflicting with base"
          elif .mergeStateStatus == "BEHIND" then "behind base" else null end),
        ci: (.commits.nodes[0].commit.statusCheckRollup.state // null),
        reviews: [.reviews.nodes[] | select(.author.login != $me)
          | "\(.state) by \(.author.login)"],
        unresolved: ([.reviewThreads.nodes[] | select(.isResolved | not)] | length),
        comments: ([.comments.nodes[] | select(.author.login != $me)] | length),
        botReviewed: (.repository.botYml == null and .repository.botYaml == null or any(.reviews.nodes[];
          .author.login == "claude" and .commit.oid == $pr.headRefOid))
      }
    }
    | .value |= . + {landable: (.state == "OPEN" and (.draft | not)
        and .decision == "APPROVED" and (.ci == null or .ci == "SUCCESS")
        and .unresolved == 0 and .merge != "conflicting with base" and .botReviewed)}
    ] | from_entries' <<<"$response")

if [ "${1:-}" = --all ]; then
  jq -c 'to_entries[] | select(.value.state == "OPEN") | {url: .key} + .value' <<<"$current"
  exit 0
else
  previous=$(cat "$state" 2>/dev/null || echo '{}')
  jq -c -n --argjson cur "$current" --argjson prev "$previous" '
    $cur | to_entries[] | .key as $url | .value as $c | ($prev[$url] // null) as $p
    | select($p != null)
    | [
        (if $c.state != $p.state then "now \($c.state | ascii_downcase)" else empty end),
        ($c.reviews[($p.reviews | length):][] | "review: \(.)"),
        (if $c.unresolved > $p.unresolved then "\($c.unresolved - $p.unresolved) new unresolved thread(s)" else empty end),
        (if $c.comments > $p.comments then "\($c.comments - $p.comments) new comment(s)" else empty end),
        (if $c.ci != $p.ci and ($c.ci | IN("SUCCESS", "FAILURE", "ERROR")) then "CI \($c.ci | ascii_downcase)" else empty end),
        (if $c.decision != $p.decision and $c.decision != null then "decision \($c.decision | ascii_downcase)" else empty end),
        (if $c.state == "OPEN" and $c.merge != null and $c.merge != $p.merge then $c.merge else empty end),
        (if $c.landable and ($p.landable | not) then "ready to merge" else empty end)
      ] as $changes
    | select($changes | length > 0)
    | {url: $url, title: $c.title, changes: $changes}'
fi

# Keep closed PRs' last state so their merge or close is reported once.
jq -c -n --argjson cur "$current" --argjson prev "$(cat "$state" 2>/dev/null || echo '{}')" \
  '$prev + $cur' >"$state.tmp" && mv "$state.tmp" "$state"
