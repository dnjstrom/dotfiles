# Claude Code's hooks call this with their role (see configuration.nix):
# it hands the hook to claude-window-state (claude/window_state.py), which
# records the event and derives the window's attention state. PostToolUse
# runs after every tool call, so `answered` leaves at once unless the pane
# has a dialog open (@claude-dialog, set by the `asking` hook).

if [ "${1:-}" = answered ]; then
  if [ -z "${TMUX_PANE:-}" ] ||
    [ -z "$(tmux show-option -pqv -t "$TMUX_PANE" @claude-dialog)" ]; then
    cat >/dev/null
    exit 0
  fi
fi
exec claude-window-state hook "$@"
