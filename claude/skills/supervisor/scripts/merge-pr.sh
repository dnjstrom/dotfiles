#!/usr/bin/env bash
# Merges a PR through GitHub's asynchronous merge API, the only one that can
# merge a PR in a GitHub stack. For a stacked PR it merges every open PR
# below it too, in one go, so it refuses unless each of them is approved,
# not a draft and not failing CI. Usage:
#   merge-pr.sh [--dry-run] <PR URL>
# Prints one line per PR, bottom first (`#<n> <decision> ci=<state> ...`),
# then the merge's outcome: merged, enqueued (the base branch has a merge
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

# Walk down the base chain to the stack's base branch, collecting the open
# PRs that merge along with the top one.
chain=()
n=$top
while :; do
  pr=$(pr_json "$n")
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
refuse=
for pr in "${chain[@]}"; do
  jq -r "$ci"'
    "#\(.number) \(.reviewDecision // "" | if . == "" then "no_decision" else ascii_downcase end) ci=\(ci)"
    + (if .isDraft then " draft" else "" end)
    + (if .state != "OPEN" then " \(.state | ascii_downcase)" else "" end)' <<<"$pr"
  jq -e "$ci"'.state == "OPEN" and (.isDraft | not) and .reviewDecision == "APPROVED"
    and ci == "green"' <<<"$pr" >/dev/null || refuse=1
done
if [ -n "$refuse" ]; then
  echo "refuse: every PR above needs to be open, ready, approved and green"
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
