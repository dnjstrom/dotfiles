#!/usr/bin/env bash
# Starts an unattended `/review-pr` in a detached tmux window ("rv <repo>#<n>")
# for each PR URL given, unless the PR doesn't need one. With --drain, first
# retries PRs queued by earlier runs. With --rereview, the URLs are PRs whose
# authors asked Daniel to review them again: they're re-reviewed even at a
# head he already reviewed. Prints one line per PR:
#   launched <url>   started a review window
#   queued <url>     SUPERVISOR_MAX_REVIEWS review windows already open; retried
#                    on the next --drain
#   skip <url>: <reason>
#
# A PR is skipped when it's held, closed, a draft, Daniel's own, an ADR
# (Daniel always reviews those himself: its title says ADR or it changes only
# ADR files, so a code PR that also updates an ADR is still reviewed) or being
# reviewed in an open window,
# and (without --rereview) when Daniel already reviewed it at its current head
# commit or a review was launched at that commit. Holds live in $state_dir/holds, one per line: the PR URL, then the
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

# Queue lines are "<url>" or "<url> rereview".
urls=()
if [ "${1:-}" = --drain ]; then
  shift
  while read -r line; do [ -n "$line" ] && urls+=("$line"); done <"$queue"
  : >"$queue"
fi
if [ "${1:-}" = --rereview ]; then
  shift
  for url in "$@"; do urls+=("$url rereview"); done
else
  urls+=("$@")
fi

me=$(gh api user --jq .login)

for entry in "${urls[@]}"; do
  read -r url mode <<<"$entry"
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

  if ! pr=$(gh pr view "$url" --json state,isDraft,author,title,files,headRefOid,reviews 2>/dev/null); then
    echo "skip $url: can't read the PR"
    continue
  fi
  head=$(jq -r '.headRefOid' <<<"$pr")
  reason=$(jq -r --arg me "$me" --arg mode "${mode:-}" '
    .headRefOid as $head
    | if .state != "OPEN" then "\(.state | ascii_downcase)"
    elif .isDraft then "draft"
    elif .author.login == $me then "own PR"
    elif (.title | test("\\bADR\\b"; "i"))
      or (.files | length > 0 and all(.[]; .path | test("(^|/)adrs?/|(^|/)[^/]*\\bADR-[0-9]"; "i")))
      then "ADR, Daniel reviews it himself"
    elif $mode != "rereview" and any(.reviews[]; .author.login == $me and .commit.oid == $head)
      then "already reviewed at head"
    else "" end' <<<"$pr")
  if [ -z "$reason" ] && tmux list-windows -a -F '#{window_name}' | grep -qxF "rv $repo#$number"; then
    reason="review window already open"
  fi
  if [ -z "$reason" ] && [ "$mode" != rereview ] && grep -qx "$url $head" "$launched"; then
    reason="already launched at head"
  fi
  if [ -n "$reason" ]; then
    echo "skip $url: $reason"
    continue
  fi

  running=$(tmux list-windows -a -F '#{window_name}' | grep -c '^rv ' || true)
  if [ "$running" -ge "$max" ]; then
    grep -qx "$entry" "$queue" || echo "$entry" >>"$queue"
    echo "queued $url"
    continue
  fi

  # The window runs claude directly, without a login shell, so load the
  # ~/Dema.ai flake environment (dex, ty) the way an interactive shell would.
  # caffeinate keeps the Mac awake for the review, as zshrc's claude alias does.
  tmux new-window -d -n "rv $repo#$number" -c "$HOME/Dema.ai" \
    "direnv exec '$HOME/Dema.ai' caffeinate -s claude --name 'rv-$repo-$number' '/review-pr $url --unattended'"
  echo "$url $head" >>"$launched"
  echo "launched $url"
done
