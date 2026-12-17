#!/usr/bin/env bash
# Merges a PR through GitHub's asynchronous merge API, the only one that can
# merge a PR in a GitHub stack. For a stacked PR it merges every open PR
# below it too, in one go, so it refuses unless each of them is approved,
# not a draft, green and, in repos that run the Claude review bot, reviewed
# by it at its head commit (an approval can come before the bot's findings).
# Usage:
#   merge-pr.sh [--dry-run] <PR URL>
# Prints one line per PR, bottom first (`#<n> <decision> ci=<state> bot=<…> ...`,
# with `lacks-below` when its branch doesn't contain the PR below it, which
# GitHub refuses to merge: merge from a PR below it instead), then the
# merge's outcome: merged, enqueued (the base branch has a merge
# queue) or failed, with GitHub's message. Exits 1 when it refuses or the
# merge fails.
set -euo pipefail

dry_run=
if [ "${1:-}" = --dry-run ]; then
  dry_run=1
  shift
fi
if [ $# -ne 1 ] || ! [[ $1 =~ ^https://github.com/([^/]+/[^/]+)/pull/([0-9]+) ]]; then
  echo "usage: merge-pr.sh [--dry-run] <PR URL>" >&2
  exit 2
fi
repo=${BASH_REMATCH[1]}
top=${BASH_REMATCH[2]}

pr_json() {
  gh pr view "$1" -R "$repo" \
    --json number,state,isDraft,reviewDecision,baseRefName,headRefName,headRefOid,statusCheckRollup
}

stack_base=$(gh api "repos/$repo/pulls/$top" --jq '.stack.base.ref // ""')
# Outside a GitHub stack, merging a PR whose base isn't the default branch
# merges it into its base PR's branch alone, not into the default branch.
if [ -z "$stack_base" ]; then
  default=$(gh api "repos/$repo" --jq .default_branch)
  top_base=$(gh pr view "$top" -R "$repo" --json baseRefName --jq .baseRefName)
  if [ "$top_base" != "$default" ]; then
    echo "refuse: #$top's base is $top_base, not $default, and GitHub reports no stack for it; merge the PRs below it first"
    exit 1
  fi
fi
# Repos that run the Claude review bot call it from this workflow.
has_bot=false
for ext in yml yaml; do
  gh api "repos/$repo/contents/.github/workflows/claude-code-review.$ext" --silent 2>/dev/null &&
    has_bot=true
done

# The bot's latest review of the PR's head commit, if any.
bot_review() {
  gh api "repos/$repo/pulls/$1/reviews" --paginate \
    --jq "[.[] | select(.user.login == \"claude[bot]\" and .commit_id == \"$2\")] | length > 0" |
    jq -s 'any'
}

# Walk down the base chain to the stack's base branch, collecting the open
# PRs that merge along with the top one.
chain=()
n=$top
while :; do
  pr=$(pr_json "$n")
  bot=true
  [ "$has_bot" = false ] || bot=$(bot_review "$n" "$(jq -r .headRefOid <<<"$pr")")
  pr=$(jq -c --argjson bot "$bot" '. + {botReviewed: $bot}' <<<"$pr")
  chain=("$pr" "${chain[@]}")
  base=$(jq -r .baseRefName <<<"$pr")
  [ -z "$stack_base" ] || [ "$base" = "$stack_base" ] && break
  n=$(gh pr list -R "$repo" --head "$base" --state open --json number --jq '.[0].number // empty')
  [ -n "$n" ] || break
done

# A check run has a conclusion once it completes; a commit status has a state.
ci='def ci: [.statusCheckRollup // [] | .[]
  | if (.conclusion // "") != "" then .conclusion else (.state // "PENDING") end]
  | if any(.[]; IN("SUCCESS", "NEUTRAL", "SKIPPED") | not) then
      (if any(.[]; IN("PENDING", "EXPECTED")) then "pending" else "failing" end)
    else "green" end;'
# GitHub merges a stack only when each branch contains the one below it.
below_head=
for i in "${!chain[@]}"; do
  head_sha=$(jq -r .headRefOid <<<"${chain[$i]}")
  lacks=false
  if [ -n "$below_head" ]; then
    behind=$(gh api "repos/$repo/compare/$below_head...$head_sha" --jq .behind_by)
    [ "$behind" = 0 ] || lacks=true
  fi
  chain[i]=$(jq -c --argjson lacks "$lacks" '. + {lacksBelow: $lacks}' <<<"${chain[$i]}")
  below_head=$head_sha
done

refuse=
for pr in "${chain[@]}"; do
  jq -r "$ci"'
    "#\(.number) \(.reviewDecision // "" | if . == "" then "no_decision" else ascii_downcase end) ci=\(ci)"
    + " bot=\(if .botReviewed then "reviewed" else "pending" end)"
    + (if .isDraft then " draft" else "" end)
    + (if .lacksBelow then " lacks-below" else "" end)
    + (if .state != "OPEN" then " \(.state | ascii_downcase)" else "" end)' <<<"$pr"
  jq -e "$ci"'.state == "OPEN" and (.isDraft | not) and .reviewDecision == "APPROVED"
    and ci == "green" and .botReviewed and (.lacksBelow | not)' <<<"$pr" >/dev/null || refuse=1
done
if [ -n "$refuse" ]; then
  echo "refuse: every PR above needs to be open, ready, approved, green, reviewed by the Claude review bot at its head and contain the PR below it"
  exit 1
fi
[ -n "$dry_run" ] && { echo "dry run: would merge"; exit 0; }

# Pinning the head SHA keeps a push after the checks above from merging
# unreviewed commits. merge_action=default uses the merge queue where the
# base branch has one. The queue refuses a merge_method ("Custom merge params
# are not supported"), so it's only sent for direct merges.
head=$(jq -r .headRefOid <<<"${chain[-1]}")
base=$(jq -r .baseRefName <<<"${chain[0]}")
method=(-f merge_method=squash)
gh api "repos/$repo/rules/branches/$base" --jq 'any(.[]; .type == "merge_queue")' |
  grep -q true && method=()
result=$(gh api -X PUT "repos/$repo/pulls/$top/merge-async" \
  ${method[@]+"${method[@]}"} -f merge_action=default -f sha="$head")
uuid=$(jq -r '.details.uuid // empty' <<<"$result")
while [ "$(jq -r .status <<<"$result")" = pending ] && [ -n "$uuid" ]; do
  sleep 5
  result=$(gh api "repos/$repo/pulls/$top/merge-async/$uuid")
done
status=$(jq -r .status <<<"$result")
echo "$status: $(jq -r '.details.message // ""' <<<"$result")"
[ "$status" != failed ]
