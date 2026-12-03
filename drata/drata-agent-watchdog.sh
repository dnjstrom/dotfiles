# Run by launchd every minute: relaunches the Drata Agent when it isn't
# running. When it stopped during this login session (rather than at logout
# or shutdown), also saves what the agent and macOS recorded around the
# stop, before macOS's log rotates it away, and posts a notification. The
# agent has no verbose mode, so this is the most there is to capture.
# Uses only tools that ship with macOS, so it also runs outside this repo.

app="Drata Agent"
agent_log="$HOME/Library/Logs/drata-agent/main.log"
dir="$HOME/Library/Logs/drata-agent-watchdog"
# "<loginwindow pid> <time>" from the last run that saw the agent running.
# loginwindow is started anew for each login, so its pid tells a stop
# within the session apart from one at logout or shutdown.
last_seen="$dir/last-seen"

mkdir -p "$dir"
exec 2>>"$dir/watchdog.log"

session=$(pgrep -u "$(id -u)" -x loginwindow | head -n 1 || true)

# A self-update restarts the agent within about ten seconds; give it the
# chance before calling it stopped.
if pgrep -xq "$app" || { sleep 20 && pgrep -xq "$app"; }; then
  echo "$session $(date +%s)" >"$last_seen"
  exit 0
fi

open -g -a "$app" || true

seen_session=""
seen_at=""
if [ -f "$last_seen" ]; then
  read -r seen_session seen_at <"$last_seen" || true
fi

if [ -n "$session" ] && [ "$seen_session" = "$session" ]; then
  report="$dir/$(date +%Y-%m-%dT%H%M%S)"
  mkdir -p "$report"
  since=$(date -r "$((seen_at - 60))" '+%Y-%m-%d %H:%M:%S')

  if [ -f "$agent_log" ]; then
    tail -n 60 "$agent_log" >"$report/main.log"
  fi
  # Crash reports written since the agent was last seen running.
  find "$HOME/Library/Logs/DiagnosticReports" /Library/Logs/DiagnosticReports \
    -iname '*drata*' -newer "$last_seen" -exec cp {} "$report/" \; 2>/dev/null || true
  # What macOS logged about the agent: who launched or quit it, exit
  # reasons from launchd and RunningBoard, and its network extension.
  log show --info --style compact --start "$since" \
    --predicate 'eventMessage CONTAINS[c] "drata" OR process CONTAINS[c] "drata"' \
    >"$report/system.log" || true
  # Sleeps and wakes since then. pmset's log isn't all valid UTF-8.
  pmset -g log | LC_ALL=C awk -v since="$since" '
    $1 " " $2 >= since && $4 ~ /^(Sleep|Wake|DarkWake|SleepAborted)$/ && $5 != "Requests"
  ' >"$report/power.log" || true

  last_line=$(grep '^\[' "$report/main.log" 2>/dev/null | tail -n 1 || true)
  # An app that sends the agent a quit Apple Event logs it as
  # "<sender>[pid:tid] … AESendMessage(aevt,quit … [Drata Agent]".
  quit_sender=$(grep 'AESendMessage(aevt,quit' "$report/system.log" |
    tail -n 1 | awk '{ sub(/\[.*/, "", $4); print $4 }' || true)
  # RunningBoard logs "termination reported by launchd (2, <signal>, …)"
  # when the agent's app process (not its helpers) ends on a signal.
  signal=$(grep 'application\.com\.drata\.agent\.[0-9.]*([0-9]*)>:[0-9]*\] termination reported by launchd (2, ' \
    "$report/system.log" | tail -n 1 |
    sed 's/.*termination reported by launchd (2, \([0-9]*\),.*/\1/' || true)
  if ls "$report"/*.ips >/dev/null 2>&1; then
    cause="crashed (crash report saved)"
  elif [[ "$last_line" == *"Quitting and updating"* ]]; then
    cause="quit to update and didn't come back"
  elif [ -n "$quit_sender" ]; then
    cause="was quit by $quit_sender"
  elif [ -n "$signal" ]; then
    cause="was killed by signal $signal ($(kill -l "$signal" 2>/dev/null || echo unknown))"
  # The agent logs "Stopped all jobs." both when quitting and when the Mac
  # sleeps, so it only means a quit when macOS saw the app exit that minute.
  elif [[ "$last_line" == *"Stopped all jobs."* ]] &&
    grep "appDeath for com.drata.agent" "$report/system.log" |
    grep -q "^${last_line:1:16}"; then
    cause="was quit from its own menu or Cmd+Q"
  else
    cause="stopped without a trace in the logs"
  fi

  {
    echo "Last seen running: $(date -r "$seen_at" '+%Y-%m-%d %H:%M:%S')"
    echo "Detected stopped:  $(date '+%Y-%m-%d %H:%M:%S')"
    echo "Likely cause:      $cause"
    echo "Last agent log:    $last_line"
  } >"$report/summary.txt"
  echo "$(date '+%Y-%m-%d %H:%M:%S') $cause $report" >>"$dir/history.log"

  osascript \
    -e 'on run argv' \
    -e 'display notification (item 1 of argv) with title "Drata Agent stopped" subtitle "Relaunched; details in ~/Library/Logs/drata-agent-watchdog"' \
    -e 'end run' "It $cause."
fi

rm -f "$last_seen"
