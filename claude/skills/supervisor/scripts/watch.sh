#!/usr/bin/env bash
# Streams the supervisor's events, one line each, for the Monitor tool:
#   session {"ts", "event", "sessionId", "pane"}
#       a session ended its turn ("done") or shows a permission dialog
#       ("needs-input"), as logged by claude/agent-state-hook.sh
#   pr {...}           a PR of Daniel's changed (prs.sh, every 90 s)
#   review {...}       someone requested Daniel's review on GitHub
#   rereview {...}     the author of a PR Daniel reviewed re-requested his
#                      review on GitHub (requests.sh, every 90 s)
#   slack {...}        a new message with PR links in the review channels
#   slack-error {...}  (slack-poll.sh, every 3 minutes)
#
# Session events are held for SUPERVISOR_EVENT_DELAY seconds (default 180)
# and dropped when the session gets a new prompt meanwhile, so the supervisor
# doesn't step in while Daniel is reading. Events older than 30 minutes are
# left to the tick. Exits straight away when another watcher is running, so
# the supervisor can arm it on every tick.
set -euo pipefail

dir=$(dirname "$0")
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
events="$state_dir/events.jsonl"
seen_file="$state_dir/events-seen"
pidfile="$state_dir/watch.pid"
delay="${SUPERVISOR_EVENT_DELAY:-180}"
mkdir -p "$state_dir"
touch "$events"

if [ -s "$pidfile" ] && ps -o command= -p "$(cat "$pidfile")" 2>/dev/null | grep -q watch.sh; then
  exit 0
fi
echo $$ >"$pidfile"
trap 'pkill -P $$ 2>/dev/null || true' EXIT

# Resume after the last event read; start the log over once it's all read
# and has grown large.
lines=$(wc -l <"$events" | tr -d ' ')
seen=$(cat "$seen_file" 2>/dev/null || echo 0)
[ "$seen" -le "$lines" ] || seen=0
if [ "$seen" -eq "$lines" ] && [ "$lines" -gt 5000 ]; then
  : >"$events"
  seen=0
fi

poll() {
  local next_slack=0 now
  while kill -0 $$ 2>/dev/null; do
    bash "$dir/prs.sh" | sed 's/^/pr /' || true
    bash "$dir/requests.sh" || true
    now=$(date +%s)
    if [ "$now" -ge "$next_slack" ]; then
      bash "$dir/slack-poll.sh" || true
      next_slack=$((now + 180))
    fi
    sleep 90
  done
}
poll &

pending='{}'
while :; do
  if IFS= read -r -t 15 line; then
    seen=$((seen + 1))
    echo "$seen" >"$seen_file"
    pending=$(jq -c --argjson e "$line" --argjson now "$(date +%s)" '
      if $e.ts < $now - 1800 then .
      elif $e.event == "running" then del(.[$e.sessionId])
      else .[$e.sessionId] = $e end' <<<"$pending" 2>/dev/null || echo "$pending")
  elif [ $? -le 128 ]; then
    echo "watch.sh: event log reader ended" >&2
    exit 1
  fi
  now=$(date +%s)
  jq -r --argjson now "$now" --argjson d "$delay" \
    '.[] | select(.ts <= $now - $d) | "session \(tojson)"' <<<"$pending"
  pending=$(jq -c --argjson now "$now" --argjson d "$delay" \
    'with_entries(select(.value.ts > $now - $d))' <<<"$pending")
done < <(tail -n +"$((seen + 1))" -F "$events")
