#!/usr/bin/env bash
# Starts an unattended `/ship` for one Linear ticket in a detached tmux
# window, unless a session for it is already running. Usage:
#   ship-window.sh <ticket ID> <window name> [brief path]
# Prints one line:
#   launched <ticket> in "<window name>"
#   skip <ticket>: <reason>
set -euo pipefail

if [ $# -lt 2 ]; then
  echo "usage: ship-window.sh <ticket ID> <window name> [brief path]" >&2
  exit 2
fi
ticket=$1
name=$2
brief=${3:-}

if ! [[ $ticket =~ ^[A-Z][A-Z0-9]*-[0-9]+$ ]]; then
  echo "skip $ticket: not a Linear ticket ID"
  exit 0
fi
if [ -n "$brief" ] && [ ! -f "$brief" ]; then
  echo "skip $ticket: brief $brief doesn't exist"
  exit 0
fi

# The session's name is ship-<ticket>, which the supervisor's sessions.sh
# reads as an unattended ship run. A session already named after the ticket
# (interactive ones are, e.g. "exp-1584") works in the same stack, so skip.
session="ship-$ticket"
if running=$(claude agents --json | jq -e -r --arg t "$ticket" '
  [.[] | .name // "" | select(ascii_downcase | . == ($t | ascii_downcase) or . == ("ship-" + $t | ascii_downcase))]
  | first' 2>/dev/null); then
  echo "skip $ticket: session $running already running"
  exit 0
fi

prompt="/ship $ticket --unattended"
[ -n "$brief" ] && prompt+=" --brief $brief"

# The window runs claude directly, without a login shell, so load the
# ~/Dema.ai flake environment (dex, ty) the way an interactive shell would.
# caffeinate keeps the Mac awake for the run, as zshrc's claude alias does.
tmux new-window -d -n "$name" -c "$HOME/Dema.ai" \
  "direnv exec '$HOME/Dema.ai' caffeinate -s claude --name '$session' '$prompt'"
echo "launched $ticket in \"$name\""
