#!/usr/bin/env bash
# Prints one JSON line per open PR of Daniel's in the demaai org (or per PR
# URL given as an argument): its base and head, draft state, review
# decision, whether it conflicts with its base, how many base commits it
# lacks, its GitHub stack, and whether a push would dismiss an approval.
# Stacked PRs come bottom first, so updating in output order carries each
# update up the stack.
set -euo pipefail

if [ $# -gt 0 ]; then
  urls=("$@")
else
  # Personal repos (dnjstrom/*) stay out: only the demaai org.
  urls=()
  while read -r url; do urls+=("$url"); done < <(gh search prs --owner demaai \
    --author @me --state open --limit 100 --json url --jq '.[].url')
fi

# The ${…+…} form keeps bash 3.2's set -u happy when no PRs are open.
for url in ${urls[@]+"${urls[@]}"}; do
  case $url in
    https://github.com/demaai/*/pull/*) ;;
    *) echo "skip $url: not a demaai PR" >&2; continue ;;
  esac
  repo=$(sed -E 's#https://github.com/([^/]+/[^/]+)/pull/.*#\1#' <<<"$url")
  number=${url##*/}

  # GitHub computes mergeability lazily; UNKNOWN means it hasn't yet.
  for _ in 1 2 3 4 5; do
    view=$(gh pr view "$url" --json url,title,state,isDraft,reviewDecision,mergeable,baseRefName,headRefName,headRefOid)
    [ "$(jq -r .mergeable <<<"$view")" != UNKNOWN ] && break
    sleep 3
  done

  base=$(jq -r .baseRefName <<<"$view")
  head_sha=$(jq -r .headRefOid <<<"$view")
  default=$(gh api "repos/$repo" --jq .default_branch)
  stack=$(gh api "repos/$repo/pulls/$number" --jq '.stack // null | if . then {id, position, size} else null end | tojson')
  # mergeStateStatus only says BEHIND where the base requires up-to-date
  # branches, which no demaai repo does, so count the missing commits.
  behind=$(gh api "repos/$repo/compare/$(jq -rn --arg b "$base" '$b | @uri')...$head_sha?per_page=1" \
    --jq .behind_by)

  jq -c -n --argjson v "$view" --arg repo "$repo" --argjson number "$number" \
    --arg default "$default" --argjson stack "$stack" --argjson behind "$behind" '
    ($v.reviewDecision == "APPROVED" and $v.baseRefName == $default) as $at_stake
    | {
        url: $v.url, title: $v.title, repo: $repo, number: $number,
        state: $v.state, draft: $v.isDraft, decision: $v.reviewDecision,
        base: $v.baseRefName, head: $v.headRefName, headSha: $v.headRefOid,
        defaultBranch: $default, stack: $stack,
        mergeable: $v.mergeable, behindBy: $behind,
        sync: (if $v.mergeable == "CONFLICTING" then "conflicting"
          elif $behind > 0 then "behind" else "up to date" end),
        # A push to a PR into the default branch dismisses its approval;
        # one into another PR'"'"'s branch (higher in a stack) keeps it.
        approvalAtStake: $at_stake
      }'
done | jq -s -c 'sort_by(.repo, (.stack.id // 0), (.stack.position // 0)) | .[]'
