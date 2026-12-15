# Claude Code hook that keeps each Claude window's attention state for the
# tmux tab colors and the Cmd+K window picker (see tmux/tmux.conf and
# tmux/tmux-window-picker.sh). Takes the hook's role as its only argument:
#   prompt    UserPromptSubmit: a turn starts
#   asking    PermissionRequest, or PreToolUse on AskUserQuestion
#   answered  PostToolUse or PostToolUseFailure: a tool finished, so any
#             dialog for it was answered
#   stop      Stop: the turn ended
#   end       SessionEnd: Claude exited
#
# The state is the window's @claude-state option, with a line of context in
# @claude-note:
#   working   a turn is running
#   asking    a permission or question dialog waits for Daniel
#   needs     the session ran needs-daniel this turn (claude/needs-daniel.sh)
#   waiting   the turn ended, but background tasks or scheduled wakeups will
#             resume it
#   finished  the turn ended with nothing pending
#   idle      Daniel has looked at the window since (tmux.conf's focus hook
#             turns finished into idle)
#
# asking and needs stay until Daniel answers the dialog or writes in the
# session, so looking at a window doesn't clear them. Only they ring the
# bell, so tmux flags the window and Alacritty plays its sound, and only when
# that window isn't the one Daniel is looking at; there, a finished turn goes
# straight to idle.
#
# The supervisor session's turns are routine ticks: they end idle unless it
# ran needs-daniel.
#
# Every other session's turn starts, dialogs and turn ends are also logged to
# the supervisor's events.jsonl as running, needs-input and done, which its
# watcher streams to it (see claude/skills/supervisor/scripts/watch.sh).

if [ -z "${TMUX_PANE:-}" ]; then
  exit 0
fi

input=$(cat)

state() {
  tmux show-option -wqv -t "$TMUX_PANE" "@claude-$1"
}

# The subagent the hook fired in, or "main" for the session itself.
agent() {
  jq -r '.agent_id // "main"' <<<"$input"
}

log_event() {
  local dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
  if [ -n "${CLAUDE_SUPERVISOR:-}" ] || [ ! -d "$dir" ]; then
    return
  fi
  jq -n -c --arg event "$1" --arg session "$(jq -r '.session_id' <<<"$input")" \
    --arg pane "$TMUX_PANE" \
    '{ts: (now | floor), event: $event, sessionId: $session, pane: $pane}' >>"$dir/events.jsonl"
}

set_state() {
  tmux set-option -w -t "$TMUX_PANE" @claude-state "$1"
  # Tabs would split the picker's fields.
  tmux set-option -w -t "$TMUX_PANE" @claude-note "${2//$'\t'/ }"
}

looked_at() {
  [ "$(tmux display-message -p -t "$TMUX_PANE" '#{window_id}')" = "$(tmux display-message -p '#{window_id}')" ]
}

ring_bell() {
  printf '\a' >"$(tmux display-message -p -t "$TMUX_PANE" '#{pane_tty}')" || true
}

case "$1" in
  prompt)
    set_state working ""
    log_event running
    ;;
  asking)
    log_event needs-input
    if [ "$(state state)" = asking ]; then
      exit 0
    fi
    set_state asking "$(jq -r '
      if .tool_name == "AskUserQuestion" then "question: \(.tool_input.questions[0].question // "")"
      else "permission: \(.tool_name)" end' <<<"$input")"
    # Only the same agent's next finished tool answers this dialog.
    tmux set-option -w -t "$TMUX_PANE" @claude-asker "$(agent)"
    looked_at || ring_bell
    ;;
  answered)
    # Runs after every tool call, so it leaves at once unless a dialog is open.
    if [ "$(state state)" = asking ] && [ "$(state asker)" = "$(agent)" ]; then
      set_state working ""
    fi
    ;;
  stop)
    if [ "$(agent)" != main ]; then
      exit 0 # a subagent's turn, not the session's
    fi
    log_event "done"
    if [ "$(state state)" = needs ]; then
      looked_at || ring_bell
      exit 0
    fi
    if [ -n "${CLAUDE_SUPERVISOR:-}" ]; then
      set_state idle ""
      exit 0
    fi
    pending=$(jq -r '
      [(.background_tasks // [])[] | .description // .type]
      + [(.session_crons // [])[] | "scheduled wakeup"]
      | join("; ")' <<<"$input")
    if [ -n "$pending" ]; then
      set_state waiting "waiting: $pending"
      exit 0
    fi
    # The message's last line is usually its question or outcome.
    last=$(jq -r '.last_assistant_message // ""' <<<"$input" |
      sed -e 's/\*\*//g' -e 's/^[-#>* ]*//' | awk 'NF { line = $0 } END { print line }')
    if looked_at; then
      set_state idle "$last"
    else
      set_state finished "$last"
    fi
    ;;
  end)
    tmux set-option -wu -t "$TMUX_PANE" @claude-state
    tmux set-option -wu -t "$TMUX_PANE" @claude-note
    tmux set-option -wu -t "$TMUX_PANE" @claude-asker
    ;;
esac
