#!/usr/bin/env bash
# Starts an unattended `/review-pr` in a detached tmux window ("rv <repo>#<n>")
# for each PR URL given, unless the PR doesn't need one. With --drain, first
# retries PRs queued by earlier runs. Prints one line per PR:
#   launched <url>   started a review window
#   queued <url>     SUPERVISOR_MAX_REVIEWS review windows already open; retried
#                    on the next --drain
#   skip <url>: <reason>
#
# A PR is skipped when it's held, closed, a draft, Daniel's own, already
# reviewed by Daniel at its current head commit, or already launched at that
# commit. Holds live in $state_dir/holds, one per line: the PR URL, then the
# condition for lifting it (e.g. "until Jungha asks for a review in Slack").
# The supervisor adds and removes them.
set -euo pipefail

state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
queue="$state_dir/review-queue"
launched="$state_dir/reviews-launched"
holds="$state_dir/holds"
max="${SUPERVISOR_MAX_REVIEWS:-10}"
mkdir -p "$state_dir"
touch "$queue" "$launched" "$holds"

urls=()
if [ "${1:-}" = --drain ]; then
  shift
  while read -r url; do [ -n "$url" ] && urls+=("$url"); done <"$queue"
  : >"$queue"
fi
urls+=("$@")

me=$(gh api user --jq .login)

for url in "${urls[@]}"; do
  if ! [[ $url =~ ^https://github\.com/([^/]+)/([^/]+)/pull/([0-9]+) ]]; then
    echo "skip $url: not a PR URL"
    continue
  fi
  repo=${BASH_REMATCH[2]}
  number=${BASH_REMATCH[3]}
  url="https://github.com/${BASH_REMATCH[1]}/$repo/pull/$number"

  if hold=$(grep -m1 -F "$url " "$holds" || grep -m1 -x -F "$url" "$holds"); then
    echo "skip $url: held${hold#"$url"}"
    continue
  fi

  if ! pr=$(gh pr view "$url" --json state,isDraft,author,headRefOid,reviews 2>/dev/null); then
    echo "skip $url: can't read the PR"
    continue
  fi
  head=$(jq -r '.headRefOid' <<<"$pr")
  reason=$(jq -r --arg me "$me" '
    .headRefOid as $head
    | if .state != "OPEN" then "\(.state | ascii_downcase)"
    elif .isDraft then "draft"
    elif .author.login == $me then "own PR"
    elif any(.reviews[]; .author.login == $me and .commit.oid == $head) then "already reviewed at head"
    else "" end' <<<"$pr")
  if [ -z "$reason" ] && grep -qx "$url $head" "$launched"; then
    reason="already launched at head"
  fi
  if [ -n "$reason" ]; then
    echo "skip $url: $reason"
    continue
  fi

  running=$(tmux list-windows -a -F '#{window_name}' | grep -c '^rv ' || true)
  if [ "$running" -ge "$max" ]; then
    grep -qx "$url" "$queue" || echo "$url" >>"$queue"
    echo "queued $url"
    continue
  fi

  # The window runs claude directly, without a login shell, so load the
  # ~/Dema.ai flake environment (dex, ty) the way an interactive shell would.
  # caffeinate keeps the Mac awake for the review, as zshrc's claude alias
  # does. CLAUDE_UNATTENDED_REVIEW tells the Stop hook not to auto-continue.
  tmux new-window -d -n "rv $repo#$number" -c "$HOME/Dema.ai" \
    -e CLAUDE_UNATTENDED_REVIEW=1 \
    "direnv exec '$HOME/Dema.ai' caffeinate -s claude --name 'rv-$repo-$number' '/review-pr $url --unattended'"
  echo "$url $head" >>"$launched"
  echo "launched $url"
done
