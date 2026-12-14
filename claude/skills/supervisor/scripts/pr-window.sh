#!/usr/bin/env bash
# Starts a session for one of Daniel's ready PRs that no session owns, in a
# detached tmux window ("pr <repo>#<n>") running `/address-pr-comments`. The
# session owns the PR from then on: the supervisor sends it the PR's news and
# asks it to land it. Usage:
#   pr-window.sh <PR URL>
# Prints `launched <url>`, or `skip <url>: <reason>` when the window is
# already open.
set -euo pipefail

if [ $# -ne 1 ] || ! [[ $1 =~ ^https://github\.com/([^/]+)/([^/]+)/pull/([0-9]+) ]]; then
  echo "usage: pr-window.sh <PR URL>" >&2
  exit 2
fi
repo=${BASH_REMATCH[2]}
number=${BASH_REMATCH[3]}
url="https://github.com/${BASH_REMATCH[1]}/$repo/pull/$number"
name="pr $repo#$number"

if tmux list-windows -a -F '#{window_name}' | grep -qxF "$name"; then
  echo "skip $url: window already open"
  exit 0
fi

# As in review-window.sh: load the ~/Dema.ai flake environment, since the
# window runs claude without a login shell, and keep the Mac awake.
tmux new-window -d -n "$name" -c "$HOME/Dema.ai" \
  "direnv exec '$HOME/Dema.ai' caffeinate -s claude --name 'pr-$repo-$number' '/address-pr-comments $url'"
echo "launched $url"
