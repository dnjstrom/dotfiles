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
#                      (slack-poll.sh, every 3 minutes)
#   poll-error {"poller", "error"}
#       one of those pollers failed twice in a row; printed once per outage
#   poll-recovered {"poller", "since"}
#       it succeeded again after a poll-error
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

# Runs a poller and passes its output on, even when it fails (slack-poll.sh
# records messages as seen before printing them). A failure is reported on
# the second in a row, so a single blip (waking from sleep) stays quiet.
# The marker's mtime is the latest failure: one older than 15 minutes means
# the watcher was off meanwhile, so the failure starts a new outage and is
# reported again, to whoever is watching now.
run_poller() {
  local script=$1 prefix=${2:-} out
  local failing="$state_dir/${script%.sh}-failing" err="$state_dir/${script%.sh}.err"
  if out=$(bash "$dir/$script" 2>"$err"); then
    if [ -e "$failing-reported" ]; then
      jq -n -c --arg p "$script" --arg since "$(cat "$failing")" \
        '{poller: $p, since: $since}' | sed 's/^/poll-recovered /'
    fi
    rm -f "$failing" "$failing-reported"
  else
    if [ ! -s "$failing" ] || [ -n "$(find "$failing" -mmin +15)" ]; then
      date +%Y-%m-%dT%H:%M:%S%z >"$failing"
      rm -f "$failing-reported"
    elif [ ! -e "$failing-reported" ]; then
      jq -n -c --arg p "$script" --rawfile e "$err" \
        '{poller: $p, error: ($e | rtrimstr("\n"))[:300]}' | sed 's/^/poll-error /'
      touch "$failing-reported"
    fi
    touch "$failing"
  fi
  [ -z "$out" ] || sed "s/^/$prefix/" <<<"$out"
}

poll() {
  local next_slack=0 now
  while kill -0 $$ 2>/dev/null; do
    run_poller prs.sh 'pr '
    run_poller requests.sh
    now=$(date +%s)
    if [ "$now" -ge "$next_slack" ]; then
      run_poller slack-poll.sh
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
