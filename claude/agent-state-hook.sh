# Claude Code hook wrapping tmux-agent-indicator's agent-state.sh (see
# configuration.nix), taking the indicator state as its only argument plus
# two internal ones, subagent-start/subagent-stop.
#
# Claude ends its turn (firing Stop) while background subagents are still
# running, then resumes when they finish. To not mark the pane "done" while
# it's only waiting on its own subagents, subagent-start/stop keep a marker
# file per running subagent, and "done" is skipped while any exist. Markers
# older than a few hours are ignored, in case a subagent died without firing
# SubagentStop.
#
# needs-input and done also ring the bell in Claude's tmux pane, so tmux flags
# the window and Alacritty plays its bell sound. Like the plugin's window tab
# coloring, only when that window isn't the one being looked at.
#
# The supervisor session's turns are routine ticks: its done state is cleared
# instead of shown, and it rings the bell itself when it needs Daniel.
#
# Every other session's running, done and needs-input states are also logged
# to the supervisor's events.jsonl, which its watcher streams to it (see
# claude/skills/supervisor/scripts/watch.sh).

input=$(cat)
session=$(jq -r '.session_id' <<<"$input")
markers="${TMPDIR:-/tmp}/claude-running-subagents/$session"

log_event() {
  local dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
  if [ -n "${CLAUDE_SUPERVISOR:-}" ] || [ ! -d "$dir" ]; then
    return
  fi
  jq -n -c --arg event "$1" --arg session "$session" --arg pane "${TMUX_PANE:-}" \
    '{ts: (now | floor), event: $event, sessionId: $session, pane: $pane}' >>"$dir/events.jsonl"
}

ring_bell() {
  if [ -z "${TMUX_PANE:-}" ] ||
    [ "$(tmux display-message -p -t "$TMUX_PANE" '#{window_id}')" = "$(tmux display-message -p '#{window_id}')" ]; then
    return
  fi
  printf '\a' >"$(tmux display-message -p -t "$TMUX_PANE" '#{pane_tty}')" || true
}

case "$1" in
  subagent-start)
    mkdir -p "$markers"
    touch "$markers/$(jq -r '.agent_id' <<<"$input")"
    ;;
  subagent-stop)
    rm -f "$markers/$(jq -r '.agent_id' <<<"$input")"
    ;;
  done)
    if [ -n "$(jq -r '.agent_id // empty' <<<"$input")" ]; then
      exit 0 # Stop fired inside a subagent, not the main session
    fi
    if [ -d "$markers" ] && [ -n "$(find "$markers" -type f -mmin -240)" ]; then
      exit 0
    fi
    rm -rf "$markers"
    if [ -n "${CLAUDE_SUPERVISOR:-}" ]; then
      @agentState@ --agent claude --state off
      exit 0
    fi
    @agentState@ --agent claude --state "$1"
    log_event "$1"
    ring_bell
    ;;
  needs-input)
    @agentState@ --agent claude --state "$1"
    log_event "$1"
    ring_bell
    ;;
  running)
    @agentState@ --agent claude --state "$1"
    log_event "$1"
    ;;
  *)
    @agentState@ --agent claude --state "$1"
    ;;
esac
