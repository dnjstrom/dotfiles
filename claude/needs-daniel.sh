# needs-daniel <what's needed>: flags this Claude session's tmux window as
# needing Daniel. The tab turns yellow, the bell rings when the turn ends, and
# the text shows in the Cmd+K window picker until Daniel next writes in the
# session, even mid-turn (see claude/agent-state-hook.sh).

if [ "$#" -eq 0 ]; then
  echo "usage: needs-daniel <what's needed, in a few words>" >&2
  exit 2
fi
if [ -z "${TMUX_PANE:-}" ]; then
  echo "Not in tmux, so there's no window to flag. Say what's needed in the reply."
  exit 0
fi

reason="$*"
tmux set-option -w -t "$TMUX_PANE" @claude-state needs
tmux set-option -w -t "$TMUX_PANE" @claude-note "${reason//$'\t'/ }"
# Daniel's messages after this answer the flag.
tmux set-option -w -t "$TMUX_PANE" @claude-needs-since "$(date +%s)"
echo "Flagged. The window turns yellow and rings when this turn ends."
